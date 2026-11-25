// Wins / draws / losses as one bar, from my side. Always paired with the numbers in text (title + nearby label),
// so the colours aren't the only way to read it.
export function WdlBar({ w, d, l, small }: { w: number; d: number; l: number; small?: boolean }) {
  const n = w + d + l;
  if (!n) return <span className={`wdl${small ? " small" : ""} empty`} />;
  const pc = (x: number) => `${(100 * x) / n}%`;
  return (
    <span className={`wdl${small ? " small" : ""}`} role="img"
      aria-label={`${w} won, ${d} drawn, ${l} lost`} title={`${w} won · ${d} drawn · ${l} lost (${n} games)`}>
      {w > 0 && <span className="w" style={{ width: pc(w) }} />}
      {d > 0 && <span className="d" style={{ width: pc(d) }} />}
      {l > 0 && <span className="l" style={{ width: pc(l) }} />}
    </span>
  );
}
