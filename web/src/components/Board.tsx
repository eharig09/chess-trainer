// Plain SVG chessboard. No pieces yet: the square trainer only needs squares, marks and heat.
// Pieces will be added (or react-chessboard used) for puzzles and opening drills.
import type { Side } from "../api";

export const FILES = "abcdefgh";
export const ALL_SQUARES = Array.from({ length: 64 }, (_, i) => `${FILES[i % 8]}${Math.floor(i / 8) + 1}`);

export const isLight = (sq: string) => (FILES.indexOf(sq[0]) + Number(sq[1]) - 1) % 2 === 1;

export type Mark = "target" | "correct" | "wrong" | "hint";

export interface HeatCell {
  fill: string;
  ink: string;      // text color that contrasts with fill
  label?: string;
}

interface Props {
  orientation: Side;
  showCoords?: boolean;
  marks?: Record<string, Mark>;
  heat?: Record<string, HeatCell>;
  onSquareClick?: (sq: string) => void;
  onSquareHover?: (sq: string | null) => void;
  ariaLabel?: string;
}

const S = 100; // square size in SVG units

function position(sq: string, orientation: Side) {
  const f = FILES.indexOf(sq[0]);
  const r = Number(sq[1]) - 1;
  return orientation === "white" ? { x: f * S, y: (7 - r) * S } : { x: (7 - f) * S, y: r * S };
}

export function Board({ orientation, showCoords = false, marks = {}, heat, onSquareClick, onSquareHover, ariaLabel }: Props) {
  const bottomRank = orientation === "white" ? "1" : "8";
  const leftFile = orientation === "white" ? "a" : "h";

  return (
    <svg
      className={`board${onSquareClick ? " clickable" : ""}`}
      viewBox={`0 0 ${8 * S} ${8 * S}`}
      role="img"
      aria-label={ariaLabel ?? `Chessboard from ${orientation}'s side`}
      onMouseLeave={() => onSquareHover?.(null)}
    >
      {ALL_SQUARES.map((sq) => {
        const { x, y } = position(sq, orientation);
        const light = isLight(sq);
        const h = heat?.[sq];
        const mark = marks[sq];
        return (
          <g key={sq} onClick={() => onSquareClick?.(sq)} onMouseEnter={() => onSquareHover?.(sq)}>
            <rect x={x} y={y} width={S} height={S}
              className={h ? "sq heat" : light ? "sq light" : "sq dark"} style={h ? { fill: h.fill } : undefined} />
            {mark && <rect x={x + 5} y={y + 5} width={S - 10} height={S - 10} rx={8} className={`mark mark-${mark}`} />}
            {mark === "correct" && <text x={x + S / 2} y={y + S / 2 + 14} className="mark-icon">✓</text>}
            {mark === "wrong" && <text x={x + S / 2} y={y + S / 2 + 14} className="mark-icon">✗</text>}
            {h?.label && (
              <text x={x + S / 2} y={y + S / 2 + 8} className="heat-label" style={{ fill: h.ink }}>{h.label}</text>
            )}
            {showCoords && sq[1] === bottomRank && (
              <text x={x + S - 8} y={y + S - 8} className={`coord ${light ? "on-light" : "on-dark"}`} textAnchor="end"
                style={h ? { fill: h.ink, opacity: 0.75 } : undefined}>
                {sq[0]}
              </text>
            )}
            {showCoords && sq[0] === leftFile && (
              <text x={x + 7} y={y + 22} className={`coord ${light ? "on-light" : "on-dark"}`}
                style={h ? { fill: h.ink, opacity: 0.75 } : undefined}>{sq[1]}</text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
