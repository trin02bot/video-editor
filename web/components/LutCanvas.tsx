"use client";
import { useEffect, useRef } from "react";
import { LUT_SIZE } from "@/lib/looks";

/** Draws the video through a 3D LUT with WebGL2, laid exactly over the <video>, so a color look shows live.
 *  With no LUT (or no WebGL2) it draws nothing and the plain video shows through. */
export default function LutCanvas({ video, lut }: { video: React.RefObject<HTMLVideoElement>; lut: Float32Array | null }) {
  const cv = useRef<HTMLCanvasElement>(null);
  const gl = useRef<{ g: WebGL2RenderingContext; vt: WebGLTexture; lt: WebGLTexture } | null>(null);
  const ok = useRef(true);

  useEffect(() => {
    const c = cv.current; if (!c || gl.current) return;
    const g = c.getContext("webgl2", { premultipliedAlpha: false, preserveDrawingBuffer: true });
    if (!g) { ok.current = false; return; }
    const sh = (t: number, src: string) => { const s = g.createShader(t)!; g.shaderSource(s, src); g.compileShader(s); return s; };
    const p = g.createProgram()!;
    g.attachShader(p, sh(g.VERTEX_SHADER, `#version 300 es
      in vec2 a; out vec2 uv; void main() { uv = vec2(a.x * .5 + .5, .5 - a.y * .5); gl_Position = vec4(a, 0, 1); }`));
    g.attachShader(p, sh(g.FRAGMENT_SHADER, `#version 300 es
      precision highp float; precision highp sampler3D;
      in vec2 uv; out vec4 o; uniform sampler2D v; uniform sampler3D l; uniform float n;
      void main() { vec3 c = clamp(texture(v, uv).rgb, 0., 1.); o = vec4(texture(l, c * ((n - 1.) / n) + .5 / n).rgb, 1.); }`));
    g.linkProgram(p); g.useProgram(p);
    const b = g.createBuffer(); g.bindBuffer(g.ARRAY_BUFFER, b);
    g.bufferData(g.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), g.STATIC_DRAW);
    const loc = g.getAttribLocation(p, "a"); g.enableVertexAttribArray(loc); g.vertexAttribPointer(loc, 2, g.FLOAT, false, 0, 0);
    const vt = g.createTexture()!; g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, vt);
    for (const [k, v] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, k, v);
    const lt = g.createTexture()!; g.activeTexture(g.TEXTURE1); g.bindTexture(g.TEXTURE_3D, lt);
    for (const [k, v] of [[g.TEXTURE_MIN_FILTER, g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_R, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_3D, k, v);
    g.uniform1i(g.getUniformLocation(p, "v"), 0); g.uniform1i(g.getUniformLocation(p, "l"), 1); g.uniform1f(g.getUniformLocation(p, "n"), LUT_SIZE);
    gl.current = { g, vt, lt };
  }, []);

  useEffect(() => {                                   // new look: upload its LUT
    const s = gl.current; if (!s || !lut) return;
    const { g } = s; g.activeTexture(g.TEXTURE1); g.bindTexture(g.TEXTURE_3D, s.lt);
    g.texImage3D(g.TEXTURE_3D, 0, g.RGBA16F, LUT_SIZE, LUT_SIZE, LUT_SIZE, 0, g.RGBA, g.FLOAT, lut);
  }, [lut]);

  useEffect(() => {                                   // draw each new video frame while a look is previewing
    const v0 = video.current;
    if (!lut || !v0) return;
    // the browser may put video on its own layer above the page; while previewing, the graded canvas is the picture
    let raf = 0, last = "";
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const s = gl.current, v = video.current, c = cv.current;
      if (!s || !v || !c || v.readyState < 2 || !ok.current) return;
      const key = `${v.currentTime}|${c.width}|${c.height}|${v.getBoundingClientRect().width}`;
      if (key === last) return;                       // same frame, same size: nothing to redraw
      last = key;
      const box = v.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
      const vw = v.videoWidth || 16, vh = v.videoHeight || 9, k = Math.min(box.width / vw, box.height / vh);
      const w = vw * k, h = vh * k;                   // letterboxed like the video itself
      Object.assign(c.style, { width: `${w}px`, height: `${h}px`, left: `${(box.width - w) / 2}px`, top: `${(box.height - h) / 2}px` });
      const pw = Math.round(w * dpr), ph = Math.round(h * dpr);
      if (c.width !== pw || c.height !== ph) { c.width = pw; c.height = ph; }
      const { g } = s;
      try {
        g.activeTexture(g.TEXTURE0); g.bindTexture(g.TEXTURE_2D, s.vt);
        g.texImage2D(g.TEXTURE_2D, 0, g.RGB, g.RGB, g.UNSIGNED_BYTE, v);
      } catch { ok.current = false; c.style.display = "none"; v.style.opacity = ""; return; }   // video can't be read: show it ungraded
      g.viewport(0, 0, pw, ph); g.drawArrays(g.TRIANGLE_STRIP, 0, 4);
      c.dataset.look = String(lut.length);
      v.style.opacity = "0";                          // only once the graded picture is really there
    };
    draw();
    const kick = () => { last = ""; };               // a seek or first frame: draw it even while paused
    v0.addEventListener("seeked", kick); v0.addEventListener("loadeddata", kick);
    return () => { cancelAnimationFrame(raf); v0.style.opacity = ""; v0.removeEventListener("seeked", kick); v0.removeEventListener("loadeddata", kick); };
  }, [lut, video]);

  return <canvas ref={cv} aria-hidden style={{ position: "absolute", pointerEvents: "none", display: lut && ok.current ? "block" : "none" }} />;
}
