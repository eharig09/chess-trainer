// Shared analysis-board widgets: drawing save bar, move comment + glyph, engine lines.
import { useEffect, useState } from "react";
import { api, type AnalysisLine } from "../api";
import type { BoardArrow } from "./PieceBoard";
import { GLYPHS } from "../lib/lines";
import type { Drawings } from "../lib/useDrawings";

/** Save / discard / restore the drawings on this position. Drawings are temporary until saved. */
export function DrawingBar({ d, onSave }: { d: Drawings; onSave: (s: typeof d.shapes) => void }) {
  const hasSaved = d.saved.length > 0;
  if (!d.dirty && !hasSaved) {
    return null;   // how to draw is explained in the move list's ? help
  }
  return (
    <div className="drawing-bar row wrap">
      {d.dirty && d.shapes.length > 0 && (
        <>
          <button className="small-btn primary" onClick={() => onSave(d.shapes)}>Save drawings</button>
          {hasSaved ? <button className="small-btn" onClick={() => d.setShapes(d.saved)}>Undo changes</button> : null}
        </>
      )}
      {d.dirty && d.shapes.length === 0 && hasSaved && (
        <button className="small-btn" onClick={() => d.setShapes(d.saved)}>Show saved drawings</button>
      )}
      {!d.dirty && hasSaved && <span className="small good-ink">Saved drawings shown</span>}
      {hasSaved && (
        <button className="small-btn" onClick={() => { onSave([]); d.setShapes([]); }}>Delete saved drawings</button>
      )}
    </div>
  );
}

/** Glyph buttons and a comment for the current move (saved when the box loses focus). */
export function MoveAnnotation({ label, glyph, comment, onGlyph, onComment, placeholder, children }: {
  label: string; glyph?: string; comment?: string; onGlyph?: (g: string) => void; onComment: (c: string) => void;
  placeholder?: string; children?: React.ReactNode;
}) {
  const [text, setText] = useState(comment ?? "");
  const [savedTick, setSavedTick] = useState(false);
  useEffect(() => { setText(comment ?? ""); setSavedTick(false); }, [label, comment]);
  const commit = () => {
    if ((comment ?? "") === text.trim()) return;
    onComment(text.trim());
    setSavedTick(true);
  };
  return (
    <div className="annotate">
      <div className="row wrap annotate-head">
        <strong>{label}</strong>
        {onGlyph && (
          <span className="glyphs" role="group" aria-label="Move assessment">
            {GLYPHS.map((g) => (
              <button key={g} className="glyph" aria-pressed={glyph === g} onClick={() => onGlyph(glyph === g ? "" : g)}>{g}</button>
            ))}
          </span>
        )}
      </div>
      {children}
      <textarea rows={2} value={text} onChange={(e) => { setText(e.target.value); setSavedTick(false); }} onBlur={commit}
        placeholder={placeholder ?? "Comment on this move"} aria-label={`Comment on ${label}`} />
      {savedTick && <span className="small good-ink">Saved</span>}
    </div>
  );
}

const arrowOf = (uci: string, kind: BoardArrow["kind"]): BoardArrow => ({ from: uci.slice(0, 2), to: uci.slice(2, 4), kind });

/** Arrows for the engine lines: the best move in blue, the other candidates faint; while a move in a line is
 *  hovered, that move in amber with the moves leading up to it faint. */
export function engineArrows(lines: AnalysisLine[] | null, hover: { line: number; k: number } | null): BoardArrow[] {
  if (!lines?.length) return [];
  if (hover && lines[hover.line]) {
    const pv = lines[hover.line].pv.slice(0, hover.k + 1);
    return pv.map((u, i) => arrowOf(u, i === pv.length - 1 ? "hover" : "faint"));
  }
  const firsts = lines.map((l) => l.pv[0]).filter(Boolean);
  return [...firsts.slice(1).filter((u) => u !== firsts[0]).map((u) => arrowOf(u, "faint")), arrowOf(firsts[0], "info")];
}

/** Engine lines for a position; clicking a move plays the line up to it on the board. With `onArrows`, the board
 *  shows the suggested moves and whatever move is hovered. */
export function EnginePanel({ fen, myColor, onPlay, onArrows }: {
  fen: string; myColor: "white" | "black"; onPlay: (ucis: string[]) => void; onArrows?: (a: BoardArrow[]) => void;
}) {
  const [lines, setLines] = useState<AnalysisLine[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [hover, setHover] = useState<{ line: number; k: number } | null>(null);
  const [show, setShow] = useState(true);
  useEffect(() => { setHover(null); }, [fen]);
  useEffect(() => { onArrows?.(show && lines ? engineArrows(lines, hover) : []); }, [lines, hover, show]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onArrows?.([]), []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let alive = true;
    setBusy(true);
    setLines(null);       // no stale arrows from the previous position
    api.analyse(fen).then((r) => alive && setLines(r.lines)).catch(() => alive && setLines([])).finally(() => alive && setBusy(false));
    return () => { alive = false; };
  }, [fen]);
  const fmt = (l: AnalysisLine) => {
    if (l.mate !== null) return `#${l.mate}`;
    const cp = (l.cp ?? 0) / 100;
    return `${cp > 0 ? "+" : ""}${cp.toFixed(1)}`;
  };
  return (
    <div className="engine-panel" onMouseLeave={() => setHover(null)}>
      {onArrows && (
        <label className="check small engine-arrows-toggle">
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Arrows on the board
          <span className="muted"> · blue: engine's move, amber: the move under your mouse</span>
        </label>
      )}
      {busy && !lines && <p className="small muted">Engine thinking…</p>}
      {lines?.map((l, i) => {
        const mine = myColor === "white" ? l.win_white : 100 - l.win_white;
        return (
          <div key={i} className="engine-line">
            <span className="eval num" title={`${Math.round(mine)}% for you`}>{fmt(l)}</span>
            <span className="pv">
              {l.pv_san.map((_, k) => (
                <button key={k} className={`link pv-move${hover && hover.line === i && hover.k === k ? " hovered" : ""}`}
                  onClick={() => onPlay(l.pv.slice(0, k + 1))}
                  onMouseEnter={() => setHover({ line: i, k })} onFocus={() => setHover({ line: i, k })}
                  title={k ? "Shows the line up to this move; click to play it" : "Click to play"}>{l.labels[k]}</button>
              ))}
            </span>
          </div>
        );
      })}
      {lines && lines.length === 0 && <p className="small muted">No engine lines (game over?).</p>}
    </div>
  );
}
