"""Claude-powered editorial decisions: which moments become shorts, which lines build the trailer,
and the social post copy. Every function has a heuristic fallback so the pipeline still runs
without API credentials (set ANTHROPIC_API_KEY, or log in with `ant auth login`)."""
from __future__ import annotations

import json
import os

import numpy as np

from .config import Project

SYSTEM = ("You are a senior podcast producer and short-form video editor. You pick moments that hook viewers in the "
          "first two seconds, stand on their own without context, and end on a satisfying line. You never invent "
          "quotes or facts: every line you cite must exist in the transcript.")


def _client():
    try:
        import anthropic
        return anthropic.Anthropic()
    except Exception:
        return None


def _ask(proj: Project, prompt: str, schema: dict, max_tokens: int = 16000) -> dict | None:
    """One structured-output request. Returns parsed JSON or None (no credentials / refusal / error)."""
    if os.environ.get("STUDIO_NO_LLM") == "1":
        return None
    client = _client()
    if client is None:
        return None
    import anthropic
    try:
        resp = client.beta.messages.create(
            model=proj.llm_model,
            max_tokens=max_tokens,
            system=SYSTEM,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                       # re-run on a fallback model if a safety classifier declines
            output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
    except (anthropic.AuthenticationError, TypeError):      # TypeError: no credentials configured at all
        print("llm: no Anthropic credentials - using heuristic fallback")
        return None
    except (anthropic.APIConnectionError, anthropic.APIStatusError) as e:
        print(f"llm: request failed ({type(e).__name__}); using heuristic fallback")
        return None
    if resp.stop_reason == "refusal":
        return None
    text = next((b.text for b in resp.content if b.type == "text"), None)
    return json.loads(text) if text else None


def transcript_lines(proj: Project, segs, path, rate: int = 10) -> str:
    P = len(proj.people); out = []
    for s in segs:
        i0, i1 = int(s["start"] * rate), max(int(s["end"] * rate), int(s["start"] * rate) + 1)
        lab = path[i0:i1]; lab = lab[lab < P]
        who = proj.people[int(np.bincount(lab).argmax())].name if len(lab) else "?"
        out.append(f"[{s['start']:.2f}-{s['end']:.2f}] {who}: {s['text']}")
    return "\n".join(out)


def _history(proj: Project) -> str:
    h = getattr(proj, "performance", "") or ""
    return f"{h}\nUse this to favor the kinds of moments and hooks that performed, without copying them.\n" if h else ""


def _str(desc): return {"type": "string", "description": desc}
def _num(desc): return {"type": "number", "description": desc}


def pick_shorts(proj: Project, lines: str, n: int, max_s: float, avoid: list[tuple[float, float]]) -> list[dict] | None:
    schema = {"type": "object", "additionalProperties": False, "required": ["clips"], "properties": {"clips": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
                                   "required": ["headline", "start", "end", "why", "score", "hook", "emotion", "quote"],
                                   "properties": {"headline": _str("on-screen title, max 7 words, title case, true to the clip"),
                                                  "start": _num("start time in seconds: the start of the first sentence"),
                                                  "end": _num("end time in seconds: the end of the last sentence"),
                                                  "why": _str("one sentence on why it will perform"),
                                                  "score": {"type": "integer", "description": "honest 1-100 estimate of how well this clip will perform on TikTok/Reels/Shorts compared with typical talk-show clips (most land 40-80; 90+ only for exceptional moments)"},
                                                  "hook": _str("max 12 words: what makes the first 2 seconds stop the scroll"),
                                                  "emotion": _str("max 8 words: the feeling it delivers (surprise, inspiration, laughter, outrage...)"),
                                                  "quote": _str("the single most shareable line, verbatim from the transcript, max 18 words")}}}}}
    b = proj.brand
    prompt = (f"Show: {b.show_name}. Guests: {b.guest_line} ({b.guest_subline}).\n"
              f"Pick the {n} best moments for vertical shorts. Each is ONE continuous stretch (no jump cuts), "
              f"35-{int(max_s)} seconds, self-contained, starting on a strong first sentence and ending on a complete thought. "
              f"No overlaps. Prioritize contrarian or eye-opening advice, emotional moments, then relatable or funny ones; "
              f"vary the topics. Edit like the social team of a network talk show (The Jennifer Hudson Show, Aspire with "
              f"Emma Grede): the first sentence must hook on its own with no setup, a story or quotable line the viewer wants "
              f"to share, and the headline is a short hook a viewer would stop scrolling for (max 7 words, no clickbait "
              f"lies, no emojis, no hashtags). Never use these ranges (removed from the episode): {avoid}.\n"
              f"{_history(proj)}Transcript with timestamps in seconds:\n{lines}")
    r = _ask(proj, prompt, schema)
    return r["clips"] if r else None


# Hook formats that are breaking out on TikTok/Instagram right now (Dec 2026), with real examples.
HOOK_FORMATS = [
    ("POV: You [Relatable Situation]", "POV: you tell Liz there's a real baby and she gets a bit too excited"),
    ("[Thing] Before and After [Change]", "our home before & after moving in"),
    ("Day [N] of [Chasing a Goal]", "day 9 of 30 answering the questions your accountant won't"),
    ("If You [Situation], [Know This]", "If you're afraid to have a baby listen up!!"),
    ("Ranking Every [Choice] by [Tier]", "Ranking every country I went to in Asia"),
    ("I [Did This] and [What Happened]", "My hairdresser taught me this"),
    ("Why Do People [Common Habit]?", "how often do you wash your hair?"),
    ("Nobody Tells You [Hidden Fact]", "Things I wish I knew as a first time mom"),
    ("How To [Get the Result]", "How to make a VIDEO with one photo!!!"),
    ("[Item] for Under $[Price]", "Cheap dinner under $5 as a mom on a budget"),
]


def pick_viral(proj: Project, lines: str, n: int, max_s: float, avoid: list[tuple[float, float]]) -> list[dict] | None:
    """Clips built around proven viral hook formats: the moment must honestly deliver what the hook promises."""
    fmts = "\n".join(f"- {f}  (real example: \"{ex}\")" for f, ex in HOOK_FORMATS)
    schema = {"type": "object", "additionalProperties": False, "required": ["clips"], "properties": {"clips": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
                                   "required": ["format", "headline", "start", "end", "why", "score", "hook", "emotion", "quote"],
                                   "properties": {"format": _str("the hook format used, copied exactly from the list"),
                                                  "headline": _str("the hook, written in that format for this clip; max 10 words; true to the clip"),
                                                  "start": _num("start time in seconds: the start of the first sentence"),
                                                  "end": _num("end time in seconds: the end of the last sentence"),
                                                  "why": _str("one sentence: how the clip delivers on the hook"),
                                                  "score": {"type": "integer", "description": "honest 1-100 estimate of how well this clip will perform on TikTok/Reels/Shorts compared with typical talk-show clips (most land 40-80; 90+ only for exceptional moments)"},
                                                  "hook": _str("max 12 words: what makes the first 2 seconds stop the scroll"),
                                                  "emotion": _str("max 8 words: the feeling it delivers (surprise, inspiration, laughter, outrage...)"),
                                                  "quote": _str("the single most shareable line, verbatim from the transcript, max 18 words")}}}}}
    b = proj.brand
    prompt = (f"Show: {b.show_name}. Guests: {b.guest_line} ({b.guest_subline}).\n"
              f"Make {n} VIRAL vertical clips. Each uses one of these hook formats, which are breaking out on TikTok and "
              f"Instagram right now:\n{fmts}\n"
              f"Rules: pick moments where a format fits honestly (the clip must pay off the hook in its first seconds and "
              f"deliver it in full); use a different format for each clip where possible; skip formats that don't fit this "
              f"conversation (for example, prices or 'Day N' only if they are really discussed). Each clip is ONE continuous "
              f"stretch, 20-{int(max_s)} seconds, starting on the line that pays off the hook and ending on a complete thought. "
              f"Write the hook in plain, punchy words a viewer would stop scrolling for; no lies, no emojis, no hashtags. "
              f"No overlaps with each other or with these ranges: {avoid}.\n{_history(proj)}Transcript with timestamps in seconds:\n{lines}")
    r = _ask(proj, prompt, schema)
    return r["clips"] if r else None


def pick_trailer(proj: Project, lines: str, avoid: list[tuple[float, float]]) -> list[dict] | None:
    item = {"type": "object", "additionalProperties": False,
            "required": ["start", "end", "lead", "serif", "big"],
            "properties": {"start": _num("start of the line in seconds"), "end": _num("end of the line in seconds"),
                           "lead": _str("2-5 words in small caps that set up the keyword, taken from the line"),
                           "serif": _str("2-6 words in elegant italics from the line, or empty"),
                           "big": _str("the 1-2 word punchline keyword from the line, in caps")}}
    schema = {"type": "object", "additionalProperties": False, "required": ["bites"],
              "properties": {"bites": {"type": "array", "items": item}}}
    prompt = (f"Build a 35-40 second cinematic cold-open trailer for this episode of {proj.brand.show_name} "
              f"(in the style of Diary of a CEO / Mel Robbins trailers). Choose 8-9 short lines (2.5-5.5 s each) and ORDER them "
              f"as an arc: tension/hot take -> advice -> emotional payoff -> one closing line. Each line must be a complete "
              f"phrase spoken by one person. For each line give the on-screen keyword treatment. Avoid ranges {avoid}.\n"
              + (f"Producer's notes - follow them over the defaults above: {proj.outputs.trailer_notes}\n" if proj.outputs.trailer_notes else "")
              + f"Transcript:\n{lines}")
    r = _ask(proj, prompt, schema)
    return r["bites"] if r else None


TRAILER_FLOWS = {
    "podcast": ("A Diary-of-a-CEO style podcast trailer (60-80 s) that tells a STORY, not a list of quotes. HOOK: 1-2 lines "
                "that flip what the viewer expects (the most surprising or counter-intuitive thing said), guest on camera. "
                "CONTEXT: one short line of on-screen text saying who the guest is and why they matter (max 8 words, e.g. "
                "'30 years serving Mississippi's hungriest families'). BEATS: 5-8 lines in story order - a lesson that earns "
                "trust, stakes, an emotional turn (mark emotional=true on the line where the music should fall away), a "
                "host question or two; mark react=true on lines long enough (4 s+) to cut to the other person listening; "
                "give a 1-2 word on-screen KEYWORD only for the 3-4 strongest lines (empty otherwise). CLIFFHANGERS: 2 "
                "answers that get cut off right before the payoff (start, and cut_at where the voice should stop "
                "mid-thought, at least 1.5 s in). ENDING: one quiet, resonant line to finish on."),
    "promo": ("A 25-35 s network-TV promo, like a daytime talk show spot. OPENER: the host welcoming or introducing on "
              "camera (opener_start/opener_end, 2-5 s, or -1 if none). MOMENTS: 3-4 quick, warm or funny or moving "
              "moments (2-5 s each) that make people want to tune in, each with a 1-3 word KEYWORD. TAG: a promo line "
              "for the end card (max 6 words, e.g. 'A CONVERSATION ABOUT SERVICE')."),
    "cold_open": ("Open on one intriguing line heard over a BLACK screen (no picture yet), then 4-6 lines that escalate in tension and "
                  "get shorter, then a CLIFFHANGER: a line that is cut off right before its payoff (give cut_at, the second where the "
                  "voice should stop mid-thought, at least 1.2 s after its start)."),
    "questions": ("3 rounds. Each round: a short on-screen QUESTION (max 8 words, ALL CAPS-friendly, the kind viewers want answered), "
                  "optionally the host asking it on camera (ask_start/ask_end, or -1 when nobody asks it out loud), then 1-2 answer "
                  "lines from the guest. Finish with a closer card (max 6 words, e.g. 'THE ANSWERS MIGHT SURPRISE YOU')."),
    "montage": ("10-14 HITS: very short punchy phrases (0.4-1.6 s each, a few words) that sound great back to back on a beat, each "
                "with the one word to flash on screen; vary speakers; then one HERO line (4-8 s) with the most emotional or quotable "
                "moment, played after the music drops out."),
    "three_act": ("3 ACTS with a 1-3 word chapter title each (like 'THE CALLING', 'THE COST', 'THE PURPOSE') and 2 lines each: "
                  "act 1 sets up who they are, act 2 the struggle or turn, act 3 the payoff."),
    "countdown": ("A countdown of 3 things from the episode: a topic card (e.g. '3 THINGS NOBODY TELLS YOU ABOUT SERVICE', max 9 "
                  "words, start with the number 3) and 3 items, each a 2-5 word label and the line that delivers it, ordered #3 -> #1 "
                  "with the strongest last."),
}


def trailer_plan(proj: Project, lines: str, flow: str, avoid: list[tuple[float, float]]) -> dict | None:
    """A trailer built on a specific structure (see TRAILER_FLOWS), with each line's on-screen treatment."""
    bite = {"type": "object", "additionalProperties": False, "required": ["start", "end", "lead", "serif", "big"],
            "properties": {"start": _num("start of the line in seconds"), "end": _num("end of the line in seconds"),
                           "lead": _str("2-5 words from the line, set-up"), "serif": _str("2-6 words from the line in italics, or empty"),
                           "big": _str("the 1-2 word punchline keyword, caps")}}
    arr = lambda item: {"type": "array", "items": item}
    obj = lambda props: {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    schemas = {
        "podcast": obj({"hook": arr(bite), "context": _str("who the guest is, max 8 words"),
                        "beats": arr(obj({"start": _num("start s"), "end": _num("end s"), "keyword": _str("1-2 word on-screen keyword or empty"),
                                          "react": {"type": "boolean"}, "emotional": {"type": "boolean"}})),
                        "cliffhangers": arr(obj({"start": _num("start s"), "cut_at": _num("stop the voice here, mid-thought")})),
                        "ending": bite}),
        "promo": obj({"opener_start": _num("host opener start s, or -1"), "opener_end": _num("end s, or -1"),
                      "moments": arr(obj({"start": _num("start s"), "end": _num("end s"), "keyword": _str("1-3 words")})),
                      "tag": _str("end card line, max 6 words")}),
        "cold_open": obj({"open": bite, "build": arr(bite), "cliff": obj({"start": _num("start s"), "cut_at": _num("cut the voice here, mid-thought"),
                                                                           "lead": _str("set-up words"), "serif": _str("italic words or empty"), "big": _str("keyword")})}),
        "questions": obj({"rounds": arr(obj({"question": _str("on-screen question"), "ask_start": _num("host asking it: start s, or -1"),
                                             "ask_end": _num("end s, or -1"), "answers": arr(bite)})), "closer": _str("closing card text")}),
        "montage": obj({"hits": arr(obj({"start": _num("start s"), "end": _num("end s"), "word": _str("the word to flash")})), "hero": bite}),
        "three_act": obj({"acts": arr(obj({"title": _str("chapter title"), "bites": arr(bite)}))}),
        "countdown": obj({"topic": _str("topic card"), "items": arr(obj({"label": _str("2-5 word label"), "bite": bite}))}),
    }
    if flow not in schemas:
        return None
    prompt = (f"Build a 30-45 second trailer for this episode of {proj.brand.show_name} (guest: {proj.brand.guest_line}, "
              f"{proj.brand.guest_subline}) using this STRUCTURE:\n{TRAILER_FLOWS[flow]}\n"
              f"Every line is a complete phrase from ONE speaker with exact times from the transcript. Make it feel new and "
              f"intriguing, not a list of quotes; the viewer should need to watch the episode. Avoid ranges {avoid}.\n"
              f"Transcript with timestamps in seconds:\n{lines}")
    return _ask(proj, prompt, schemas[flow])


def post_captions(proj: Project, clips: list[dict]) -> list[str] | None:
    schema = {"type": "object", "additionalProperties": False, "required": ["captions"],
              "properties": {"captions": {"type": "array", "items": _str("post caption")}}}
    desc = "\n".join(f"{i+1}. {c['headline']}: {c['text'][:1200]}" for i, c in enumerate(clips))
    prompt = (f"Write a professional social caption for each clip below, for {proj.brand.show_name} "
              f"(guests: {proj.brand.guest_line}, {proj.brand.guest_subline}). Format per caption: a strong lead line "
              f"(a quote from the clip when one fits), one or two sentences of context in third person, then "
              f"'Watch the full conversation: [link]', then 4 relevant hashtags including the show's. No emojis. "
              f"Return captions in the same order.\n{desc}")
    r = _ask(proj, prompt, schema)
    return r["captions"] if r else None


def youtube_meta(proj: Project, transcript: str, minutes: float) -> dict | None:
    """YouTube title, description and chapter list for the full episode, from its final transcript."""
    ch = {"type": "object", "additionalProperties": False, "required": ["start_seconds", "title"],
          "properties": {"start_seconds": _num("chapter start in seconds on the final episode (first is 0)"),
                         "title": _str("chapter title, 2-6 words")}}
    schema = {"type": "object", "additionalProperties": False, "required": ["title", "description", "chapters", "hashtags"],
              "properties": {"title": _str("YouTube title, max 70 characters"),
                             "description": _str("YouTube description without chapters or hashtags"),
                             "chapters": {"type": "array", "items": ch},
                             "hashtags": {"type": "array", "items": _str("hashtag without #")}}}
    b = proj.brand
    prompt = (f"Write the YouTube upload text for this full episode of {b.show_name} "
              f"({b.episode_label}; guest: {b.guest_line} {b.guest_subline}), {minutes:.0f} minutes long.\n"
              f"Title: specific and compelling, names the guest or the strongest topic, max 70 characters, true to "
              f"the episode, no clickbait, no emojis, no ALL CAPS.\n"
              f"Description: the first two lines must hook on their own (they show above 'more'); then a short "
              f"paragraph on what viewers will learn or feel, naming the guest and topics; then one line inviting "
              f"viewers to subscribe to {b.show_name}. Plain text, no emojis, no links (leave none as placeholders).\n"
              f"Chapters: 5-12, at real topic changes, first at 0, at least 60 s apart, times taken from the "
              f"transcript.\nHashtags: 3, including the show's.\nTranscript with [mm:ss] times:\n{transcript[:150000]}")
    return _ask(proj, prompt, schema)


def thumb_texts(proj: Project, lines: str, n: int = 3) -> list[dict] | None:
    """Short, bold YouTube-thumbnail text (not the title): 2-5 words, one word to highlight."""
    schema = {"type": "object", "additionalProperties": False, "required": ["thumbs"], "properties": {"thumbs": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["text", "highlight"],
                                   "properties": {"text": _str("2-5 words, ALL CAPS is fine, true to the episode, no emojis"),
                                                  "highlight": _str("the one word from text to color for emphasis")}}}}}
    b = proj.brand
    prompt = (f"Write {n} different YouTube thumbnail texts for this episode of {b.show_name} (guest: {b.guest_line}, "
              f"{b.guest_subline}). Thumbnail text is not the title: 2-5 punchy words that create curiosity next to the guest's "
              f"face (like 'SHE ALMOST QUIT', 'NOBODY SAW THIS COMING', 'THE REAL REASON'). Each must be honest about what is "
              f"in the episode. Transcript with timestamps:\n{lines[:120000]}")
    r = _ask(proj, prompt, schema, max_tokens=2000)
    return r["thumbs"][:n] if r else None


def reel_opening(model: str, transcript: str, show: str) -> dict | None:
    """Wording for a reel's opening template and its post caption. Short, punchy, and only from what was said."""
    class _P:                                          # _ask only needs the model name
        llm_model = model
    schema = {"type": "object", "additionalProperties": False,
              "required": ["kicker", "line1", "line2", "big_word", "sub", "post_caption"],
              "properties": {
                  "kicker": _str("2-3 word topic label in caps, e.g. PARENTING TIP"),
                  "line1": _str("first half of a hook headline, max 16 characters"),
                  "line2": _str("second half of the hook headline, max 16 characters; the payoff words"),
                  "big_word": _str("one powerful word from the idea, max 8 letters, e.g. CALM"),
                  "sub": _str("a short line under the big word, max 40 characters, ideally a phrase the speaker said"),
                  "post_caption": _str("social post caption: a hook line, one sentence of context, 3 hashtags; no emojis")}}
    prompt = (f"This is a short vertical video{f' for {show}' if show else ''}. Write the on-screen opening text that makes "
              f"viewers stop scrolling, and the post caption. Use only ideas the speaker actually says; never invent facts.\n\n"
              f"Transcript:\n{transcript}")
    return _ask(_P(), prompt, schema, max_tokens=2000)


def content_pack(proj: Project, transcript: str) -> dict | None:
    """Carousel title + exact quotes, and a newsletter / blog post, from the episode's own words."""
    schema = {"type": "object", "additionalProperties": False,
              "required": ["carousel_title", "quotes", "newsletter_title", "newsletter_body"],
              "properties": {
                  "carousel_title": _str("cover headline for an Instagram carousel, max 6 words, the episode's big idea"),
                  "quotes": {"type": "array", "items": _str("a quote copied WORD FOR WORD from the transcript, 6-18 words, that stands alone")},
                  "newsletter_title": _str("email / blog headline, max 10 words"),
                  "newsletter_body": _str("400-600 words in markdown: a warm opening, 3 short sections with ### subheads built from what was "
                                          "said (quote the speakers exactly where you quote), and a closing line inviting readers to watch the "
                                          "full episode: [link]. No emojis. Never invent facts, numbers or stories.")}}
    b = proj.brand
    prompt = (f"Episode of {b.show_name} ({b.episode_label}). Guests: {b.guest_line} {b.guest_subline}.\n"
              f"Write a carousel (title + 4 quotes) and a newsletter from this transcript. Quotes must be copied exactly.\n\n"
              f"Transcript:\n{transcript[:60000]}")
    return _ask(proj, prompt, schema)


def reel_phrases(model: str, words: list[str]) -> list[dict] | None:
    """Split a reel's words into on-screen phrases and mark each phrase's payoff (shown big)."""
    class _P:
        llm_model = model
    item = {"type": "object", "additionalProperties": False, "required": ["start", "end", "hero_start"],
            "properties": {"start": {"type": "integer"}, "end": {"type": "integer"}, "hero_start": {"type": "integer"}}}
    schema = {"type": "object", "additionalProperties": False, "required": ["phrases"],
              "properties": {"phrases": {"type": "array", "items": item}}}
    numbered = " ".join(f"{i}:{w}" for i, w in enumerate(words))
    prompt = ("You are designing kinetic on-screen text for a short vertical video. Split the spoken words into phrases of "
              "3-9 words that follow natural speech. In each phrase, the last 1-3 words that carry the meaning (the payoff, e.g. "
              "'a blessing in disguise', 'body language', 'relax') are shown big; the words before them are a small lead-in. "
              "Return every word exactly once, in order, as index ranges: start, end (inclusive) and hero_start (first payoff word, "
              "start <= hero_start <= end). Avoid starting a payoff on a filler word like 'the', 'to' or 'a' unless needed.\n\n"
              f"Words: {numbered}")
    r = _ask(_P(), prompt, schema, max_tokens=8000)
    return r["phrases"] if r else None
