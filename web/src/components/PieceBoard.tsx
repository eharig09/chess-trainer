// Board with pieces (react-chessboard), styled to match the square trainer board.
import { Chess } from "chess.js";
import { useEffect, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent } from "react";
import { useFlip } from "../lib/flip";
import { Chessboard } from "react-chessboard";
import type { Side } from "../api";
import { toggleShape, type Shape, type ShapeColor } from "../lib/lines";
import { ANIMATION_MS, useSettings } from "../lib/settings";
import { moveSoundBetween, playMoveSound } from "../lib/feedback";

export interface BoardArrow {
  from: string;
  to: string;
  kind: "good" | "bad" | "info" | "faint" | "hover";
}

const ARROW_COLORS: Record<BoardArrow["kind"], string> = {
  good: "rgba(31, 138, 76, 0.85)",
  bad: "rgba(200, 56, 43, 0.85)",
  info: "rgba(42, 120, 214, 0.8)",
  faint: "rgba(42, 120, 214, 0.35)",       // other engine candidates, or the moves leading up to a hovered one
  hover: "rgba(230, 143, 0, 0.9)",         // the move under the mouse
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
  /** Corner letters on squares. */
  tags?: Record<string, SquareTag>;
  /** Drawings shown on the board (controlled). Use with onShapesChange, e.g. from useDrawings. */
  shapes?: Shape[];
  onShapesChange?: (s: Shape[]) => void;
  /** Allow drawing with the board keeping them itself (cleared when the position changes). */
  drawable?: boolean;
}

// Like Lichess: right-click a square to circle it, right-drag for an arrow, left-click clears.
// Colours: plain green, Shift/Ctrl red, Alt/Meta blue, Shift+Alt yellow.
export const SHAPE_COLORS: Record<ShapeColor, string> = {
  green: "rgba(21, 120, 27, 0.8)", red: "rgba(200, 40, 40, 0.8)", blue: "rgba(0, 72, 170, 0.8)", yellow: "rgba(230, 143, 0, 0.85)",
};
function shapeColor(e: { shiftKey: boolean; altKey: boolean; ctrlKey: boolean; metaKey: boolean }): ShapeColor {
  const red = e.shiftKey || e.ctrlKey, blue = e.altKey || e.metaKey;
  if (red && blue) return "yellow";
  if (red) return "red";
  if (blue) return "blue";
  return "green";
}
const squareOf = (e: ReactMouseEvent) =>
  (e.target as HTMLElement).closest?.("[data-square]")?.getAttribute("data-square") ?? null;
const ring = (c: string) =>
  `radial-gradient(circle, transparent 0 60%, ${c} 61% 70%, transparent 71%)`;

export type SquareMark = "pick" | "good" | "bad" | "miss" | "zone" | "loose" | "hang";
const MARK_STYLE: Record<SquareMark, CSSProperties> = {
  pick: { boxShadow: "inset 0 0 0 4px rgba(42, 120, 214, 0.95)" },
  good: { boxShadow: "inset 0 0 0 4px rgba(31, 138, 76, 0.95)", backgroundColor: "rgba(31, 138, 76, 0.25)" },
  bad: { boxShadow: "inset 0 0 0 4px rgba(200, 56, 43, 0.95)" },
  miss: { boxShadow: "inset 0 0 0 4px rgba(214, 140, 20, 0.95)", backgroundColor: "rgba(214, 140, 20, 0.25)" },
  zone: { boxShadow: "inset 0 0 0 100px rgba(42, 120, 214, 0.28)" },
  loose: { boxShadow: "inset 0 0 0 4px rgba(214, 140, 20, 0.95)" },
  hang: { boxShadow: "inset 0 0 0 4px rgba(200, 56, 43, 0.95)", backgroundColor: "rgba(200, 56, 43, 0.28)" },
};
/** A letter in a square's top corner (e.g. L / H in the scan), so a mark doesn't rely on colour alone. */
export interface SquareTag { text: string; color: string }
const tagImage = (t: SquareTag) => `url("data:image/svg+xml,${encodeURIComponent(
  `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><circle cx='86' cy='14' r='12.5' fill='${t.color}' stroke='white' stroke-width='2'/>` +
  `<text x='86' y='20' font-family='Arial' font-weight='700' font-size='17' fill='white' text-anchor='middle'>${t.text}</text></svg>`)}")`;

export function PieceBoard({
  id, fen, orientation, arrows = [], onMove, showNotation = true, movableColor, askPromotion = false, lastMove,
  onSquareClick, marks, tags, shapes, onShapesChange, drawable,
}: Props) {
  const [settings] = useSettings();
  const { flipped } = useFlip();
  const shownOrientation: Side = flipped ? (orientation === "white" ? "black" : "white") : orientation;
  const [pending, setPending] = useState<{ from: string; to: string; color: Side } | null>(null);
  const [local, setLocal] = useState<Shape[]>([]);
  const [draw, setDraw] = useState<{ from: string; over: string; color: ShapeColor } | null>(null);
  const canDraw = !!onShapesChange || !!drawable;
  const drawn = onShapesChange ? shapes ?? [] : local;
  const commit = (list: Shape[]) => (onShapesChange ? onShapesChange(list) : setLocal(list));
  const drawnRef = useRef(drawn);
  drawnRef.current = drawn;
  const commitRef = useRef(commit);
  commitRef.current = commit;
  useEffect(() => { setLocal([]); setDraw(null); }, [fen]);
  // a knock when the position moves on by one legal move: at once for a piece you dropped, and as an animated move
  // (the opponent's reply, stepping through a game) lands
  const prevFen = useRef(fen);
  const dropped = useRef<{ uci: string; at: number } | null>(null);
  useEffect(() => {
    const before = prevFen.current;
    prevFen.current = fen;
    // only a drop from just now: a drill can refuse the move and leave the position as it was
    const mine = dropped.current && performance.now() - dropped.current.at < 500 ? dropped.current.uci : null;
    dropped.current = null;
    if (before === fen) return;
    const kind = moveSoundBetween(before, fen, mine ?? lastMove);
    if (kind) playMoveSound(kind, mine ? 0 : ANIMATION_MS[settings.animation]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fen]);
  // suggestion arrows (engine, hover, mistakes) can be clicked away; they come back when the position or the
  // arrows themselves change
  const arrowSig = arrows.map((a) => `${a.from}${a.to}${a.kind}`).join(",");
  const [arrowsHidden, setArrowsHidden] = useState(false);
  useEffect(() => { setArrowsHidden(false); }, [fen, arrowSig]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || (e.target as HTMLElement).closest("input, textarea, select")) return;
      setDraw(null);
      setArrowsHidden(true);
      if (drawnRef.current.length) commitRef.current([]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!draw) return;                       // a right-drag released off the board draws nothing
    const up = (e: MouseEvent) => { if (e.button === 2) setDraw(null); };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, [draw]);
  const onDown = (e: ReactMouseEvent) => {
    if (e.button === 0 && !(canDraw && drawn.length) && arrows.length) setArrowsHidden(true);   // click away the suggestions
    if (!canDraw) return;
    if (e.button === 2) {
      const sq = squareOf(e);
      if (sq) setDraw({ from: sq, over: sq, color: shapeColor(e) });
    } else if (e.button === 0 && drawn.length) {
      commit([]);                            // a left click clears the drawings
    }
  };
  const onOver = (e: ReactMouseEvent) => {
    if (!draw) return;
    const sq = squareOf(e);
    const color = shapeColor(e);
    if (sq && (sq !== draw.over || color !== draw.color)) setDraw({ ...draw, over: sq, color });
  };
  const onUp = (e: ReactMouseEvent) => {
    if (e.button !== 2 || !draw) return;
    const sq = squareOf(e) ?? draw.over;
    const color = shapeColor(e);
    commit(toggleShape(drawn, sq === draw.from ? { from: sq, color } : { from: draw.from, to: sq, color }));
    setDraw(null);
  };
  const squareStyles: Record<string, CSSProperties> = {};
  if (lastMove) {
    squareStyles[lastMove.slice(0, 2)] = { boxShadow: "inset 0 0 0 100px rgba(240, 200, 60, 0.38)" };
    squareStyles[lastMove.slice(2, 4)] = { boxShadow: "inset 0 0 0 100px rgba(240, 200, 60, 0.38)" };
  }
  for (const [sq, m] of Object.entries(marks ?? {})) squareStyles[sq] = { ...squareStyles[sq], ...MARK_STYLE[m] };
  for (const [sq, t] of Object.entries(tags ?? {})) squareStyles[sq] = { ...squareStyles[sq], backgroundImage: tagImage(t) };
  for (const sh of drawn) if (!sh.to) squareStyles[sh.from] = { ...squareStyles[sh.from], backgroundImage: ring(SHAPE_COLORS[sh.color]) };
  const drawnArrows = drawn.filter((sh) => sh.to).map((sh) => ({ startSquare: sh.from, endSquare: sh.to!, color: SHAPE_COLORS[sh.color] }));
  if (draw && draw.over !== draw.from) drawnArrows.push({ startSquare: draw.from, endSquare: draw.over, color: SHAPE_COLORS[draw.color].replace(/[\d.]+\)$/, "0.5)") });

  return (
    <div className="piece-board" onContextMenu={canDraw ? (e) => e.preventDefault() : undefined}
      onMouseDownCapture={onDown} onMouseMove={onOver} onMouseUpCapture={onUp}>
      <Chessboard
        options={{
          // the board looks its squares up with a CSS selector built from the id, so keep it to safe characters
          // ("li:abc" crashed the page on the first move)
          id: id.replace(/[^A-Za-z0-9_-]/g, "_"),
          position: fen,
          boardOrientation: shownOrientation,
          showNotation: showNotation && settings.coords,
          allowDragging: !!onMove && !pending,
          allowDrawingArrows: false,
          animationDurationInMs: ANIMATION_MS[settings.animation],
          squareStyles,
          arrows: uniqueArrows([...(arrowsHidden ? [] : arrows.map((a) => ({ startSquare: a.from, endSquare: a.to, color: ARROW_COLORS[a.kind] }))), ...drawnArrows]),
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
            dropped.current = { uci, at: performance.now() };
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
                onClick={() => {
                  const uci = pending.from + pending.to + x.p;
                  dropped.current = { uci, at: performance.now() };
                  onMove?.(uci);
                  setPending(null);
                }}>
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

/** One arrow per pair of squares, the last one winning (a drawing over a suggestion, the drag preview over an existing
 *  drawing). react-chessboard keys arrows by their squares only, so two arrows on the same squares share a React key
 *  and one of them can be left behind on the board after an update: a "stuck" arrow nothing can remove. */
export function uniqueArrows<T extends { startSquare: string; endSquare: string }>(list: T[]): T[] {
  const byKey = new Map<string, T>();
  for (const a of list) {
    const k = `${a.startSquare}-${a.endSquare}`;
    byKey.delete(k);
    byKey.set(k, a);
  }
  return [...byKey.values()];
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
