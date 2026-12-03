/** ShowRunner AI mark: a play triangle whose right edge breaks into a waveform. */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="srg" x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">
          <stop stopColor="#1E90FF" /><stop offset=".55" stopColor="#00E5FF" /><stop offset="1" stopColor="#2BFFB0" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="30" height="30" rx="9" stroke="url(#srg)" strokeWidth="1.5" fill="rgba(0,229,255,0.06)" />
      <path d="M10 9.5v13l9-6.5-9-6.5Z" fill="url(#srg)" />
      <path d="M21.5 13v6M24 11v10M26.5 14v4" stroke="url(#srg)" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

export default function Logo({ size = 30 }: { size?: number }) {
  return (
    <span className="logo">
      <LogoMark size={size} />
      <span className="word">ShowRunner <span className="ai">AI</span></span>
    </span>
  );
}
