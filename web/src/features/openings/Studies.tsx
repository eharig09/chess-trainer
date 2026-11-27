// Annotated opening studies. The shelf lists the built-in studies (my repertoire) and the ones I imported from
// Lichess or PGN; a chapter opens on an analysis board with the study's comments, glyphs and arrows. My own moves
// and notes on top of a study are kept (like any analysis line), and never change the study itself.
// URL: #/openings/studies | #/openings/studies/<id>/<chapter>?path=<uci,...>
import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type OpeningStudy, type OpeningStudyInfo, type Side, type StudyChapter, type StudyNote, type StudyRepLines } from "../../api";
import { DrawingBar, EnginePanel } from "../../components/Annotate";
import { InlineLoading, PageLoading } from "../../components/Loading";
import { MoveTree } from "../../components/MoveTree";
import { moveLabel, PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { fenAt, nodeAt, plyOffset, START_FEN, type LineNode, type LineTree, type Shape } from "../../lib/lines";
import { useResultFlash } from "../../lib/feedback";
import { useDrawings } from "../../lib/useDrawings";
import { useLines } from "../../lib/useLines";

export const studyHref = (id: string, ch: number, path: string[] = []) =>
  `#/openings/studies/${encodeURIComponent(id)}/${ch}${path.length ? `?path=${path.join(",")}` : ""}`;

const SOURCE: Record<string, string> = { "built-in": "Built in", lichess: "From Lichess", pgn: "From PGN" };

// ------------------------------------------------------------------------------------------------ shelf
export function StudyShelf() {
  const [list, setList] = useState<OpeningStudyInfo[] | null>(null);
  const [error, setError] = useState(false);
  const load = () => api.studies().then(setList).catch(() => setError(true));
  useEffect(() => { load(); }, []);

  const remove = async (s: OpeningStudyInfo) => {
    if (!window.confirm(`Delete "${s.title}"? Your own moves and notes in it go too.`)) return;
    await api.studyDelete(s.id);
    load();
  };

  if (error) return <p className="callout">Couldn't load the studies. Is the API server running?</p>;
  if (!list) return <InlineLoading label="Loading studies…" />;
  return (
    <div className="study-shelf">
      <p className="muted">Annotated lines to read through on the board: the ideas behind the moves, the plans, the traps.
        Step through with ← →, try your own moves (they're kept), and ask the engine at any point.</p>
      <div className="set-grid">
        {list.map((s) => (
          <article key={s.id} className="set-card study-card">
            <span className="set-title">{s.title}</span>
            <span className="small muted">
              {SOURCE[s.source] ?? s.source}{s.color ? ` · you play ${s.color}` : ""} · {s.chapters.length} chapter{s.chapters.length === 1 ? "" : "s"}
            </span>
            {s.about && <span className="small set-about">{s.about}</span>}
            <ol className="chapter-list">
              {s.chapters.map((c, i) => <li key={i}><a href={studyHref(s.id, i)}>{c}</a></li>)}
            </ol>
            {s.source !== "built-in" && (
              <div className="row spread">
                {s.url ? <a className="small" href={s.url} target="_blank" rel="noreferrer">On Lichess ↗</a> : <span />}
                <button className="link small" onClick={() => remove(s)}>Delete</button>
              </div>
            )}
          </article>
        ))}
      </div>
      <ImportBox onDone={load} />
    </div>
  );
}

function ImportBox({ onDone }: { onDone: () => void }) {
  const [url, setUrl] = useState("");
  const [pgn, setPgn] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const go = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.studyImport(url.trim() ? { url: url.trim() } : { pgn });
      setMsg({ ok: true, text: `Imported "${r.title}" (${r.chapters} chapter${r.chapters === 1 ? "" : "s"}).` });
      setUrl(""); setPgn("");
      onDone();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Import failed." });
    } finally { setBusy(false); }
  };
  return (
    <section className="card import-box">
      <h2>Import a study</h2>
      <p className="small muted">Paste a Lichess study link (the whole study, or one chapter), or the PGN of any annotated game or
        study. Comments, variations, !/? marks and arrows come along.</p>
      <div className="row">
        <input type="url" placeholder="https://lichess.org/study/…" value={url} onChange={(e) => setUrl(e.target.value)}
          aria-label="Lichess study link" />
        <button className="primary" onClick={go} disabled={busy || (!url.trim() && !pgn.trim())}>{busy ? "Importing…" : "Import"}</button>
      </div>
      <details>
        <summary className="small">…or paste PGN</summary>
        <textarea rows={6} value={pgn} onChange={(e) => setPgn(e.target.value)} placeholder="[Event &quot;…&quot;] 1. e4 c6 { … }"
          aria-label="PGN to import" />
      </details>
      {msg && <p className={`small ${msg.ok ? "good-ink" : "bad-ink"}`} role="status">{msg.text}</p>}
    </section>
  );
}

// ------------------------------------------------------------------------------------------------ viewer
export function StudyViewer({ id, ch, startPath }: { id: string; ch: number; startPath: string[] }) {
  const [study, setStudy] = useState<OpeningStudy | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quiz, setQuiz] = useState(false);
  useEffect(() => { setStudy(null); api.study(id).then(setStudy).catch(() => setError("Couldn't load this study.")); }, [id]);
  useEffect(() => { setQuiz(false); }, [id, ch]);
  if (error) return <p className="callout">{error} <a href="#/openings/studies">Back to the studies</a></p>;
  if (!study) return <PageLoading label="Loading the study…" board />;
  const chapter = study.chapters[ch];
  if (!chapter) return <p className="callout">No such chapter. <a href="#/openings/studies">Back to the studies</a></p>;
  return quiz ? <StudyQuiz key={`q-${id}-${ch}`} study={study} ch={ch} chapter={chapter} onExit={() => setQuiz(false)} />
    : <ChapterBoard key={`${id}-${ch}`} study={study} ch={ch} chapter={chapter} startPath={startPath} onQuiz={() => setQuiz(true)} />;
}

/** Every line of a study tree, main line first (so it stays the main line when the lines are merged). */
function leafPaths(t: LineTree | LineNode, at: string[] = []): string[][] {
  if (!t.children.length) return at.length ? [at] : [];
  return t.children.flatMap((c) => leafPaths(c, [...at, c.uci]));
}

const ARROW_KIND: Record<string, BoardArrow["kind"]> = { green: "good", red: "bad", blue: "info", yellow: "hover" };
const MARK_KIND: Record<string, SquareMark> = { green: "good", red: "bad", blue: "zone", yellow: "pick" };

function ChapterBoard({ study, ch, chapter, startPath, onQuiz }: {
  study: OpeningStudy; ch: number; chapter: StudyChapter; startPath: string[]; onQuiz: () => void;
}) {
  const locked = useMemo(() => leafPaths(chapter.tree), [chapter]);
  const lines = useLines({ key: `study-${study.id}-${ch}`, startFen: chapter.start_fen, locked });
  useEffect(() => { if (startPath.length) lines.goTo(startPath); }, [lines.loaded]); // eslint-disable-line react-hooks/exhaustive-deps
  const key = lines.path.join(" ");
  const drawings = useDrawings(lines.savedShapes, key);
  const [engArrows, setEngArrows] = useState<BoardArrow[]>([]);
  const [tab, setTab] = useState("notes");

  const here = lines.path.length ? (nodeAt(chapter.tree, lines.path) as LineNode | null) : null;
  const inStudy = lines.path.length === 0 || here !== null;
  const studyShapes: Shape[] = chapter.tree.shapes?.[key] ?? [];
  const arrows: BoardArrow[] = engArrows.some((a) => a.kind === "hover") ? engArrows
    : studyShapes.filter((s) => s.to).map((s) => ({ from: s.from, to: s.to!, kind: ARROW_KIND[s.color] ?? "good" }));
  const marks = Object.fromEntries(studyShapes.filter((s) => !s.to).map((s) => [s.from, MARK_KIND[s.color] ?? "good"]));
  const orientation: Side = chapter.color ?? "white";
  const standard = chapter.start_fen.split(" ")[0] === START_FEN.split(" ")[0];
  const studyNode = (p: string[]) => (p.length ? (nodeAt(chapter.tree, p) as LineNode | null) : null);
  const next = (inStudy ? (here ?? chapter.tree).children : []);
  const atEnd = inStudy && next.length === 0 && lines.path.length > 0;
  const ply = plyOffset(chapter.start_fen) + lines.path.length;

  return (
    <div className="study-view">
      <div className="row spread study-crumbs">
        <a href="#/openings/studies" className="small">← Studies</a>
        <span className="small muted">{study.title} · chapter {ch + 1} of {study.chapters.length}</span>
      </div>
      <div className="row wrap study-actions">
        {locked.length > 0 && <button className="primary" onClick={onQuiz}>Quiz me on this chapter</button>}
        <RepControl study={study} ch={ch} />
      </div>
      <Workspace
        nav={{ prev: lines.prev ? () => lines.goTo(lines.prev!) : null, next: lines.next ? () => lines.goTo(lines.next!) : null }}
        board={<PieceBoard id="study" fen={lines.fen} orientation={orientation} arrows={arrows} marks={marks} onMove={(u) => lines.goTo([...lines.path, u])}
          shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
        under={<DrawingBar d={drawings} onSave={lines.saveShapes} />}
        moves={
          <MovesPanel lines={lines} onNav={lines.goTo} allowClear={false}
            head={
              <select className="chapter-pick" value={ch} aria-label="Chapter"
                onChange={(e) => (window.location.hash = studyHref(study.id, Number(e.target.value)))}>
                {study.chapters.map((c, i) => <option key={i} value={i}>{i + 1}. {c.title}</option>)}
              </select>
            }>
            <MoveTree tree={lines.tree} startFen={chapter.start_fen} path={lines.path} line={lines.line} marked={lines.marked}
              onSelect={lines.goTo}
              commentFor={(p, n) => studyNode(p)?.comment ?? n.comment}
              decorate={(p, n) => { const g = studyNode(p)?.glyph; return g && !n.glyph ? <span className={`mt-glyph g${g.length}`}>{g}</span> : null; }}
              cellClass={(p) => (studyNode(p) ? "" : "mt-own")} />
          </MovesPanel>
        }
        tab={tab} onTab={setTab}
        tools={[
          { key: "notes", label: "Study notes", content: (
            <div className="pad study-notes">
              {lines.path.length === 0 ? (
                <>
                  <h3>{chapter.title}</h3>
                  {chapter.intro ? <p className="study-comment">{chapter.intro}</p> : <p className="muted small">No introduction.</p>}
                </>
              ) : inStudy ? (
                <>
                  <h3>{moveLabel(ply, here!.san)}{here!.glyph && <span className="mt-glyph"> {here!.glyph}</span>}</h3>
                  {here!.comment ? <p className="study-comment">{here!.comment}</p> : <p className="muted small">No comment on this move.</p>}
                </>
              ) : (
                <p className="callout small">You've left the study: these are your own moves (kept with this chapter).
                  <button className="link" onClick={() => {
                    let p = lines.path; while (p.length && !nodeAt(chapter.tree, p)) p = p.slice(0, -1); lines.goTo(p);
                  }}>Back to the study</button></p>
              )}
              {next.length > 0 && (
                <div className="row study-next">
                  <span className="small muted">{next.length > 1 ? "The study goes on with" : "Next"}:</span>
                  {next.map((c, i) => (
                    <button key={c.uci} className={`small-btn${i === 0 ? " primary" : ""}`} onClick={() => lines.goTo([...lines.path, c.uci])}>
                      {moveLabel(ply + 1, c.san)}{i === 0 && next.length > 1 ? " (main)" : ""}
                    </button>
                  ))}
                </div>
              )}
              {atEnd && (
                <div className="row study-next">
                  <span className="small muted">End of this line.</span>
                  {ch + 1 < study.chapters.length && <a className="button small-btn primary" href={studyHref(study.id, ch + 1)}>
                    Next chapter: {study.chapters[ch + 1].title} →</a>}
                </div>
              )}
              {standard && lines.path.length > 0 && (
                <p className="small"><a href={`#/openings/explorer?color=${orientation}&path=${lines.path.join(",")}`}>
                  See this position in the explorer</a> (your games, club players' results, your repertoire)</p>
              )}
            </div>
          ) },
          { key: "engine", label: "Engine lines", content: (
            <div className="pad">
              <EnginePanel fen={lines.fen} myColor={orientation} onPlay={(ucis) => lines.goTo([...lines.path, ...ucis])} onArrows={setEngArrows} />
              <p className="small muted">Click a move to play the line up to there: it's added as your own line, next to the study.</p>
            </div>
          ) },
        ]}
      />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ into my repertoire
/** Add the chapter's (or the whole study's) lines to my repertoire, or show that they're there. */
function RepControl({ study, ch }: { study: OpeningStudy; ch: number }) {
  const [chLines, setChLines] = useState<StudyRepLines | null>(null);
  const [all, setAll] = useState<StudyRepLines | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => {
    api.studyRepertoire(study.id, ch).then(setChLines).catch(() => setChLines(null));
    api.studyRepertoire(study.id).then(setAll).catch(() => setAll(null));
  }, [study.id, ch]);
  useEffect(() => { setMsg(null); load(); }, [load]);
  if (!chLines?.lines.length) return null;
  const color = chLines.lines[0].color;
  const add = async (whole: boolean) => {
    setBusy(true);
    try {
      const r = await api.studyToRepertoire(study.id, whole ? undefined : ch);
      setMsg(`Added ${r.added} line${r.added === 1 ? "" : "s"} to your ${color} repertoire. Drill them under Repertoire.`);
      load();
    } finally { setBusy(false); }
  };
  return (
    <span className="row wrap rep-control">
      {chLines.missing === 0
        ? <span className="badge good" title="Every line of this chapter is in your repertoire">✓ In your {color} repertoire</span>
        : <button disabled={busy} onClick={() => add(false)}
            title="Your moves in each line of this chapter, up to its end (moves the study marks as mistakes are left out)">
            Add to my {color} repertoire ({chLines.missing} line{chLines.missing === 1 ? "" : "s"})</button>}
      {study.chapters.length > 1 && all && all.missing > chLines.missing && (
        <button className="link small" disabled={busy} onClick={() => add(true)}>add all chapters ({all.missing})</button>
      )}
      {msg && <span className="small good-ink" role="status">{msg}</span>}
    </span>
  );
}

// ------------------------------------------------------------------------------------------------ quiz
const BAD = new Set(["?", "??", "?!"]);

/** The chapter's lines to play from memory: every line, cut before a move of mine the study marks as a mistake
 *  (traps are shown as warnings, not played), ending on my own move; main line first. */
export function quizLines(chapter: StudyChapter, color: Side): string[][] {
  const myFirst = (chapter.start_fen.split(" ")[1] === "w") === (color === "white");
  const isMine = (i: number) => (i % 2 === 0) === myFirst;
  const out: string[][] = [];
  const walk = (node: LineTree | LineNode, at: string[]) => {
    if (!node.children.length) out.push(at);
    for (const k of node.children) {
      if (isMine(at.length) && k.glyph && BAD.has(k.glyph)) { out.push(at); continue; }
      walk(k, [...at, k.uci]);
    }
  };
  walk(chapter.tree, []);
  const trimmed = out.map((p) => { let q = p; while (q.length && !isMine(q.length - 1)) q = q.slice(0, -1); return q; })
    .filter((p) => p.length);
  const keys = [...new Set(trimmed.map((p) => p.join(" ")))];
  return keys.filter((k) => !keys.some((o) => o !== k && o.startsWith(k + " "))).map((k) => k.split(" "));
}

/** Lines in a random order, so the quiz tests the moves rather than the chapter's order. */
function shuffled(xs: number[]): number[] {
  const a = [...xs];
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

function StudyQuiz({ study, ch, chapter, onExit }: { study: OpeningStudy; ch: number; chapter: StudyChapter; onExit: () => void }) {
  const color: Side = chapter.color ?? "white";
  const all = useMemo(() => quizLines(chapter, color), [chapter, color]);
  const [queue, setQueue] = useState<number[]>(() => shuffled(all.map((_, i) => i)));
  const [at, setAt] = useState(0);                       // position in the queue
  const [path, setPath] = useState<string[]>([]);
  const [slips, setSlips] = useState(0);
  const [missed, setMissed] = useState<number[]>([]);   // lines with a slip, this round
  const [wrong, setWrong] = useState<{ uci: string; alt: boolean } | null>(null);
  const [logged, setLogged] = useState(false);
  const timer = useRef<number | null>(null);

  const lineNo = queue[at];
  const target = lineNo === undefined ? [] : all[lineNo];
  const finished = at >= queue.length;
  const lineDone = !finished && path.length >= target.length;
  const myFirst = (chapter.start_fen.split(" ")[1] === "w") === (color === "white");
  const myTurn = (path.length % 2 === 0) === myFirst;
  const flashCls = useResultFlash(lineDone ? slips === 0 : wrong && !wrong.alt ? false : null, lineDone ? `${at}-done` : wrong);

  // the opponent's moves come from the line
  useEffect(() => {
    if (finished || lineDone || myTurn || wrong) return;
    timer.current = window.setTimeout(() => setPath((p) => [...p, target[p.length]]), 500);
    return () => { if (timer.current) window.clearTimeout(timer.current); };
  }, [finished, lineDone, myTurn, wrong, path, target]);

  // a finished line with a slip goes on the list to repeat
  useEffect(() => {
    if (lineDone && slips > 0 && !missed.includes(lineNo)) setMissed((m) => [...m, lineNo]);
  }, [lineDone]); // eslint-disable-line react-hooks/exhaustive-deps

  // the whole chapter played once: log it (the plan's repertoire review counts it)
  useEffect(() => {
    if (!finished || logged || queue.length !== all.length) return;
    setLogged(true);
    api.studyQuizDone(study.id, ch, all.length, all.length - missed.length).catch(() => {});
  }, [finished]); // eslint-disable-line react-hooks/exhaustive-deps

  const fen = fenAt(chapter.start_fen, path) ?? chapter.start_fen;
  const node = path.length ? (nodeAt(chapter.tree, path) as LineNode | null) : null;
  const choices = ((path.length ? node : chapter.tree)?.children ?? []).filter((k) => !(k.glyph && BAD.has(k.glyph)));
  const sanOf = (u: string) => {
    try { return new Chess(fen).move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] }).san; } catch { return u; }
  };
  const play = (uci: string) => {
    if (!myTurn || lineDone || finished || wrong) return;
    if (uci === target[path.length]) { setPath([...path, uci]); return; }
    const alt = choices.some((k) => k.uci === uci);
    if (!alt) setSlips((n) => n + 1);
    setWrong({ uci, alt });
  };
  const nextLine = () => { setAt(at + 1); setPath([]); setSlips(0); setWrong(null); };
  const again = (lines: number[]) => { setQueue(shuffled(lines)); setAt(0); setPath([]); setSlips(0); setWrong(null); setMissed([]); };

  const expected = target[path.length];
  const arrows: BoardArrow[] = wrong && expected ? [
    { from: wrong.uci.slice(0, 2), to: wrong.uci.slice(2, 4), kind: wrong.alt ? "info" : "bad" },
    { from: expected.slice(0, 2), to: expected.slice(2, 4), kind: "good" },
  ] : [];
  const ply = plyOffset(chapter.start_fen) + path.length;
  // the comments on the last two moves: my move's comment stays readable after the opponent's quick reply
  const recent = [path.length - 1, path.length].filter((n) => n >= 1)
    .map((n) => ({ n, node: nodeAt(chapter.tree, path.slice(0, n)) as LineNode | null }))
    .filter((x): x is { n: number; node: LineNode } => !!x.node && (!!x.node.comment || x.n === path.length));

  if (!all.length) return <p className="callout">This chapter has no moves to quiz. <button className="link" onClick={onExit}>Back</button></p>;
  return (
    <div className="study-view">
      <div className="row spread study-crumbs">
        <a href="#/openings/studies" className="small">← Studies</a>
        <span className="small muted">{study.title} · chapter {ch + 1} of {study.chapters.length}</span>
      </div>
      <div className="study">
        <div className={`study-board ${flashCls}`}>
          <PieceBoard id="study-quiz" fen={fen} orientation={color} movableColor={color} lastMove={path[path.length - 1] ?? null}
            arrows={arrows} onMove={myTurn && !lineDone && !finished && !wrong ? play : undefined} />
        </div>
        <aside className="study-side">
          <div className="row spread">
            <h2 style={{ margin: 0 }}>{chapter.title}</h2>
            <button onClick={onExit}>Back to reading</button>
          </div>
          {finished ? (
            <div className={`banner ${missed.length ? "" : "good"}`}>
              <strong>{missed.length ? `${queue.length - missed.length} of ${queue.length} lines played cleanly`
                : `✓ All ${queue.length} line${queue.length === 1 ? "" : "s"} played from memory`}</strong>
              {queue.length === all.length && <span className="small">Counted as repertoire work for this week's plan.</span>}
              <div className="row wrap">
                {missed.length > 0 && <button className="primary" autoFocus onClick={() => again(missed)}>Repeat the {missed.length} with slips</button>}
                <button onClick={() => again(all.map((_, i) => i))}>Whole chapter again</button>
                {ch + 1 < study.chapters.length && <a className="button" href={studyHref(study.id, ch + 1)}>Next chapter →</a>}
              </div>
            </div>
          ) : (
            <>
              <p className="small muted">Line {at + 1} of {queue.length}{queue.length < all.length ? " (repeating the ones with slips)" : ""}.
                Play {color}'s moves from memory; the other side follows the study. The study's comment on each move shows as you go.</p>
              {recent.map(({ n, node: k }) => (
                <div key={n} className="quiz-comment">
                  <strong>{moveLabel(ply - path.length + n, k.san)}{k.glyph ? ` ${k.glyph}` : ""}</strong>
                  {k.comment ? <p className="study-comment">{k.comment}</p> : null}
                </div>
              ))}
              {!path.length && chapter.intro && <p className="study-comment small">{chapter.intro}</p>}
              {!lineDone && !wrong && <p className="prompt">{myTurn ? "Your move." : "Opponent is moving…"}</p>}
              {wrong && expected && (
                <div className={`banner ${wrong.alt ? "" : "bad"}`}>
                  <strong>{wrong.alt ? `${sanOf(wrong.uci)} is in the study too` : `✗ ${sanOf(wrong.uci)} isn't the study's move`}</strong>
                  <span>{wrong.alt ? "but this line goes " : "The study plays "}<strong>{sanOf(expected)}</strong> (green).</span>
                  <button className="primary" autoFocus onClick={() => { setPath([...path, expected]); setWrong(null); }}>Continue</button>
                </div>
              )}
              {lineDone && (
                <div className={`banner ${slips ? "bad" : "good"}`}>
                  <strong>{slips ? `End of the line, with ${slips} slip${slips === 1 ? "" : "s"}` : "✓ Line played from memory"}</strong>
                  <button className="primary" autoFocus onClick={nextLine}>{at + 1 < queue.length ? "Next line" : "Finish"}</button>
                </div>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ in the explorer
/** Study comments for the explorer's position (transpositions count). */
export function StudyNotesHere({ fen }: { fen: string }) {
  const [notes, setNotes] = useState<StudyNote[] | null>(null);
  useEffect(() => {
    let alive = true;
    setNotes(null);
    api.studyNotesAt(fen).then((n) => alive && setNotes(n)).catch(() => alive && setNotes([]));
    return () => { alive = false; };
  }, [fen]);
  if (!notes?.length) return null;
  return (
    <div className="study-here">
      {notes.slice(0, 3).map((n) => (
        <div key={`${n.study_id}-${n.ch}`} className="study-here-item">
          <span className="small muted">📖 {n.study} · {n.chapter}</span>
          {n.comment ? <p className="small">{n.glyph ? <strong>{n.glyph} </strong> : null}{n.comment}</p>
            : <p className="small">The study continues {n.next.slice(0, 3).join(", ")}.</p>}
          <a className="small" href={studyHref(n.study_id, n.ch, n.path)}>Open in the study →</a>
        </div>
      ))}
    </div>
  );
}
