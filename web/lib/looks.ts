/** The color looks, in the browser: a faithful port of engine/studio/luts.py (keep the two in step).
 *  Used to grade the editor's player live, so picking a look shows it straight away. */

export const LUT_SIZE = 33;
export const LOOK_IDS = ["studio", "late_night", "cinematic", "warm", "clean", "documentary", "mono"] as const;
const ALIASES: Record<string, string> = { punchy: "late_night" };
const NO_LOOK = new Set(["original", "natural", "none"]);
export const resolveLook = (l?: string | null) => { const x = (l ?? "").trim(); return ALIASES[x] ?? x; };
const isLook = (l: string) => (LOOK_IDS as readonly string[]).includes(l);

type V = [number, number, number];
const clip = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mod = (a: number, n: number) => ((a % n) + n) % n;
const luma = (x: V) => 0.2126 * x[0] + 0.7152 * x[1] + 0.0722 * x[2];
const map = (x: V, f: (c: number, i: number) => number): V => [f(x[0], 0), f(x[1], 1), f(x[2], 2)];

function scurve(x: V, amount: number, pivot = 0.45): V {
  if (amount === 0) return x;
  const k = 1 + 3 * amount, lo = Math.tanh(k * (0 - pivot)), hi = Math.tanh(k * (1 - pivot)), m = Math.min(1, amount * 1.6);
  return map(x, (c) => c + ((Math.tanh(k * (c - pivot)) - lo) / (hi - lo) - c) * m);
}
function skin(x: V): number {
  const [r, g, b] = x, mx = Math.max(r, g, b), mn = Math.min(r, g, b), c = mx - mn + 1e-6;
  const h = (mx === r ? mod((g - b) / c, 6) : mx === g ? (b - r) / c + 2 : (r - g) / c + 4) * 60;
  const sat = c / (mx + 1e-6);
  const w = Math.exp(-(((mod(h + 180, 360) - 180 - 25) / 22) ** 2));
  return w * clip((sat - 0.08) / 0.15) * clip((mx - 0.08) / 0.15);
}
function sat(x: V, s: number, keep = 0.6): V {
  const y = luma(x), se = s + (1 - s) * keep * skin(x);
  return map(x, (c) => y + (c - y) * se);
}
function split(x: V, sh: V, hi: V, keep = 0.7): V {
  const y = luma(x), ws = clip(1 - y / 0.5) ** 1.5, wh = clip((y - 0.5) / 0.5) ** 1.5, k = 1 - keep * skin(x);
  return map(x, (c, i) => c + k * (ws * sh[i] + wh * hi[i]));
}
const levels = (x: V, lift = 0, gain = 1, gamma = 1): V => map(x, (c) => clip(lift + c * (gain - lift)) ** (1 / gamma));
function rolloff(c: number, knee = 0.85) {
  if (c <= knee) return c;
  return knee + (1 - knee) * (1 - Math.exp(-((c - knee) / (1 - knee)) * 1.6)) / (1 - Math.exp(-1.6));
}

export function transform(look: string, x: V): V {
  look = resolveLook(look);
  if (look === "studio") {
    x = levels(x, 0.012, 1.03, 1.04); x = scurve(x, 0.12, 0.42); x = split(x, [-0.004, 0, 0.008], [0.014, 0.004, -0.012]); x = sat(x, 1.08, 0.7);
  } else if (look === "late_night") {
    x = levels(x, -0.012, 1.01); x = scurve(x, 0.32, 0.45); x = split(x, [-0.012, -0.002, 0.02], [0.018, 0.006, -0.016]); x = sat(x, 1.12, 0.65);
  } else if (look === "cinematic") {
    x = scurve(x, 0.24, 0.46); x = split(x, [-0.022, 0.006, 0.03], [0.022, 0.006, -0.02], 0.8); x = sat(x, 1.02, 0.6); x = levels(x, 0.014, 0.985);
  } else if (look === "warm") {
    x = [x[0] * 1.035, x[1] * 1.005, x[2] * 0.955]; x = scurve(x, 0.1, 0.42); x = levels(x, 0.028, 0.99, 1.03); x = sat(x, 1.04, 0.6);
  } else if (look === "clean") {
    x = levels(x, 0, 1.02, 1.02); x = scurve(x, 0.18, 0.45); x = sat(x, 1.05, 0.7);
  } else if (look === "documentary") {
    x = scurve(x, 0.16, 0.46); x = split(x, [-0.008, 0.006, 0.006], [0.008, 0.004, -0.004]); x = sat(x, 0.84, 0.5); x = levels(x, 0.03, 0.975);
  } else if (look === "mono") {
    const y = 0.3 * x[0] + 0.59 * x[1] + 0.11 * x[2]; x = scurve([y, y, y], 0.3, 0.45); x = levels(x, 0.01, 0.99);
  }
  return map(x, (c) => clip(rolloff(clip(c, 0, 1.2))));
}

function graded(look: string, s: number, x: V): V {
  if (!isLook(look) || s <= 0) return x;
  const t = transform(look, x), k = Math.min(s, 1);
  return map(x, (c, i) => c + (t[i] - c) * k);
}

/** RGBA float LUT (size^3, red fastest) that turns a video already graded with `baked` into `target`.
 *  The baked look is undone by solving for the color it came from; black & white can't be undone. Null = nothing to do. */
export function previewLut(baked: { look?: string | null; strength?: number }, target: { look?: string | null; strength?: number }): Float32Array | null {
  const b = resolveLook(baked.look), t = resolveLook(target.look);
  const bs = Math.round((baked.strength ?? 1) * 100) / 100, ts = Math.round((target.strength ?? 1) * 100) / 100;
  const bOn = isLook(b) && b !== "mono" && bs > 0, tOn = isLook(t) && ts > 0;
  if ((b === t && bs === ts) || (!bOn && !tOn) || (NO_LOOK.has(t) && NO_LOOK.has(b))) return null;
  const N = LUT_SIZE, out = new Float32Array(N * N * N * 4);
  let o = 0;
  for (let bi = 0; bi < N; bi++) for (let gi = 0; gi < N; gi++) for (let ri = 0; ri < N; ri++) {
    const y: V = [ri / (N - 1), gi / (N - 1), bi / (N - 1)];
    let x: V = y;
    if (bOn) {                                        // undo the look in the video: find x with baked(x) = y
      for (let it = 0; it < 40; it++) {
        const f = graded(b, bs, x);
        const e = Math.abs(y[0] - f[0]) + Math.abs(y[1] - f[1]) + Math.abs(y[2] - f[2]);
        x = map(x, (c, i) => clip(c + 0.9 * (y[i] - f[i])));
        if (e < 1e-4) break;
      }
    }
    const z = tOn ? graded(t, ts, x) : x;
    out[o++] = z[0]; out[o++] = z[1]; out[o++] = z[2]; out[o++] = 1;
  }
  return out;
}
