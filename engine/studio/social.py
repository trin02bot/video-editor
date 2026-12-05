"""Publishing: connect accounts (OAuth codes from the app), post clips/episodes when due, and pull their stats.

Runs every few minutes from Modal (`social` in modal_app.py) with the service-role key. Platform app credentials
come from the environment; a platform without them is simply skipped with a clear message on the account/post.
  YouTube:   GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
  Instagram / Facebook: META_APP_ID, META_APP_SECRET
  TikTok:    TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import time
from pathlib import Path

import httpx

URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
GRAPH = "https://graph.facebook.com/v21.0"
TT = "https://open.tiktokapis.com"
db = httpx.Client(headers={"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}, timeout=60)
web = httpx.Client(timeout=httpx.Timeout(120, connect=30), follow_redirects=True)


class NotSetUp(Exception):
    pass


def _env(*names: str) -> list[str]:
    vals = [os.environ.get(n, "") for n in names]
    if not all(vals):
        raise NotSetUp(f"Publishing to this platform isn't switched on yet (missing {', '.join(n for n, v in zip(names, vals) if not v)}).")
    return vals


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.isoformat()


def rows(table: str, **params) -> list[dict]:
    r = db.get(f"{URL}/rest/v1/{table}", params=params); r.raise_for_status(); return r.json()


def patch(table: str, filt: dict, **vals) -> list[dict]:
    r = db.patch(f"{URL}/rest/v1/{table}", params=filt, json=vals, headers={"Prefer": "return=representation"}); r.raise_for_status(); return r.json()


def upsert(table: str, row: dict, on: str) -> dict:
    r = db.post(f"{URL}/rest/v1/{table}", params={"on_conflict": on}, json=row,
                headers={"Prefer": "resolution=merge-duplicates,return=representation"})
    r.raise_for_status(); return r.json()[0]


def _ok(r: httpx.Response) -> dict:
    """JSON body of a platform response, or an error with the platform's own message."""
    try:
        j = r.json()
    except Exception:
        j = {}
    err = j.get("error") if isinstance(j, dict) else None
    tiktok_ok = isinstance(err, dict) and err.get("code") in (None, "", "ok")      # TikTok always sends error: {code: "ok"}
    if r.status_code >= 400 or (err and not tiktok_ok):
        msg = (j.get("error_description") or (err.get("message") if isinstance(err, dict) else err)) if isinstance(j, dict) else None
        raise RuntimeError(f"{r.request.url.host}: {msg or r.text[:300]}")
    return j


def _save_account(org: str, platform: str, ext: str, name: str, access: str, refresh: str | None, expires_in: float | None, extra: dict | None = None):
    acc = upsert("social_accounts", {"org_id": org, "platform": platform, "external_id": ext, "name": name, "status": "connected", "error": None},
                 "org_id,platform,external_id")
    exp = _iso(_now() + dt.timedelta(seconds=float(expires_in) - 120)) if expires_in else None
    upsert("social_tokens", {"account_id": acc["id"], "access_token": access, "refresh_token": refresh, "expires_at": exp, "extra": extra or {}}, "account_id")
    return acc


# ---------------------------------------------------------------- connecting accounts
def connect(c: dict) -> int:
    p, org = c["platform"], c["org_id"]
    if p == "youtube":
        cid, sec = _env("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
        t = _ok(web.post("https://oauth2.googleapis.com/token", data={"code": c["code"], "client_id": cid, "client_secret": sec,
                                                                      "redirect_uri": c["redirect_uri"], "grant_type": "authorization_code"}))
        ch = _ok(web.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                         headers={"Authorization": f"Bearer {t['access_token']}"})).get("items") or []
        if not ch:
            raise RuntimeError("This Google account has no YouTube channel.")
        for x in ch:
            _save_account(org, "youtube", x["id"], x["snippet"]["title"], t["access_token"], t.get("refresh_token"), t.get("expires_in"))
        return len(ch)
    if p in ("facebook", "instagram"):
        aid, sec = _env("META_APP_ID", "META_APP_SECRET")
        short = _ok(web.get(f"{GRAPH}/oauth/access_token", params={"client_id": aid, "client_secret": sec, "redirect_uri": c["redirect_uri"], "code": c["code"]}))
        long = _ok(web.get(f"{GRAPH}/oauth/access_token", params={"grant_type": "fb_exchange_token", "client_id": aid, "client_secret": sec,
                                                                  "fb_exchange_token": short["access_token"]}))
        pages = _ok(web.get(f"{GRAPH}/me/accounts", params={"fields": "id,name,access_token,instagram_business_account{id,username}",
                                                             "access_token": long["access_token"], "limit": 100})).get("data") or []
        n = 0
        for pg in pages:                              # page tokens from a long-lived user token don't expire
            if p == "facebook":
                _save_account(org, "facebook", pg["id"], pg["name"], pg["access_token"], None, None); n += 1
            elif pg.get("instagram_business_account"):
                ig = pg["instagram_business_account"]
                _save_account(org, "instagram", ig["id"], f"@{ig.get('username', '')}", pg["access_token"], None, None, {"page_id": pg["id"]}); n += 1
        if not n:
            raise RuntimeError("No Facebook Page found." if p == "facebook" else
                               "No Instagram professional account found. Link your Instagram (Business or Creator) to a Facebook Page, then connect again.")
        return n
    if p == "tiktok":
        ck, sec = _env("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET")
        d = {"client_key": ck, "client_secret": sec, "code": c["code"], "grant_type": "authorization_code", "redirect_uri": c["redirect_uri"]}
        if c.get("verifier"):
            d["code_verifier"] = c["verifier"]
        t = _ok(web.post(f"{TT}/v2/oauth/token/", data=d))
        u = _ok(web.get(f"{TT}/v2/user/info/", params={"fields": "open_id,display_name"}, headers={"Authorization": f"Bearer {t['access_token']}"}))
        user = (u.get("data") or {}).get("user") or {}
        _save_account(org, "tiktok", t["open_id"], user.get("display_name") or "TikTok", t["access_token"], t.get("refresh_token"), t.get("expires_in"))
        return 1
    raise RuntimeError(f"unknown platform {p}")


def token(acc_id: str) -> tuple[str, dict]:
    t = rows("social_tokens", account_id=f"eq.{acc_id}")[0]
    if t.get("expires_at") and dt.datetime.fromisoformat(t["expires_at"]) < _now() + dt.timedelta(minutes=5) and t.get("refresh_token"):
        acc = rows("social_accounts", id=f"eq.{acc_id}")[0]
        if acc["platform"] == "youtube":
            cid, sec = _env("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")
            n = _ok(web.post("https://oauth2.googleapis.com/token", data={"client_id": cid, "client_secret": sec, "refresh_token": t["refresh_token"], "grant_type": "refresh_token"}))
        else:
            ck, sec = _env("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET")
            n = _ok(web.post(f"{TT}/v2/oauth/token/", data={"client_key": ck, "client_secret": sec, "refresh_token": t["refresh_token"], "grant_type": "refresh_token"}))
        t["access_token"] = n["access_token"]
        upsert("social_tokens", {"account_id": acc_id, "access_token": n["access_token"], "refresh_token": n.get("refresh_token") or t["refresh_token"],
                                 "expires_at": _iso(_now() + dt.timedelta(seconds=float(n.get("expires_in", 3600)) - 120)), "extra": t.get("extra") or {}}, "account_id")
    return t["access_token"], t.get("extra") or {}


# ---------------------------------------------------------------- posting
def signed(path: str, secs: int = 6 * 3600) -> str:
    r = db.post(f"{URL}/storage/v1/object/sign/deliverables/{path}", json={"expiresIn": secs}); r.raise_for_status()
    return f"{URL}/storage/v1{r.json()['signedURL']}"


def _download(url: str) -> Path:
    f = Path(tempfile.mkdtemp()) / "video.mp4"
    with web.stream("GET", url) as r, open(f, "wb") as o:
        r.raise_for_status()
        for ch in r.iter_bytes(1 << 20):
            o.write(ch)
    return f


def post_youtube(acc: dict, post: dict, src: str, vertical: bool) -> tuple[str, str]:
    tok, _ = token(acc["id"]); f = _download(src); size = f.stat().st_size
    title = (post["title"] or post["clip_title"] or "New episode")[:100]
    meta = {"snippet": {"title": title, "description": post["caption"][:5000], "categoryId": "22"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    r = web.post("https://www.googleapis.com/upload/youtube/v3/videos", params={"uploadType": "resumable", "part": "snippet,status"}, json=meta,
                 headers={"Authorization": f"Bearer {tok}", "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size)})
    if r.status_code >= 400:
        _ok(r)
    with open(f, "rb") as fh:
        up = web.put(r.headers["Location"], content=fh, headers={"Content-Type": "video/mp4", "Content-Length": str(size)}, timeout=httpx.Timeout(3600, connect=30))
    vid = _ok(up)["id"]
    return vid, (f"https://youtube.com/shorts/{vid}" if vertical else f"https://youtu.be/{vid}")


def post_instagram(acc: dict, post: dict, src: str, vertical: bool) -> tuple[str, str]:
    tok, extra = token(acc["id"])
    c = _ok(web.post(f"{GRAPH}/{acc['external_id']}/media", data={"media_type": "REELS", "video_url": src, "caption": post["caption"][:2200],
                                                                   "share_to_feed": "true", "access_token": tok}))
    for _ in range(90):                                    # Instagram fetches and processes the video first
        s = _ok(web.get(f"{GRAPH}/{c['id']}", params={"fields": "status_code,status", "access_token": tok}))
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram couldn't process the video: {s.get('status', '')}")
        time.sleep(10)
    m = _ok(web.post(f"{GRAPH}/{acc['external_id']}/media_publish", data={"creation_id": c["id"], "access_token": tok}))
    link = _ok(web.get(f"{GRAPH}/{m['id']}", params={"fields": "permalink", "access_token": tok})).get("permalink", "")
    return m["id"], link


def post_facebook(acc: dict, post: dict, src: str, vertical: bool) -> tuple[str, str]:
    tok, _ = token(acc["id"])
    v = _ok(web.post(f"{GRAPH}/{acc['external_id']}/videos", data={"file_url": src, "description": post["caption"][:5000],
                                                                    "title": (post["title"] or post["clip_title"])[:250], "access_token": tok}))
    return v["id"], f"https://www.facebook.com/{acc['external_id']}/videos/{v['id']}"


def post_tiktok(acc: dict, post: dict, src: str, vertical: bool) -> tuple[str, str]:
    tok, _ = token(acc["id"]); h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"}
    info = _ok(web.post(f"{TT}/v2/post/publish/creator_info/query/", headers=h)).get("data") or {}
    opts = info.get("privacy_level_options") or ["SELF_ONLY"]
    privacy = "PUBLIC_TO_EVERYONE" if "PUBLIC_TO_EVERYONE" in opts else opts[0]       # unaudited apps can only post privately
    f = _download(src); size = f.stat().st_size
    chunk = size if size <= 64 << 20 else 10 << 20; n = max(1, size // chunk)
    init = _ok(web.post(f"{TT}/v2/post/publish/video/init/", headers=h, json={
        "post_info": {"title": post["caption"][:2200], "privacy_level": privacy, "disable_comment": False, "disable_duet": False, "disable_stitch": False},
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": n}}))["data"]
    with open(f, "rb") as fh:
        for i in range(n):
            a = i * chunk; b = size if i == n - 1 else a + chunk
            fh.seek(a); body = fh.read(b - a)
            r = web.put(init["upload_url"], content=body, headers={"Content-Type": "video/mp4", "Content-Range": f"bytes {a}-{b - 1}/{size}"},
                        timeout=httpx.Timeout(1800, connect=30))
            if r.status_code >= 400:
                raise RuntimeError(f"TikTok upload failed ({r.status_code})")
    for _ in range(90):
        s = _ok(web.post(f"{TT}/v2/post/publish/status/fetch/", headers=h, json={"publish_id": init["publish_id"]})).get("data") or {}
        if s.get("status") == "PUBLISH_COMPLETE":
            ids = s.get("publicaly_available_post_id") or []
            return (str(ids[0]) if ids else init["publish_id"]), (f"https://www.tiktok.com/video/{ids[0]}" if ids else "")
        if s.get("status") == "FAILED":
            raise RuntimeError(f"TikTok: {s.get('fail_reason', 'post failed')}")
        time.sleep(10)
    return init["publish_id"], ""


POSTERS = {"youtube": post_youtube, "instagram": post_instagram, "facebook": post_facebook, "tiktok": post_tiktok}


def publish(post: dict) -> None:
    claimed = patch("posts", {"id": f"eq.{post['id']}", "status": "eq.scheduled"}, status="posting", error=None)
    if not claimed:
        return                                            # another tick took it
    try:
        acc = (rows("social_accounts", id=f"eq.{post['account_id']}") or [None])[0]
        if not acc:
            raise RuntimeError("That account was disconnected. Connect it again on the Plan page.")
        d = (rows("deliverables", id=f"eq.{post['deliverable_id']}", select="storage_path,kind") or [None])[0]
        if not d:
            raise RuntimeError("The video was deleted.")
        vertical = d["kind"] in ("short", "viral")
        ext, link = POSTERS[acc["platform"]](acc, post, signed(d["storage_path"]), vertical)
        patch("posts", {"id": f"eq.{post['id']}"}, status="posted", external_id=ext, url=link, error=None)
        print(f"social: posted {post['id']} to {acc['platform']} ({link})", flush=True)
    except Exception as e:
        msg = str(e).splitlines()[0][:400]
        patch("posts", {"id": f"eq.{post['id']}"}, status="failed", error=msg)
        print(f"social: post {post['id']} failed: {msg}", flush=True)


# ---------------------------------------------------------------- stats
def stats(post: dict) -> None:
    acc = (rows("social_accounts", id=f"eq.{post['account_id']}") or [None])[0]
    if not acc or not post.get("external_id"):
        return
    tok, _ = token(acc["id"]); v = {}
    p, x = acc["platform"], post["external_id"]
    if p == "youtube":
        it = (_ok(web.get("https://www.googleapis.com/youtube/v3/videos", params={"part": "statistics", "id": x},
                          headers={"Authorization": f"Bearer {tok}"})).get("items") or [{}])[0].get("statistics", {})
        v = {"views": it.get("viewCount"), "likes": it.get("likeCount"), "comments": it.get("commentCount")}
    elif p == "instagram":
        m = _ok(web.get(f"{GRAPH}/{x}", params={"fields": "like_count,comments_count", "access_token": tok}))
        v = {"likes": m.get("like_count"), "comments": m.get("comments_count")}
        try:
            ins = _ok(web.get(f"{GRAPH}/{x}/insights", params={"metric": "views,shares", "access_token": tok})).get("data") or []
            for d in ins:
                v[d["name"]] = (d.get("values") or [{}])[0].get("value")
        except Exception:
            pass
    elif p == "facebook":
        try:
            ins = _ok(web.get(f"{GRAPH}/{x}/video_insights", params={"metric": "total_video_views", "access_token": tok})).get("data") or []
            v["views"] = (ins[0]["values"][0]["value"]) if ins else None
        except Exception:
            pass
    elif p == "tiktok":
        d = _ok(web.post(f"{TT}/v2/video/query/", params={"fields": "id,view_count,like_count,comment_count,share_count"},
                         headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, json={"filters": {"video_ids": [x]}}))
        it = ((d.get("data") or {}).get("videos") or [{}])[0]
        v = {"views": it.get("view_count"), "likes": it.get("like_count"), "comments": it.get("comment_count"), "shares": it.get("share_count")}
    v = {k: int(val) for k, val in v.items() if val is not None}
    patch("posts", {"id": f"eq.{post['id']}"}, **v, stats_at=_iso(_now()))


def performance(org_id: str, brand_kit_id: str | None = None) -> str:
    """What has worked before for this show, for the clip picker: best and worst clips by views."""
    try:
        ps = rows("posts", org_id=f"eq.{org_id}", status="eq.posted", views="not.is.null", select="clip_title,caption,platform,views,project_id",
                  order="views.desc", limit="200")
    except Exception:
        return ""
    ps = [p for p in ps if (p.get("clip_title") or p.get("caption"))]
    if len(ps) < 4:
        return ""
    line = lambda p: f"- {p['views']:,} views on {p['platform']}: \"{(p['clip_title'] or p['caption'])[:90]}\""
    return ("Past clips from this show and how they did (learn what this audience responds to):\nBest:\n" + "\n".join(line(p) for p in ps[:6])
            + "\nWeakest:\n" + "\n".join(line(p) for p in ps[-4:]))


# ---------------------------------------------------------------- billing (Stripe Payment Links, polled: no webhook needed)
def billing() -> None:
    """Plans are bought through Stripe Payment Links opened with ?client_reference_id=<studio id>. Each completed
    checkout moves that studio to the plan whose stripe_price matches; a canceled subscription drops it back."""
    key = os.environ.get("STRIPE_SECRET_KEY", "")
    if not key:
        return
    st = httpx.Client(base_url="https://api.stripe.com/v1", auth=(key, ""), timeout=60)
    plans = {p["stripe_price"]: p["id"] for p in rows("plans", select="id,stripe_price", stripe_price="not.is.null")}
    since = int(time.time()) - 3 * 86400
    r = st.get("/checkout/sessions", params={"limit": 100, "status": "complete", "created[gte]": since, "expand[]": "data.line_items"}); r.raise_for_status()
    for cs in r.json().get("data", []):
        org = cs.get("client_reference_id"); items = ((cs.get("line_items") or {}).get("data") or [])
        plan = next((plans.get((it.get("price") or {}).get("id")) for it in items if plans.get((it.get("price") or {}).get("id"))), None)
        if not org or not plan:
            continue
        o = (rows("organizations", id=f"eq.{org}", select="id,plan,stripe_subscription") or [None])[0]
        if o and (o.get("stripe_subscription") != cs.get("subscription") or o.get("plan") != plan):
            patch("organizations", {"id": f"eq.{org}"}, plan=plan, stripe_customer=cs.get("customer"), stripe_subscription=cs.get("subscription"), trial_ends_at=None)
            print(f"billing: studio {org} -> {plan}", flush=True)
    for o in rows("organizations", select="id,stripe_subscription", stripe_subscription="not.is.null"):
        sub = st.get(f"/subscriptions/{o['stripe_subscription']}")
        if sub.status_code == 200 and sub.json().get("status") in ("canceled", "unpaid", "incomplete_expired"):
            patch("organizations", {"id": f"eq.{o['id']}"}, plan="trial", stripe_subscription=None, trial_ends_at=_iso(_now()))
            print(f"billing: studio {o['id']} subscription ended -> trial", flush=True)


# ---------------------------------------------------------------- the tick
def tick() -> None:
    if not URL or not KEY:
        raise SystemExit("set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    try:
        billing()
    except Exception as e:
        print(f"billing: skipped ({str(e)[:200]})", flush=True)
    for c in rows("social_connects", status="eq.pending", order="created_at", limit="20"):
        try:
            n = connect(c); patch("social_connects", {"id": f"eq.{c['id']}"}, status="done", error=None, code="")
            print(f"social: connected {n} {c['platform']} account(s)", flush=True)
        except Exception as e:
            patch("social_connects", {"id": f"eq.{c['id']}"}, status="failed", error=str(e).splitlines()[0][:400], code="")
    due = rows("posts", status="eq.scheduled", scheduled_at=f"lte.{_iso(_now())}", order="scheduled_at", limit="10")
    for p in due:
        publish(p)
    since = _iso(_now() - dt.timedelta(days=60)); stale = _iso(_now() - dt.timedelta(hours=6))
    for p in rows("posts", **{"status": "eq.posted", "created_at": f"gte.{since}", "or": f"(stats_at.is.null,stats_at.lt.{stale})", "limit": "60"}):
        try:
            stats(p)
        except Exception as e:
            print(f"social: stats for {p['id']} skipped ({str(e)[:160]})", flush=True)
