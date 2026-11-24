// Board with pieces (react-chessboard), styled to match the square trainer board.
import { Chess } from "chess.js";
import { Chessboard } from "react-chessboard";
import type { Side } from "../api";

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

interface Props {
  id: string;
  fen: string;
  orientation: Side;
  arrows?: BoardArrow[];
  /** When given, pieces can be dragged; called with a legal move's UCI. */
  onMove?: (uci: string) => void;
  showNotation?: boolean;
}

export function PieceBoard({ id, fen, orientation, arrows = [], onMove, showNotation = true }: Props) {
  return (
    <div className="piece-board">
      <Chessboard
        options={{
          id,
          position: fen,
          boardOrientation: orientation,
          showNotation,
          allowDragging: !!onMove,
          allowDrawingArrows: false,
          animationDurationInMs: 150,
          arrows: arrows.map((a) => ({ startSquare: a.from, endSquare: a.to, color: ARROW_COLORS[a.kind] })),
          lightSquareStyle: { backgroundColor: "var(--sq-light)" },
          darkSquareStyle: { backgroundColor: "var(--sq-dark)" },
          lightSquareNotationStyle: { color: "var(--coord-on-light)" },
          darkSquareNotationStyle: { color: "var(--coord-on-dark)" },
          onPieceDrop: ({ sourceSquare, targetSquare }) => {
            if (!onMove || !targetSquare) return false;
            const uci = legalUci(fen, sourceSquare, targetSquare);
            if (!uci) return false;
            onMove(uci);
            return true;
          },
        }}
      />
    </div>
  );
}

/** UCI for a from/to pair if legal (auto-queens promotions), else null. */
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
