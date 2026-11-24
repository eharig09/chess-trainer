// Shared analysis-board widgets: drawing save bar, move comment + glyph, engine lines.
import { useEffect, useState } from "react";
import { api, type AnalysisLine } from "../api";
import { GLYPHS } from "../lib/lines";
import type { Drawings } from "../lib/useDrawings";

/** Save / discard / restore the drawings on this position. Drawings are temporary until saved. */
export function DrawingBar({ d, onSave }: { d: Drawings; onSave: (s: typeof d.shapes) => void }) {
  const hasSaved = d.saved.length > 0;
  if (!d.dirty && !hasSaved) {
    return <p className="drawing-bar muted small">Right-click a square or right-drag an arrow to draw (Shift red, Alt blue, both yellow). Left-click clears.</p>;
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

/** Engine lines for a position; clicking a move plays the line up to it on the board. */
export function EnginePanel({ fen, myColor, onPlay }: {
  fen: string; myColor: "white" | "black"; onPlay: (ucis: string[]) => void;
}) {
  const [lines, setLines] = useState<AnalysisLine[] | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    setBusy(true);
    api.analyse(fen).then((r) => alive && setLines(r.lines)).catch(() => alive && setLines([])).finally(() => alive && setBusy(false));
    return () => { alive = false; };
  }, [fen]);
  const fmt = (l: AnalysisLine) => {
    if (l.mate !== null) return `#${l.mate}`;
    const cp = (l.cp ?? 0) / 100;
    return `${cp > 0 ? "+" : ""}${cp.toFixed(1)}`;
  };
  return (
    <div className="engine-panel">
      {busy && !lines && <p className="small muted">Engine thinking…</p>}
      {lines?.map((l, i) => {
        const mine = myColor === "white" ? l.win_white : 100 - l.win_white;
        return (
          <div key={i} className="engine-line">
            <span className="eval num" title={`${Math.round(mine)}% for you`}>{fmt(l)}</span>
            <span className="pv">
              {l.pv_san.map((_, k) => (
                <button key={k} className="link pv-move" onClick={() => onPlay(l.pv.slice(0, k + 1))}>{l.labels[k]}</button>
              ))}
            </span>
          </div>
        );
      })}
      {lines && lines.length === 0 && <p className="small muted">No engine lines (game over?).</p>}
    </div>
  );
}
