// A free analysis board for any position: play moves for both sides, keep every line, draw, ask the engine.
// Used after a puzzle (tactics, journal cards, theme practice) to explore other lines.
import { useState } from "react";
import type { Side } from "../api";
import { useDrawings } from "../lib/useDrawings";
import { useLines } from "../lib/useLines";
import { EnginePanel } from "./Annotate";
import { LineControls, MoveTree } from "./MoveTree";
import { PieceBoard } from "./PieceBoard";

export function AnalysisBoard({ id, startFen, base = [], extra = [], orientation, engine = true, onClose }: {
  id: string; startFen: string; base?: string[]; extra?: string[][]; orientation: Side; engine?: boolean; onClose?: () => void;
}) {
  const lines = useLines({ key: null, startFen, base, locked: extra });
  const drawings = useDrawings([], lines.path.join(" "));
  const [showEngine, setShowEngine] = useState(engine);
  return (
    <div className="analysis-board">
      <PieceBoard id={`an-${id}`} fen={lines.fen} orientation={orientation} askPromotion
        lastMove={lines.path[lines.path.length - 1] ?? null} onMove={(u) => lines.goTo([...lines.path, u])}
        shapes={drawings.shapes} onShapesChange={drawings.setShapes} />
      <div className="row spread">
        <LineControls lines={lines} onNav={lines.goTo} allowClear={false} />
        {onClose && <button className="small-btn" onClick={onClose}>Close analysis</button>}
      </div>
      <p className="small muted">Drag pieces for either side to try lines. Right-click / right-drag to draw; left-click clears.</p>
      <MoveTree tree={lines.tree} startFen={startFen} path={lines.path} line={lines.line} onSelect={lines.goTo}
        cellClass={(_, n) => (n.locked ? "" : "var-move")} empty="Drag pieces to try a line." />
      {engine && (
        <div className="card engine-card">
          <div className="row spread">
            <strong>Engine</strong>
            <button className="small-btn" onClick={() => setShowEngine(!showEngine)}>{showEngine ? "Hide" : "Show"}</button>
          </div>
          {showEngine && <EnginePanel fen={lines.fen} myColor={orientation} onPlay={(u) => lines.goTo([...lines.path, ...u])} />}
        </div>
      )}
    </div>
  );
}
