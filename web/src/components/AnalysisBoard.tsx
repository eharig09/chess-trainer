// A free analysis board for any position: play moves for both sides, keep every line, draw, ask the engine.
// Used after a puzzle (tactics, theme practice) to explore other lines. `children` (e.g. the puzzle result) sit
// above the engine lines.
import { useState, type ReactNode } from "react";
import type { Side } from "../api";
import { useDrawings } from "../lib/useDrawings";
import { useLines } from "../lib/useLines";
import { EnginePanel } from "./Annotate";
import { MoveTree } from "./MoveTree";
import { PieceBoard, type BoardArrow } from "./PieceBoard";
import { MovesPanel, Workspace } from "./Workspace";

export function AnalysisBoard({ id, startFen, base = [], extra = [], orientation, engine = true, onClose, children }: {
  id: string; startFen: string; base?: string[]; extra?: string[][]; orientation: Side; engine?: boolean; onClose?: () => void;
  children?: ReactNode;
}) {
  const lines = useLines({ key: null, startFen, base, locked: extra });
  const drawings = useDrawings([], lines.path.join(" "));
  const [showEngine, setShowEngine] = useState(engine);
  const [engArrows, setEngArrows] = useState<BoardArrow[]>([]);
  return (
    <Workspace
      nav={{ prev: lines.prev ? () => lines.goTo(lines.prev!) : null, next: lines.next ? () => lines.goTo(lines.next!) : null }}
      board={<PieceBoard id={`an-${id}`} fen={lines.fen} orientation={orientation} askPromotion arrows={engArrows}
        lastMove={lines.path[lines.path.length - 1] ?? null} onMove={(u) => lines.goTo([...lines.path, u])}
        shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
      moves={
        <MovesPanel lines={lines} onNav={lines.goTo} allowClear={false}
          head={<span className="small muted">Analysis: drag pieces for either side</span>}>
          <MoveTree tree={lines.tree} startFen={startFen} path={lines.path} line={lines.line} onSelect={lines.goTo}
            cellClass={(_, n) => (n.locked ? "" : "var-move")} empty="Drag pieces to try a line." />
        </MovesPanel>
      }
      tools={<>
        {onClose && <button className="back-btn" onClick={onClose}>← Back to the position</button>}
        {children}
        {engine && (
          <div className="card engine-card">
            <div className="row spread">
              <strong>Engine lines</strong>
              <button className="small-btn" onClick={() => setShowEngine(!showEngine)}>{showEngine ? "Hide" : "Show"}</button>
            </div>
            {showEngine && <EnginePanel fen={lines.fen} myColor={orientation} onPlay={(u) => lines.goTo([...lines.path, ...u])} onArrows={setEngArrows} />}
          </div>
        )}
      </>}
    />
  );
}
