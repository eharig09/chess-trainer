// Annotated opening studies. The shelf lists the built-in studies (my repertoire) and the ones I imported from
// Lichess or PGN; a chapter opens on an analysis board with the study's comments, glyphs and arrows. My own moves
// and notes on top of a study are kept (like any analysis line), and never change the study itself.
// URL: #/openings/studies | #/openings/studies/<id>/<chapter>?path=<uci,...>
import { useEffect, useMemo, useState } from "react";
import { api, type OpeningStudy, type OpeningStudyInfo, type Side, type StudyChapter, type StudyNote } from "../../api";
import { DrawingBar, EnginePanel } from "../../components/Annotate";
import { InlineLoading, PageLoading } from "../../components/Loading";
import { MoveTree } from "../../components/MoveTree";
import { moveLabel, PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { nodeAt, plyOffset, START_FEN, type LineNode, type LineTree, type Shape } from "../../lib/lines";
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
  useEffect(() => { setStudy(null); api.study(id).then(setStudy).catch(() => setError("Couldn't load this study.")); }, [id]);
  if (error) return <p className="callout">{error} <a href="#/openings/studies">Back to the studies</a></p>;
  if (!study) return <PageLoading label="Loading the study…" board />;
  const chapter = study.chapters[ch];
  if (!chapter) return <p className="callout">No such chapter. <a href="#/openings/studies">Back to the studies</a></p>;
  return <ChapterBoard key={`${id}-${ch}`} study={study} ch={ch} chapter={chapter} startPath={startPath} />;
}

/** Every line of a study tree, main line first (so it stays the main line when the lines are merged). */
function leafPaths(t: LineTree | LineNode, at: string[] = []): string[][] {
  if (!t.children.length) return at.length ? [at] : [];
  return t.children.flatMap((c) => leafPaths(c, [...at, c.uci]));
}

const ARROW_KIND: Record<string, BoardArrow["kind"]> = { green: "good", red: "bad", blue: "info", yellow: "hover" };
const MARK_KIND: Record<string, SquareMark> = { green: "good", red: "bad", blue: "zone", yellow: "pick" };

function ChapterBoard({ study, ch, chapter, startPath }: { study: OpeningStudy; ch: number; chapter: StudyChapter; startPath: string[] }) {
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
