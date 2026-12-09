// A free analysis board for any position: play moves for both sides, keep every line, draw, ask the engine.
// Used after a puzzle (tactics, theme practice) to explore other lines. `children` (e.g. the puzzle result) sit
// above the engine lines.
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Side } from "../api";
import { useDrawings } from "../lib/useDrawings";
import { useLines } from "../lib/useLines";
import { EnginePanel } from "./Annotate";
import { BookPanel } from "./BookPanel";
import { START_FEN } from "../lib/lines";
import { MoveTree } from "./MoveTree";
import { PieceBoard, type BoardArrow } from "./PieceBoard";
import { MaterialBar } from "./MaterialBar";
import { MovesPanel, Workspace, type ToolTab } from "./Workspace";

/** What `children` given as a function can use: the position shown, and a way to show another. */
export interface AnalysisNav { path: string[]; goTo: (p: string[]) => void }

export function AnalysisBoard({ id, startFen, base = [], extra = [], orientation, engine = true, book = true, onClose, children, mainLabel = "Result",
  startAt = 0, startTab, closeLabel = "← Back to the position", markClass, arrowsAt }: {
  id: string; startFen: string; base?: string[]; extra?: string[][]; orientation: Side; engine?: boolean; onClose?: () => void;
  /** The opening book tab (master games, club players, my games). */
  book?: boolean;
  children?: ReactNode | ((nav: AnalysisNav) => ReactNode);
  closeLabel?: string;
  /** An extra class for a move in the move list (e.g. "key-move"). */
  markClass?: (p: string[]) => string;
  /** Arrows to draw at a position (beside the engine's). */
  arrowsAt?: (path: string[]) => BoardArrow[];
  /** Label of the first tab (the children), when there's also an engine tab. */
  mainLabel?: string;
  /** Open this many moves into `base` (0: the start position). */
  startAt?: number;
  /** The tool tab open first ("main" or "engine"). */
  startTab?: "main" | "engine";
}) {
  const lines = useLines({ key: null, startFen, base, locked: extra });
  const opened = useRef(false);
  useEffect(() => {
    if (opened.current || !startAt) return;
    opened.current = true;
    lines.goTo(base.slice(0, startAt));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const drawings = useDrawings([], lines.path.join(" "));
  const [engArrows, setEngArrows] = useState<BoardArrow[]>([]);
  const [bookArrows, setBookArrows] = useState<BoardArrow[]>([]);
  const [tab, setTab] = useState<string | undefined>(startTab);
  const tabs: ToolTab[] = [
    ...(children || onClose ? [{ key: "main", label: mainLabel, content: (
      <div className="pad">
        {onClose && <button className="back-btn" onClick={onClose}>{closeLabel}</button>}
        {typeof children === "function" ? children({ path: lines.path, goTo: lines.goTo }) : children}
      </div>
    ) }] : []),
    ...(engine ? [{ key: "engine", label: "Engine lines", content: (
      <div className="pad">
        <EnginePanel fen={lines.fen} myColor={orientation} onPlay={(u) => lines.goTo([...lines.path, ...u])} onArrows={setEngArrows} />
        <p className="small muted">Click a move to play the line up to there.</p>
      </div>
    ) }] : []),
    ...(book ? [{ key: "book", label: "Opening book", content: (
      <div className="pad">
        <BookPanel fen={lines.fen} color={orientation} path={startFen === START_FEN ? lines.path : null}
          onPlay={(u) => lines.goTo([...lines.path, u])} onArrows={setBookArrows} />
      </div>
    ) }] : []),
  ];
  return (
    <Workspace
      nav={{ prev: lines.prev ? () => lines.goTo(lines.prev!) : null, next: lines.next ? () => lines.goTo(lines.next!) : null }}
      board={<PieceBoard id={`an-${id}`} fen={lines.fen} orientation={orientation} askPromotion arrows={[...(arrowsAt ? arrowsAt(lines.path) : []), ...engArrows, ...bookArrows]}
        lastMove={lines.path[lines.path.length - 1] ?? null} onMove={(u) => lines.goTo([...lines.path, u])}
        shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
      under={<MaterialBar fen={lines.fen} orientation={orientation} />}
      moves={
        <MovesPanel lines={lines} onNav={lines.goTo} allowClear={false}
          head={<span className="small muted">Analysis: drag pieces for either side</span>}>
          <MoveTree tree={lines.tree} startFen={startFen} path={lines.path} line={lines.line} onSelect={lines.goTo}
            cellClass={(p, n) => `${n.locked ? "" : "var-move"} ${markClass?.(p) ?? ""}`} empty="Drag pieces to try a line." />
        </MovesPanel>
      }
      tools={tabs.length > 1 ? tabs : tabs[0]?.content} tab={tab} onTab={setTab}
    />
  );
}
