import { APP_NAME } from "@/lib/brand";

/** EpisodeOS mark: a 2x2 grid of cameras; the green top-left square is the "active camera". */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true">
      <rect x="2" y="2" width="13" height="13" rx="3.5" fill="#19E3A1" />
      <rect x="17" y="2" width="13" height="13" rx="3.5" fill="#1E1E24" />
      <rect x="2" y="17" width="13" height="13" rx="3.5" fill="#1E1E24" />
      <rect x="17" y="17" width="13" height="13" rx="3.5" fill="#1F6FFF" />
    </svg>
  );
}

/** Wordmark: "Episode" in Sora 700 followed by a small blue-to-green "OS" pill. */
export default function Logo({ size = 28 }: { size?: number }) {
  const head = APP_NAME.endsWith("OS") ? APP_NAME.slice(0, -2) : APP_NAME;
  return (
    <span className="logo" aria-label={APP_NAME}>
      <LogoMark size={size} />
      <span className="word">{head}{APP_NAME.endsWith("OS") && <span className="os">OS</span>}</span>
    </span>
  );
}
