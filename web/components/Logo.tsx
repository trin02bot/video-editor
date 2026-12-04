import { APP_NAME } from "@/lib/brand";

/** App mark (Tubbs Marketing family): a white play triangle with a Tubbs-blue waveform. */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <path d="M6 6.5v19l13.5-9.5L6 6.5Z" fill="#F5F5F4" />
      <path d="M22.5 12v8M26 9v14M29.5 13v6" stroke="#2F8BFF" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export default function Logo({ size = 28 }: { size?: number }) {
  // last word styled as the accent when it is short ("AI", "TV", "Pro"); the name itself lives in lib/brand.ts
  const words = APP_NAME.split(" "); const last = words[words.length - 1];
  const tail = words.length > 1 && last.length <= 4 ? last : ""; const head = tail ? words.slice(0, -1).join(" ") : APP_NAME;
  return (
    <span className="logo">
      <LogoMark size={size} />
      <span className="word">{head}{tail && <> <span className="ai">{tail}</span></>}</span>
    </span>
  );
}
