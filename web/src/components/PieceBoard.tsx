// Board with pieces (react-chessboard), styled to match the square trainer board.
import { Chess } from "chess.js";
import { useEffect, useState, type CSSProperties, type MouseEvent as ReactMouseEvent } from "react";
import { Chessboard } from "react-chessboard";
import type { Side } from "../api";
import { toggleShape, type Shape, type ShapeColor } from "../lib/lines";

export interface BoardArrow {
  from: string;
  to: string;
  kind: "good" | "bad" | "info";
}

const ARROW_COLORS: Record<BoardArrow["kind"], string> = {
  good: "rgba(31, 138, 76, 0.85)",
  bad: "rgba(200, 56, 43, 0.85)",
  info: "rgba(42, 120, 214, 0.8)",
};

const PROMO_PIECES: { p: string; label: string; white: string; black: string }[] = [
  { p: "q", label: "Queen", white: "♕", black: "♛" },
  { p: "r", label: "Rook", white: "♖", black: "♜" },
  { p: "b", label: "Bishop", white: "♗", black: "♝" },
  { p: "n", label: "Knight", white: "♘", black: "♞" },
];

interface Props {
  id: string;
  fen: string;
  orientation: Side;
  arrows?: BoardArrow[];
  /** When given, pieces can be dragged; called with a legal move's UCI. */
  onMove?: (uci: string) => void;
  showNotation?: boolean;
  /** Only pieces of this colour can be dragged (default: side to move). */
  movableColor?: Side;
  /** Ask which piece to promote to instead of always queening. */
  askPromotion?: boolean;
  /** Highlight a move (UCI), e.g. the last one played. */
  lastMove?: string | null;
  /** Click a square (e.g. to pick pieces in a drill). */
  onSquareClick?: (square: string) => void;
  /** Coloured square marks: picked / good / bad / missed. */
  marks?: Record<string, SquareMark>;
  /** My drawings (arrows / marked squares). With onShapesChange they're saved by the caller. */
  shapes?: Shape[];
  onShapesChange?: (s: Shape[]) => void;
  /** Allow drawing without saving (cleared when the position changes). */
  drawable?: boolean;
}

// right-click a square to mark it, right-drag for an arrow; Shift = red, Alt = blue, Shift+Alt = yellow
export const SHAPE_COLORS: Record<ShapeColor, string> = {
  green: "rgba(21, 120, 27, 0.8)", red: "rgba(200, 40, 40, 0.8)", blue: "rgba(0, 72, 170, 0.8)", yellow: "rgba(230, 143, 0, 0.85)",
};
function shapeColor(e: { shiftKey: boolean; altKey: boolean; ctrlKey: boolean; metaKey: boolean }): ShapeColor {
  if ((e.shiftKey && e.altKey) || e.metaKey) return "yellow";
  if (e.shiftKey || e.ctrlKey) return "red";
  if (e.altKey) return "blue";
  return "green";
}
const ring = (c: string) =>
  `radial-gradient(circle, transparent 0 60%, ${c} 61% 70%, transparent 71%)`;

export type SquareMark = "pick" | "good" | "bad" | "miss";
const MARK_STYLE: Record<SquareMark, CSSProperties> = {
  pick: { boxShadow: "inset 0 0 0 4px rgba(42, 120, 214, 0.95)" },
  good: { boxShadow: "inset 0 0 0 4px rgba(31, 138, 76, 0.95)", background: "rgba(31, 138, 76, 0.25)" },
  bad: { boxShadow: "inset 0 0 0 4px rgba(200, 56, 43, 0.95)" },
  miss: { boxShadow: "inset 0 0 0 4px rgba(214, 140, 20, 0.95)", background: "rgba(214, 140, 20, 0.25)" },
};

export function PieceBoard({
  id, fen, orientation, arrows = [], onMove, showNotation = true, movableColor, askPromotion = false, lastMove,
  onSquareClick, marks, shapes, onShapesChange, drawable,
}: Props) {
  const [pending, setPending] = useState<{ from: string; to: string; color: Side } | null>(null);
  const [local, setLocal] = useState<Shape[]>([]);
  const [drawStart, setDrawStart] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const canDraw = !!onShapesChange || !!drawable;
  const drawn = onShapesChange ? shapes ?? [] : drawable ? local : shapes ?? [];
  const commit = (list: Shape[]) => (onShapesChange ? onShapesChange(list) : setLocal(list));
  useEffect(() => { if (!onShapesChange) setLocal([]); }, [fen, onShapesChange]);
  useEffect(() => {
    if (!drawStart) return;
    const up = (e: MouseEvent) => { if (e.button === 2) { setDrawStart(null); setHover(null); } };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, [drawStart]);
  const squareStyles: Record<string, CSSProperties> = {};
  if (lastMove) {
    squareStyles[lastMove.slice(0, 2)] = { boxShadow: "inset 0 0 0 100px rgba(240, 200, 60, 0.38)" };
    squareStyles[lastMove.slice(2, 4)] = { boxShadow: "inset 0 0 0 100px rgba(240, 200, 60, 0.38)" };
  }
  for (const [sq, m] of Object.entries(marks ?? {})) squareStyles[sq] = { ...squareStyles[sq], ...MARK_STYLE[m] };
  for (const sh of drawn) if (!sh.to) squareStyles[sh.from] = { ...squareStyles[sh.from], backgroundImage: ring(SHAPE_COLORS[sh.color]) };
  const drawnArrows = drawn.filter((sh) => sh.to).map((sh) => ({ startSquare: sh.from, endSquare: sh.to!, color: SHAPE_COLORS[sh.color] }));
  if (drawStart && hover && hover !== drawStart) drawnArrows.push({ startSquare: drawStart, endSquare: hover, color: "rgba(21, 120, 27, 0.45)" });

  return (
    <div className="piece-board" onContextMenu={canDraw ? (e) => e.preventDefault() : undefined}>
      <Chessboard
        options={{
          id,
          position: fen,
          boardOrientation: orientation,
          showNotation,
          allowDragging: !!onMove && !pending,
          allowDrawingArrows: false,
          animationDurationInMs: 150,
          squareStyles,
          arrows: [...arrows.map((a) => ({ startSquare: a.from, endSquare: a.to, color: ARROW_COLORS[a.kind] })), ...drawnArrows],
          onSquareMouseDown: canDraw ? ({ square }, e: ReactMouseEvent) => {
            if (e.button === 2) { setDrawStart(square); setHover(square); }
          } : undefined,
          onMouseOverSquare: canDraw ? ({ square }) => { if (drawStart) setHover(square); } : undefined,
          onSquareMouseUp: canDraw ? ({ square }, e: ReactMouseEvent) => {
            if (e.button !== 2 || !drawStart) return;
            const color = shapeColor(e);
            commit(toggleShape(drawn, drawStart === square ? { from: square, color } : { from: drawStart, to: square, color }));
            setDrawStart(null); setHover(null);
          } : undefined,
          lightSquareStyle: { backgroundColor: "var(--sq-light)" },
          darkSquareStyle: { backgroundColor: "var(--sq-dark)" },
          lightSquareNotationStyle: { color: "var(--coord-on-light)" },
          darkSquareNotationStyle: { color: "var(--coord-on-dark)" },
          onSquareClick: onSquareClick ? ({ square }) => onSquareClick(square) : undefined,
          canDragPiece: ({ piece }) => {
            const want = movableColor ?? (fen.split(" ")[1] === "w" ? "white" : "black");
            return piece.pieceType[0] === (want === "white" ? "w" : "b");
          },
          onPieceDrop: ({ piece, sourceSquare, targetSquare }) => {
            if (!onMove || !targetSquare) return false;
            const uci = legalUci(fen, sourceSquare, targetSquare);
            if (!uci) return false;
            if (askPromotion && uci.length === 5) {
              setPending({ from: sourceSquare, to: targetSquare, color: piece.pieceType[0] === "w" ? "white" : "black" });
              return false;
            }
            onMove(uci);
            return true;
          },
        }}
      />
      {pending && (
        <div className="promo" role="dialog" aria-label="Choose promotion piece">
          <span>Promote to</span>
          <div className="promo-row">
            {PROMO_PIECES.map((x) => (
              <button key={x.p} title={x.label} aria-label={x.label}
                onClick={() => { onMove?.(pending.from + pending.to + x.p); setPending(null); }}>
                {pending.color === "white" ? x.white : x.black}
              </button>
            ))}
          </div>
          <button className="link" onClick={() => setPending(null)}>Cancel</button>
        </div>
      )}
    </div>
  );
}

/** UCI for a from/to pair if legal (promotions default to queen), else null. */
export function legalUci(fen: string, from: string, to: string): string | null {
  const game = new Chess(fen);
  try {
    const mv = game.move({ from, to, promotion: "q" });
    return mv.from + mv.to + (mv.promotion ?? "");
  } catch {
    return null;
  }
}

/** "1.e4 e6 2.d4" style text for a SAN list starting at ply 1. */
export function formatLine(sans: string[], startPly = 1): string {
  return sans
    .map((s, i) => {
      const ply = startPly + i;
      const n = Math.ceil(ply / 2);
      if (ply % 2 === 1) return `${n}.${s}`;
      return i === 0 ? `${n}...${s}` : s;
    })
    .join(" ");
}

/** "4...Bb4+" / "5.Nf3" label for a single move at a given ply. */
export function moveLabel(ply: number, san: string): string {
  const n = Math.ceil(ply / 2);
  return ply % 2 === 1 ? `${n}.${san}` : `${n}...${san}`;
}
