import { useCallback, useEffect, useState } from "react";
import { api, type RepChapter, type RepChapterLine, type RepConflict, type RepFix, type RepMoment, type RepNote, type RepStatus, type RepUndo, type Side } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { formatLine, moveLabel } from "../../components/PieceBoard";
import { START_FEN } from "../../lib/lines";
import { shortDate } from "../../lib/format";
import { InlineLoading } from "../../components/Loading";

export const STATUS_LABEL: Record<RepStatus, string> = { new: "New", slipped: "Slipped", learning: "Learning", solid: "Solid" };
const STATUS_TITLE: Record<RepStatus, string> = {
  new: "Not drilled yet",
  slipped: "Your last drill of it had a slip",
  learning: "Drilled clean, not yet three times in a row",
  solid: "Three or more clean drills in a row",
};
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** The line's moves, numbered; the moves it shares with the line above it are muted, so what's new stands out. */
export function LineMoves({ line, full = false }: { line: RepChapterLine; full?: boolean }) {
  const sans = line.san_line.split(" ");
  const k = full ? 0 : line.shared;
  return (
    <span className="line-moves">
      {k > 0 && <span className="shared">{formatLine(sans.slice(0, k))} </span>}
      <span className="new-part">{formatLine(sans.slice(k), k + 1)}</span>
    </span>
  );
}

/** How well a chapter is known: solid, learning, slipped and new lines as one bar. */
function Mastery({ c }: { c: RepChapter }) {
  const n = c.lines.length || 1;
  const parts: RepStatus[] = ["solid", "learning", "slipped", "new"];
  return (
    <span className="rep-mastery" title={parts.filter((s) => c[s]).map((s) => `${c[s]} ${STATUS_LABEL[s].toLowerCase()}`).join(", ")}>
      {parts.map((s) => c[s] > 0 && <span key={s} className={`seg-${s}`} style={{ width: `${(100 * c[s]) / n}%` }} />)}
    </span>
  );
}

const NEW = "\u0000new";

/** Move lines to another chapter, or a new one (typed in place). */
export function ChapterPicker({ names, current, label = "Move to…", onPick }: {
  names: string[]; current?: string | null; label?: string; onPick: (name: string) => void;
}) {
  const [typing, setTyping] = useState<string | null>(null);
  if (typing !== null) {
    const save = () => { if (typing.trim()) { onPick(typing.trim()); setTyping(null); } };
    return (
      <span className="row chapter-new">
        <input autoFocus value={typing} placeholder="New chapter name" aria-label="New chapter name"
          onChange={(e) => setTyping(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") save(); if (e.key === "Escape") setTyping(null); }} />
        <button className="small-btn" disabled={!typing.trim()} onClick={save}>Save</button>
        <button className="link small" onClick={() => setTyping(null)}>Cancel</button>
      </span>
    );
  }
  return (
    <select className="chapter-pick" value="" aria-label={label}
      onChange={(e) => { const v = e.target.value; if (v === NEW) setTyping(""); else if (v) onPick(v); }}>
      <option value="">{label}</option>
      {names.filter((n) => n !== current).map((n) => <option key={n} value={n}>{n}</option>)}
      <option value={NEW}>New chapter…</option>
    </select>
  );
}

function openKey(color: Side) { return `rep-open-chapters-${color}`; }

/** What a change did, and how to take it back: an edit's undo, or a function for other changes. */
export type Done = { text: string; undo?: RepUndo; undoFn?: () => Promise<unknown> };
export const undoDone = async (d: Done) => { if (d.undoFn) await d.undoFn(); else if (d.undo) await api.repUndo(d.undo); };

/** A position where my lines play more than one move: choose one (for every move order, the engine's view beside
 *  each), or keep both on purpose. */
export function ConflictCard({ c, color, onChanged, onShow }: {
  c: RepConflict; color: Side; onChanged: (d: Done) => void; onShow?: (path: string[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  const wins = c.moves.map((m) => m.win ?? -1);
  const top = Math.max(...wins);
  const run = async (f: () => Promise<Done>) => { setBusy(true); try { onChanged(await f()); } finally { setBusy(false); } };
  const every = c.one_order ? "" : c.orders.length > 2 ? " in every order" : " in both orders";
  return (
    <div className="conflict">
      <p className="small">{c.one_order ? "Two of your moves in one position. If one is an old choice, drop it:" : "Same position, different moves:"}</p>
      <ul className="plain">
        {c.orders.map((o) => (
          <li key={o.path.join(" ")}>
            after <span className="line-moves">{formatLine(o.san.split(" "))}</span> you play{" "}
            <strong>{o.moves.map((m) => m.label).join(" or ")}</strong>{" "}
            <span className="small muted">({plural(o.moves.reduce((n, m) => n + m.lines, 0), "line")}{o.chapter ? ` · ${o.chapter}` : ""})</span>
            {onShow && <> <button className="link small" onClick={() => onShow(o.path)}>Show</button></>}
          </li>
        ))}
      </ul>
      <div className="row wrap">
        {c.moves.map((m, i) => (
          <button key={m.uci} disabled={busy} className={`small-btn${wins[i] === top && top >= 0 ? " primary" : ""}`}
            title={c.one_order ? "The other move's lines after this position are removed"
              : `The other move's lines after this position are removed; the order that played it gets ${m.label} instead`}
            onClick={() => run(async () => {
              const r = await api.repResolveConflict(color, c.epd, m.uci);
              return { text: r.text, undo: r.undo };
            })}>
            {c.one_order ? `Only ${m.label}` : `Play ${m.label}`}{every}{m.win != null ? ` · engine ${Math.round(m.win)}%` : ""}</button>
        ))}
        <button className="link small" disabled={busy} title="Both moves stay; this position isn't flagged again unless its moves change"
          onClick={() => run(async () => {
            await api.repKeepConflict(color, c.epd);
            return { text: `Kept both moves at ${c.moves.map((m) => m.label).join(" / ")} on purpose.`,
              undoFn: () => api.repKeepConflict(color, c.epd, false) };
          })}>Keep both on purpose</button>
      </div>
    </div>
  );
}

/** My lines by chapter: what each chapter covers, how well I know it, and ways in (study, drill, the board). */
export function ChapterList({ color, onStudy, onDrill, onShow, onDrillLine, onFix, onGoTo }: {
  color: Side;
  onStudy: (c: RepChapter, at?: number) => void;
  onDrill: (c: RepChapter) => void;
  onShow: (l: RepChapterLine) => void;
  onDrillLine: (l: RepChapterLine) => void;
  /** An opening mistake from my journal to fix in my lines (opens it on the board). */
  onFix: (f: RepFix) => void;
  /** Open a position on the board. */
  onGoTo: (path: string[]) => void;
}) {
  const [chapters, setChapters] = useState<RepChapter[] | null>(null);
  const [fixes, setFixes] = useState<RepFix[]>([]);
  const [open, setOpen] = useState<Set<string>>(() => new Set(JSON.parse(localStorage.getItem(openKey(color)) ?? "[]")));
  const [renaming, setRenaming] = useState<{ old: string; text: string } | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [conflicts, setConflicts] = useState<RepConflict[]>([]);
  const load = useCallback(() => {
    api.repFixes(color, true).then((r) => setFixes(r.fixes)).catch(() => setFixes([]));
    api.repConflicts(color).then((r) => setConflicts(r.conflicts)).catch(() => setConflicts([]));
    return api.repChapters(color).then((r) => setChapters(r.chapters)).catch(() => setChapters([]));
  }, [color]);
  useEffect(() => {
    setChapters(null); setDone(null); setRenaming(null);
    setOpen(new Set(JSON.parse(localStorage.getItem(openKey(color)) ?? "[]")));
    load();
  }, [color, load]);

  const toggle = (name: string) => {
    const next = new Set(open);
    if (next.has(name)) next.delete(name); else next.add(name);
    setOpen(next);
    localStorage.setItem(openKey(color), JSON.stringify([...next]));
  };
  const changed = async (text: string, undo: RepUndo) => { setDone({ text, undo }); setRenaming(null); await load(); };
  const move = async (l: RepChapterLine, name: string) => {
    const r = await api.repMoveLines([l.id], name);
    changed(`Moved ${formatLine(l.san_line.split(" "))} to "${r.chapter}".`, r.undo);
  };
  const rename = async () => {
    if (!renaming?.text.trim()) return;
    const r = await api.repRenameChapter(color, renaming.old, renaming.text);
    if (open.has(renaming.old)) { open.add(r.chapter); localStorage.setItem(openKey(color), JSON.stringify([...open])); }
    changed(`Renamed "${renaming.old}" to "${r.chapter}".`, r.undo);
  };
  const regroup = async () => {
    const r = await api.repRegroup(color);
    changed("Your lines are grouped afresh.", r.undo);
  };
  const undo = async () => {
    if (!done?.undo && !done?.undoFn) return;
    await undoDone(done);
    setDone({ text: "Undone." });
    load();
  };

  if (!chapters) return <InlineLoading label="Loading your chapters…" />;
  if (!chapters.length) return (
    <div className="card">
      <p>No {color} lines yet. Switch to <strong>Board</strong> above, play the moves you want and add each line; they're
        grouped into chapters here as you go.</p>
    </div>
  );
  const names = chapters.map((c) => c.name);
  const total = chapters.reduce((n, c) => n + c.lines.length, 0);
  const due = chapters.reduce((n, c) => n + c.due, 0);

  return (
    <div className="chapters">
      <div className="row spread chapters-intro">
        <p className="small muted">
          {plural(total, "line")} in {plural(chapters.length, "chapter")}{due ? `, ${due} due` : ""}. Study a chapter to go
          through its lines on the board, then drill it. In each line, the grey moves are the ones it shares with the line
          above; the rest is what's new.{" "}
          <span className="status-key">
            {(["solid", "learning", "slipped", "new"] as RepStatus[]).map((s) => (
              <span key={s} title={STATUS_TITLE[s]}><i className={`status-dot ${s}`} />{STATUS_LABEL[s]}</span>
            ))}
          </span>
        </p>
        <button className="link small" onClick={regroup}
          title="Group every line into chapters afresh, by the opponent's choices (chapters you renamed get automatic names again; you can undo it)">
          Regroup automatically</button>
      </div>
      {done && <p className="small good-ink">{done.text}{" "}{(done.undo || done.undoFn) && <button className="link small" onClick={undo}>Undo</button>}</p>}

      {conflicts.length > 0 && (
        <section className="card rep-conflicts">
          <h3>Same position, different moves</h3>
          <p className="small muted">Your lines play more than one move here: depending on the move order, or because an older
            choice was never taken out. Drills ask for all of them. Choose one, or keep both on purpose.</p>
          {conflicts.map((c) => <ConflictCard key={c.epd} c={c} color={color} onShow={onGoTo}
            onChanged={async (d) => { setDone(d); setRenaming(null); await load(); }} />)}
        </section>
      )}

      {fixes.length > 0 && (
        <section className="card rep-fixes">
          <h3>Opening mistakes to fix</h3>
          <p className="small muted">From your error journal: opening moves that cost you, and where each belongs in your
            lines. Fixing one puts the better move in your repertoire, due at once at the front of your drill queue.</p>
          <ul className="plain">
            {fixes.map((f) => (
              <li key={f.journal_id} className="row wrap">
                <span><strong className="bad-ink">{f.played}</strong> → <strong className="good-ink">{f.best}</strong>{" "}
                  <span className="small muted">vs {f.opponent}, {shortDate(f.date)}{f.chapter ? <> · {f.chapter}</> : null}</span></span>
                <button className="link small" onClick={() => onFix(f)}>
                  {f.kind === "drill" ? "You'd left your line: drill it" : f.kind === "replace" ? "Replace it in your lines" : "Add it to your lines"}</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {chapters.map((c) => {
        const isOpen = open.has(c.name);
        const toFix = fixes.filter((f) => f.chapter === c.name).length;
        return (
          <section key={c.name} className={`card chapter${isOpen ? " open" : ""}`}>
            <div className="chapter-head">
              <button className="chapter-toggle" aria-expanded={isOpen} onClick={() => toggle(c.name)}>
                <span className="caret" aria-hidden>▸</span>
                <span className="chapter-title">
                  <strong>{c.name}</strong>
                  <span className="small muted">
                    {c.start_san ? formatLine(c.start_san.split(" ")) : "From the start"} · {plural(c.lines.length, "line")}
                  </span>
                </span>
              </button>
              <Mastery c={c} />
              {toFix > 0 && <span className="badge bad" title="Opening mistakes from your games that belong in this chapter (listed above)">
                {toFix} to fix</span>}
              {c.due > 0 ? <span className="badge due">{c.due} due</span> : <span className="badge muted">none due</span>}
              <span className="row">
                <button className="small-btn" onClick={() => onStudy(c)}>Study</button>
                <button className="small-btn primary" onClick={() => onDrill(c)}
                  title="Play this chapter's lines from memory: due ones first, then the rest">Drill</button>
              </span>
            </div>
            {isOpen && <>
              <ol className="chapter-lines">
                {c.lines.map((l, i) => [
                  // lines come grouped by variation: its name heads each group
                  l.variation && l.variation !== c.lines[i - 1]?.variation &&
                    <li key={`v-${l.id}`} className="var-head" aria-hidden>{l.variation}</li>,
                  <li key={l.id} className="chapter-line">
                    <i className={`status-dot ${l.status}`} title={`${STATUS_LABEL[l.status]}: ${STATUS_TITLE[l.status]}`} />
                    <div className="line-body">
                      <LineMoves line={l} />
                      <div className="small muted">
                        {STATUS_LABEL[l.status]} · {l.is_due ? "due now" : `next drill ${shortDate(l.due ?? "")}`}
                        {l.keys > 0 && <> · <span className="key-move">{plural(l.keys, "key move")}</span></>}
                        {l.notes > 0 && <> · {plural(l.notes, "note")}</>}
                      </div>
                    </div>
                    <div className="line-actions">
                      <button className="link small" onClick={() => onStudy(c, i)}>Study</button>
                      <button className="link small" onClick={() => onDrillLine(l)}>Drill</button>
                      <button className="link small" onClick={() => onShow(l)} title="Open it on the board, to edit it or add notes">Board</button>
                      <ChapterPicker names={names} current={c.name} onPick={(n) => move(l, n)} />
                    </div>
                  </li>,
                ])}
              </ol>
              <div className="row chapter-foot">
                {renaming?.old === c.name ? (
                  <span className="row">
                    <input autoFocus value={renaming.text} aria-label="Chapter name" onChange={(e) => setRenaming({ old: c.name, text: e.target.value })}
                      onKeyDown={(e) => { if (e.key === "Enter") rename(); if (e.key === "Escape") setRenaming(null); }} />
                    <button className="small-btn" disabled={!renaming.text.trim()} onClick={rename}>Save</button>
                    <button className="link small" onClick={() => setRenaming(null)}>Cancel</button>
                  </span>
                ) : <button className="link small" onClick={() => setRenaming({ old: c.name, text: c.name })}>Rename chapter</button>}
              </div>
            </>}
          </section>
        );
      })}
    </div>
  );
}

/** Go through a chapter line by line on the board: each line opens where it leaves the one before it, with its
 *  key moves (green arrows, bold in the move list) and my notes along it. */
export function ChapterStudy({ color, chapter, startAt = 0, onExit, onDrill }: {
  color: Side; chapter: RepChapter; startAt?: number; onExit: () => void; onDrill: () => void;
}) {
  const [k, setK] = useState(startAt);
  const [moments, setMoments] = useState<Record<string, RepMoment[]>>({});
  const [notes, setNotes] = useState<RepNote[]>([]);
  const [fields, setFields] = useState<Record<string, string>>({});
  useEffect(() => {
    api.repMoments(color).then((r) => setMoments(r.lines)).catch(() => {});
    api.repNotes(color).then((r) => { setNotes(r.notes); setFields(r.fields); }).catch(() => {});
  }, [color]);

  const line = chapter.lines[Math.min(k, chapter.lines.length - 1)];
  const path = line.path.split(" ");
  const keys = (moments[line.path] ?? []).filter((m) => m.kind === "key");
  const keyPaths = new Set(keys.map((m) => path.slice(0, m.ply + 1).join(" ")));
  const keyBefore = (m: RepMoment) => path.slice(0, m.ply).join(" ");
  const onLine = (p: string[]) => p.length <= path.length && p.every((u, i) => path[i] === u);
  const lineNotes = notes.filter((n) => onLine(n.path ? n.path.split(" ") : []))
    .sort((a, b) => (a.path?.length ?? 0) - (b.path?.length ?? 0));
  const sans = line.san_line.split(" ");
  const last = k >= chapter.lines.length - 1;

  return (
    <AnalysisBoard key={line.id} id={`study-${line.id}`} startFen={START_FEN} base={path} orientation={color}
      startAt={line.shared} startTab="main" mainLabel="Study" onClose={onExit} closeLabel="← Back to the chapters"
      markClass={(p) => (keyPaths.has(p.join(" ")) ? "key-move" : "")}
      arrowsAt={(at) => keys.filter((m) => keyBefore(m) === at.join(" "))
        .map((m) => ({ from: m.uci.slice(0, 2), to: m.uci.slice(2, 4), kind: "good" as const }))}>
      {({ path: at, goTo }) => {
        const here = at.join(" ");
        const current = keys.find((m) => keyBefore(m) === here || path.slice(0, m.ply + 1).join(" ") === here);
        const notesHere = lineNotes.filter((n) => (n.path ?? "") === here);
        return (
          <div className="chapter-study">
            <h2 style={{ margin: 0 }}>{chapter.name}</h2>
            <p className="small muted">
              Line {k + 1} of {chapter.lines.length}{line.variation ? `: ${line.variation}` : ""} · {STATUS_LABEL[line.status]}
              {line.is_due ? ", due now" : line.due ? `, next drill ${shortDate(line.due)}` : ""}
            </p>
            <p className="study-line"><LineMoves line={line} /></p>
            <p className="small muted">{line.shared > 0
              ? `It opens where it leaves the line before (after ${moveLabel(line.shared, sans[line.shared - 1])}). `
              : ""}Step through with ← → or the move list; drag pieces to try other moves.</p>

            {current && <p className="small drill-note key"><strong>Key move: {moveLabel(current.ply + 1, current.san)}!</strong> {current.why}</p>}
            {notesHere.map((n) => <p key={n.id} className="small drill-note order"><strong>{fields[n.field] ?? n.field}:</strong> {n.text}</p>)}

            {keys.length > 0 && (
              <div className="small">
                <strong>Key moves</strong> <span className="muted">(click one to see it on the board)</span>
                <ul className="plain key-jumps">{keys.map((m) => (
                  <li key={m.ply} className={current === m ? "on" : ""}>
                    <button className="link" onClick={() => goTo(path.slice(0, m.ply))}><strong>{moveLabel(m.ply + 1, m.san)}</strong></button> {m.why}
                  </li>
                ))}</ul>
              </div>
            )}
            {lineNotes.length > 0 && (
              <div className="small">
                <strong>Your notes along this line</strong>
                <ul className="plain key-jumps">{lineNotes.map((n) => {
                  const p = n.path ? n.path.split(" ") : [];
                  return (
                    <li key={n.id}>
                      <button className="link" onClick={() => goTo(p)}>
                        <strong>{p.length ? moveLabel(p.length, sans[p.length - 1]) : "Start"}</strong></button>{" "}
                      <span className="muted">{fields[n.field] ?? n.field}:</span> {n.text}
                    </li>
                  );
                })}</ul>
              </div>
            )}

            <div className="row">
              <button disabled={k === 0} onClick={() => setK(k - 1)}>← Previous line</button>
              {!last && <button className="primary" onClick={() => setK(k + 1)}>Next line →</button>}
              <button className={last ? "primary" : ""} onClick={onDrill}>Drill this chapter</button>
            </div>

            <div className="small">
              <strong>Lines in this chapter</strong>
              <ol className="study-toc">
                {chapter.lines.map((l, i) => (
                  <li key={l.id} className={i === k ? "on" : ""}>
                    <i className={`status-dot ${l.status}`} title={STATUS_LABEL[l.status]} />
                    <button className="link" onClick={() => setK(i)}>
                      {l.variation && <span className="line-var">{l.variation}: </span>}<LineMoves line={l} />
                    </button>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        );
      }}
    </AnalysisBoard>
  );
}
