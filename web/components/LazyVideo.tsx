"use client";
import { useEffect, useRef, useState } from "react";

/** A <video> that only starts loading once it's about to scroll into view. */
export default function LazyVideo({ src, style, className }: { src: string; style?: React.CSSProperties; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null); const [show, setShow] = useState(false);
  useEffect(() => {
    const el = ref.current; if (!el) return;
    const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { setShow(true); io.disconnect(); } }, { rootMargin: "300px" });
    io.observe(el); return () => io.disconnect();
  }, []);
  return <video ref={ref} className={className} style={style} controls playsInline preload="metadata" src={show && src ? `${src}#t=0.1` : undefined} />;
}
