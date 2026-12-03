/** ShowRunner AI mark (Tubbs Marketing family): a white play triangle with a Tubbs-blue waveform. */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <path d="M6 6.5v19l13.5-9.5L6 6.5Z" fill="#F5F5F4" />
      <path d="M22.5 12v8M26 9v14M29.5 13v6" stroke="#2F8BFF" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}

export default function Logo({ size = 28 }: { size?: number }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      <span className="word">ShowRunner <span className="ai">AI</span></span>
    </span>
  );
}
