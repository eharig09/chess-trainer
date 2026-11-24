// Win-chance graph for one game (single series: my win %, 0–100). Click to jump to a move.
import { useState } from "react";

export interface GraphMark {
  ply: number;
  label: string;
  kind: "you" | "engine";
}

interface Props {
  curve: { ply: number; win: number | null }[];
  dots?: { ply: number; severity: "blunder" | "mistake" | "inaccuracy" }[];
  marks?: GraphMark[];
  cursor?: number;
  labelFor: (ply: number) => string;
  onSelect?: (ply: number) => void;
}

const W = 640;
const H = 170;
const PAD = { l: 34, r: 8, t: 12, b: 20 };

export function EvalGraph({ curve, dots = [], marks = [], cursor, labelFor, onSelect }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const maxPly = Math.max(1, curve[curve.length - 1]?.ply ?? 1);
  const x = (ply: number) => PAD.l + ((W - PAD.l - PAD.r) * ply) / maxPly;
  const y = (w: number) => PAD.t + ((H - PAD.t - PAD.b) * (100 - w)) / 100;
  const pts = curve.filter((c) => c.win !== null) as { ply: number; win: number }[];
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.ply).toFixed(1)},${y(p.win).toFixed(1)}`).join(" ");
  const area = pts.length ? `${line} L${x(pts[pts.length - 1].ply)},${y(50)} L${x(pts[0].ply)},${y(50)} Z` : "";
  const winAt = (ply: number) => curve.find((c) => c.ply === ply)?.win ?? null;

  const plyFromEvent = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    return Math.max(0, Math.min(maxPly, Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * maxPly)));
  };
  const hv = hover ?? null;
  const hvWin = hv !== null ? winAt(hv) : null;

  return (
    <div className="eval-graph">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Your winning chances through the game"
        onMouseMove={(e) => setHover(plyFromEvent(e))} onMouseLeave={() => setHover(null)}
        onClick={(e) => onSelect?.(plyFromEvent(e))}>
        {[0, 50, 100].map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} className={v === 50 ? "eg-mid" : "eg-grid"} />
            <text x={PAD.l - 6} y={y(v) + 4} className="eg-axis" textAnchor="end">{v}%</text>
          </g>
        ))}
        <path d={area} className="eg-area" />
        <path d={line} className="eg-line" />
        {marks.map((m) => (
          <g key={m.kind + m.ply}>
            <line x1={x(m.ply)} x2={x(m.ply)} y1={PAD.t} y2={H - PAD.b} className={`eg-mark eg-${m.kind}`} />
            <text x={x(m.ply) + 4} y={m.kind === "you" ? PAD.t + 10 : PAD.t + 24} className={`eg-mark-label eg-${m.kind}`}>{m.label}</text>
          </g>
        ))}
        {dots.map((d) => {
          const w = winAt(d.ply);
          return w === null ? null : (
            <circle key={d.ply} cx={x(d.ply)} cy={y(w)} r={d.severity === "blunder" ? 5 : 4}
              className={`eg-dot eg-${d.severity}`} />
          );
        })}
        {cursor !== undefined && <line x1={x(cursor)} x2={x(cursor)} y1={PAD.t} y2={H - PAD.b} className="eg-cursor" />}
        {hv !== null && <line x1={x(hv)} x2={x(hv)} y1={PAD.t} y2={H - PAD.b} className="eg-hover" />}
      </svg>
      <p className="eg-tip small" aria-live="polite">
        {hv !== null && hv > 0
          ? `${labelFor(hv)}: ${hvWin !== null ? `${Math.round(hvWin)}% for you` : "not analysed"}`
          : "Your winning chances after each move. Click to jump there."}
      </p>
    </div>
  );
}
