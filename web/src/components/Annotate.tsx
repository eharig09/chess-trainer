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

const SHOWN = 6;   // moves of each line shown before "+N more"

/** "+0.8", "−1.2", "#3", from White's side (the usual convention). */
function evalText(l: AnalysisLine): string {
  if (l.mate !== null) return `${l.mate > 0 ? "" : "−"}#${Math.abs(l.mate)}`;
  const cp = (l.cp ?? 0) / 100;
  return `${cp > 0 ? "+" : cp < 0 ? "−" : ""}${Math.abs(cp).toFixed(1)}`;
}
/** "12." / "12..." and the move, so move numbers can be quieter than the moves. */
function splitLabel(label: string): [string, string] {
  const m = label.match(/^(\d+\.(?:\.\.)?)(.*)$/);
  return m ? [m[1], m[2]] : ["", label];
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
  const [open, setOpen] = useState<Set<number>>(new Set());
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => { setHover(null); setOpen(new Set()); }, [fen]);
  useEffect(() => { onArrows?.(show && lines ? engineArrows(lines, hover) : []); }, [lines, hover, show]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onArrows?.([]), []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    let alive = true;
    setBusy(true);
    setFailed(false);
    setLines(null);       // no stale arrows from the previous position
    api.analyse(fen).then((r) => alive && setLines(r.lines)).catch(() => alive && setFailed(true)).finally(() => alive && setBusy(false));
    return () => { alive = false; };
  }, [fen, attempt]);

  const best = lines?.[0];
  const forMe = (l: AnalysisLine) => (myColor === "white" ? l.win_white : 100 - l.win_white);

  return (
    <div className="engine-panel" onMouseLeave={() => setHover(null)}>
      <div className="ep-head">
        <span className="small muted">{busy && !lines ? "Engine thinking…" : lines?.length ? `${lines.length} best line${lines.length === 1 ? "" : "s"} · score from White's side` : ""}</span>
        {onArrows && (
          <label className="switch small" title="Blue: the engine's move. Faint: the other candidates. Amber: the move under your mouse.">
            <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} />
            <span className="switch-track" aria-hidden /> Arrows
          </label>
        )}
      </div>

      {busy && !lines && [0, 1, 2].map((i) => (
        <div key={i} className="eline eline-skel"><span className="sk eval-pill" /><span className="sk sk-line" /></div>
      ))}

      {lines?.map((l, i) => {
        const white = l.mate !== null ? l.mate > 0 : (l.cp ?? 0) > 0;
        const even = l.mate === null && Math.abs(l.cp ?? 0) < 25;
        const drop = best && i > 0 ? forMe(best) - forMe(l) : 0;
        const expanded = open.has(i);
        const shown = expanded ? l.labels : l.labels.slice(0, SHOWN);
        const [num0, san0] = splitLabel(l.labels[0] ?? "");
        return (
          <div key={i} className={`eline${i === 0 ? " best" : ""}`}>
            <span className={`eval-pill ${even ? "even" : white ? "white" : "black"}`} title={`${Math.round(forMe(l))}% win chance for you`}>
              {evalText(l)}
            </span>
            <div className="eline-body">
              <div className="eline-top">
                <button className={`pv-first${hover && hover.line === i && hover.k === 0 ? " hovered" : ""}`}
                  onClick={() => onPlay(l.pv.slice(0, 1))} onMouseEnter={() => setHover({ line: i, k: 0 })} onFocus={() => setHover({ line: i, k: 0 })}
                  title="Click to play this move">
                  <span className="mv-num">{num0}</span>{san0}
                </button>
                <span className="eline-win small">{Math.round(forMe(l))}% for you{drop >= 1 ? <span className="muted"> · −{Math.round(drop)}</span> : null}</span>
              </div>
              {l.labels.length > 1 && (
                <div className="eline-pv">
                  {shown.slice(1).map((lab, j) => {
                    const k = j + 1;
                    const [num, san] = splitLabel(lab);
                    return (
                      <button key={k} className={`pv-move${hover && hover.line === i && hover.k === k ? " hovered" : ""}`}
                        onClick={() => onPlay(l.pv.slice(0, k + 1))}
                        onMouseEnter={() => setHover({ line: i, k })} onFocus={() => setHover({ line: i, k })}
                        title="Shows the line up to this move; click to play it">
                        {num && <span className="mv-num">{num}</span>}{san}
                      </button>
                    );
                  })}
                  {l.labels.length > SHOWN && (
                    <button className="pv-more" onClick={() => setOpen((o) => { const n = new Set(o); if (n.has(i)) n.delete(i); else n.add(i); return n; })}>
                      {expanded ? "less" : `+${l.labels.length - SHOWN} more`}
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>
        );
      })}
      {lines && lines.length === 0 && <p className="small muted">No engine lines: the game is over in this position.</p>}
      {failed && (
        <p className="small muted">
          The engine couldn't analyse this position.{" "}
          <button className="link" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
        </p>
      )}
    </div>
  );
}
