import { Cpu, NotebookPen, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Glyph, type Mistake, type MoveMark, type ReviewPayload, type ReviewRecord } from "../../api";
import { MaterialBar } from "../../components/MaterialBar";
import { EvalGraph, type GraphMark } from "../../components/EvalGraph";
import { DrawingBar, EnginePanel, MoveAnnotation } from "../../components/Annotate";
import { BookPanel } from "../../components/BookPanel";
import { MoveTree } from "../../components/MoveTree";
import { MovesPanel, Workspace } from "../../components/Workspace";
import { shortDate } from "../../lib/format";
import { moveLabel, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { nodeAt, START_FEN, type LineNode } from "../../lib/lines";
import { useDrawings } from "../../lib/useDrawings";
import { useLines } from "../../lib/useLines";
import { RepertoireCard } from "./RepertoireCard";
import { FollowUpsCard } from "./FollowUps";
import { formatTc } from "../../filters";
import { PageLoading } from "../../components/Loading";

const KINDS = [
  { id: "tactical", label: "Tactical" },
  { id: "strategic", label: "Strategic" },
  { id: "opening", label: "Opening-related" },
  { id: "time", label: "Time-related" },
];

const fmtClock = (s: number | null) =>
  s === null ? "" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function GameReview({ gameId, initialPly = null }: { gameId: string; initialPly?: number | null }) {
  const [data, setData] = useState<ReviewPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Partial<ReviewRecord>>({});
  const [toolTab, setToolTab] = useState<string | null>(null);
  const [engArrows, setEngArrows] = useState<BoardArrow[]>([]);
  const [bookArrows, setBookArrows] = useState<BoardArrow[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [lesson, setLesson] = useState("");
  const [engineOn, setEngineOn] = useState(true);   // after the engine is in: hide it for a moment to think

  const load = useCallback(() => {
    api.review(gameId).then((d) => {
      setData(d);
      setDraft(d.review);
      setLesson(d.review.lesson ?? "");
    }).catch(() => setError("Game not found."));
  }, [gameId]);
  useEffect(load, [load]);

  const moves = data?.moves ?? [];
  // analysis board: the game is the locked main line; every line I try from it is kept with this review
  const gameUcis = moves.map((m) => m.uci);
  const startFen = moves[0]?.fen_before ?? START_FEN;
  const lines = useLines({ key: data ? `review-${gameId}` : null, startFen, base: gameUcis });
  let gamePly = 0;                                     // how far along the game the board is (branch point if in a line)
  while (gamePly < lines.path.length && lines.path[gamePly] === gameUcis[gamePly]) gamePly++;
  const onGame = gamePly === lines.path.length;
  const cursor = gamePly;
  const setCursor = (n: number) => lines.goTo(gameUcis.slice(0, n));
  const drawings = useDrawings(lines.savedShapes, lines.path.join(" "));
  const jumped = useRef(false);
  useEffect(() => {
    if (data && lines.loaded && initialPly !== null && !jumped.current) { jumped.current = true; setCursor(initialPly); }
  }); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <section className="page"><p className="callout">{error}</p></section>;
  if (!data) return <PageLoading label="Loading game…" board />;

  const g = data.game;
  const r = data.review;
  const revealed = r.status !== "notes";
  const done = r.status === "done";
  const mode = r.mode ?? "full";
  const quick = mode === "quick";
  const showEngine = revealed && engineOn;
  const fen = lines.fen;
  const label = (ply: number) => (ply >= 1 && ply <= moves.length ? moveLabel(ply, moves[ply - 1].san) : "start");
  const mistakeAt = new Map((data.engine?.mistakes ?? []).map((m) => [m.ply, m]));
  const next = mistakeAt.get(cursor + 1);   // showing the position before one of my mistakes?
  const arrows: BoardArrow[] = showEngine && next && onGame
    ? [{ from: next.uci.slice(0, 2), to: next.uci.slice(2, 4), kind: "bad" },
      ...(next.best_uci ? [{ from: next.best_uci.slice(0, 2), to: next.best_uci.slice(2, 4), kind: "good" as const }] : [])]
    : [];
  const curMove = cursor > 0 ? moves[cursor - 1] : null;

  const save = async (fields: Partial<ReviewRecord>) => {
    setDraft((d) => ({ ...d, ...fields }));
    await api.saveReview(gameId, fields);
    setData((d) => d && { ...d, review: { ...d.review, ...fields } });
  };
  const toggleMark = (field: "turning_ply" | "confused_ply" | "distrust_ply") =>
    save({ [field]: draft[field] === cursor ? null : cursor });
  // one comment box for whatever move is on the board: game moves keep their note on the server (it counts as
  // pre-engine analysis), moves in my own lines keep it in the line tree
  const saveComment = async (text: string) => {
    if (onGame) {
      await api.saveNote(gameId, cursor, text);
      setData((d) => d && { ...d, notes: { ...d.notes, [String(cursor)]: text } });
    } else lines.annotate(lines.path, { comment: text });
  };
  const here = lines.path.length ? (nodeAt(lines.tree, lines.path) as LineNode | null) : null;
  const hereLabel = here ? moveLabel(lines.path.length, here.san) : "Start position";
  const anyNotes = Object.values(data.notes).some((n) => n) || !!draft.considered?.trim() || !!draft.expected?.trim();
  const canReveal = quick || (!!draft.turning_ply && anyNotes);

  const doReveal = async () => {
    setBusy("Running the engine on this game…");
    try {
      const d = await api.reveal(gameId);
      setData(d);
      setToolTab("engine");
    } catch {
      setError(quick ? "Couldn't run the engine. Is the API server running?" : "Couldn't reveal: mark the turning point and write a note first.");
    } finally {
      setBusy(null);
    }
  };
  const finish = async () => {
    setBusy("Saving…");
    try {
      setData(await api.completeReview(gameId, lesson));
    } finally {
      setBusy(null);
    }
  };

  const marks: GraphMark[] = [];
  if (r.turning_ply) marks.push({ ply: r.turning_ply, label: "You", kind: "you" });
  if (data.engine?.turning) marks.push({ ply: data.engine.turning.ply, label: "Engine", kind: "engine" });

  const headLine = !onGame ? (
    <span>Your line from {cursor ? label(cursor) : "the start"} · <button className="link" onClick={() => setCursor(cursor)}>back to the game</button></span>
  ) : curMove ? (
    <span>{label(cursor)}{curMove.clock_after !== null ? <span className="muted"> · {fmtClock(curMove.clock_after)} left</span> : null}</span>
  ) : <span>Start position</span>;
  const markList = ([["⚑ turning point", draft.turning_ply], ["? confused", draft.confused_ply], ["?! distrust", draft.distrust_ply]] as [string, number | null | undefined][])
    .filter(([, ply]) => !!ply) as [string, number][];

  return (
    <section className="page full">
      <header className="page-head compact">
        <div>
          <a href="#/games" className="back">← Games</a>
          <h1>vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""}</h1>
          <p className="muted small">
            {shortDate(g.date)} · {formatTc(g.time_control)} {g.speed} · you had {g.my_color} · <strong>{g.result}</strong>
            {g.termination === "Time forfeit" ? " on time" : ""}{g.opening ? ` · ${g.opening}` : ""}
          </p>
        </div>
        <div className="review-status">
          {revealed && (
            <button className="engine-toggle" aria-pressed={engineOn} onClick={() => { setEngineOn(!engineOn); setEngArrows([]); }}
              title={engineOn ? "Hide the engine for now (marks, arrows and engine tabs)" : "Show the engine again"}>
              <Cpu size={15} /> Engine {engineOn ? "on" : "off"}
            </button>
          )}
          <ol className="steps" aria-label="Review steps">
            {quick ? <li className="mode-pill"><Zap size={12} /> Quick analysis</li> : null}
            <li className={!revealed ? "on" : "done"}>1 · Your analysis</li>
            <li className={revealed && !done ? "on" : done ? "done" : ""}>2 · Engine{quick ? "" : " check"}</li>
            <li className={done ? "done" : ""}>3 · Lesson</li>
          </ol>
        </div>
      </header>

      <Workspace
        nav={{ prev: lines.prev ? () => lines.goTo(lines.prev!) : null, next: lines.next ? () => lines.goTo(lines.next!) : null }}
        board={fen && <PieceBoard id="review" fen={fen} orientation={g.my_color} arrows={bookArrows.length ? bookArrows : engArrows.length ? engArrows : arrows} askPromotion
          lastMove={lines.path[lines.path.length - 1] ?? null} onMove={(uci) => lines.goTo([...lines.path, uci])}
          shapes={drawings.shapes} onShapesChange={drawings.setShapes} />}
        under={<>
          <MaterialBar fen={fen} orientation={g.my_color} />
          <DrawingBar d={drawings} onSave={lines.saveShapes} />
          {showEngine && next && onGame && !engArrows.length && (
            <p className="small"><span className="bad-ink">Red</span>: your move {next.label}. <span className="good-ink">Green</span>: engine's {next.best_san}.</p>
          )}
        </>}
        moves={
          <MovesPanel lines={lines} onNav={lines.goTo} head={headLine}>
            <GameTree lines={lines} startFen={startFen} moves={moves} review={r} notes={data.notes}
              mistakes={showEngine ? mistakeAt : new Map()}
              glyphs={showEngine ? new Map((data.engine?.marks ?? []).map((m) => [m.ply, m.glyph])) : new Map()} />
          </MovesPanel>
        }
        tab={toolTab ?? (showEngine ? "engine" : "notes")} onTab={setToolTab}
        tools={[
          { key: "notes", label: "Your analysis", content: <>
          {!revealed && (
            <div className="card mode-card">
              <div className="mode-choice" role="radiogroup" aria-label="How to review this game">
                <button role="radio" aria-checked={!quick} className={`mode-opt${!quick ? " on" : ""}`} onClick={() => save({ mode: "full" })}>
                  <NotebookPen size={18} />
                  <span><strong>Full review</strong><span className="small">Your own pass first; the engine stays hidden until
                    you've marked the turning point and noted your thinking. Counts as analyzed on your plan.</span></span>
                </button>
                <button role="radio" aria-checked={quick} className={`mode-opt${quick ? " on" : ""}`} onClick={() => save({ mode: "quick" })}>
                  <Zap size={18} />
                  <span><strong>Quick analysis</strong><span className="small">Look through the game and bring in the engine
                    whenever you want. Doesn't count toward "analyzed before engine".</span></span>
                </button>
              </div>
              {quick && (
                <button className="primary big" disabled={!!busy} onClick={doReveal}><Cpu size={16} /> {busy ?? "Bring in the engine"}</button>
              )}
            </div>
          )}
          <div className="card">
            <MoveAnnotation label={hereLabel} glyph={here?.glyph}
              comment={onGame ? data.notes[String(cursor)] : here?.comment}
              onGlyph={here ? (gl) => lines.annotate(lines.path, { glyph: gl }) : undefined} onComment={saveComment}
              placeholder={!onGame ? "What does this line show?" : cursor ? "What did you see, fear or expect here during the game?"
                : "Your plan or feelings going into the game"}>
              {onGame && cursor > 0 && (
                <div className="row wrap marks-row">
                  <button className="chip" aria-pressed={draft.turning_ply === cursor} onClick={() => toggleMark("turning_ply")}
                    title="Where the game became difficult">⚑ Turning point</button>
                  <button className="chip" aria-pressed={draft.confused_ply === cursor} onClick={() => toggleMark("confused_ply")}
                    title="Where you first felt confused">? Felt confused</button>
                  <button className="chip" aria-pressed={draft.distrust_ply === cursor} disabled={!curMove?.is_mine}
                    onClick={() => toggleMark("distrust_ply")} title="The first of your moves you now distrust">?! Distrust</button>
                </div>
              )}
            </MoveAnnotation>
            <p className="small muted mark-summary">
              {markList.map(([t, ply]) => (
                <button key={t} className="link small" onClick={() => setCursor(ply)} title="Go to this move">{t} {label(ply)}</button>
              ))}
              {!draft.turning_ply && <span>No turning point yet: go to the move where the game became difficult and mark it.</span>}
            </p>
          </div>
            {!revealed && (
            <div className="card">
              <h2>Before the engine{quick ? <span className="muted small"> · optional</span> : null}</h2>
              <label className="field-block">
                <span>{data.questions[1]}</span>
                <textarea rows={2} value={draft.considered ?? ""} onChange={(e) => setDraft({ ...draft, considered: e.target.value })}
                  onBlur={() => save({ considered: draft.considered ?? "" })} />
              </label>
              <label className="field-block">
                <span>{data.questions[2]}</span>
                <textarea rows={2} value={draft.expected ?? ""} onChange={(e) => setDraft({ ...draft, expected: e.target.value })}
                  onBlur={() => save({ expected: draft.expected ?? "" })} />
              </label>
              <fieldset className="opt">
                <legend>{data.questions[4]}</legend>
                <div className="seg">
                  {KINDS.map((k) => (
                    <button key={k.id} aria-pressed={draft.deciding_error === k.id} onClick={() => save({ deciding_error: k.id })}>
                      {k.label}
                    </button>
                  ))}
                </div>
              </fieldset>
              {!quick && (
              <button className="primary big" disabled={!canReveal || !!busy} onClick={doReveal}>
                {busy ?? "Reveal the engine"}
              </button>
              )}
              {!canReveal && (
                <p className="small muted">
                  First {!draft.turning_ply ? "mark where the game became difficult" : ""}{!draft.turning_ply && !anyNotes ? " and " : ""}
                  {!anyNotes ? "comment on a move or answer a question" : ""}.
                </p>
              )}
            </div>
            )}
          </> },
          ...(showEngine && data.engine ? [{ key: "engine", label: quick ? "Engine" : "Engine check", badge: data.engine.mistakes.length || null, content: <>
            <div className="card">
              <h2>Engine check</h2>
              <EvalGraph curve={data.engine.curve} labelFor={label} cursor={cursor} onSelect={setCursor} marks={marks}
                dots={data.engine.mistakes.map((m) => ({ ply: m.ply, severity: m.severity }))} />
              {data.engine.glyph_counts && <MoveQuality marks={data.engine.marks} counts={data.engine.glyph_counts} cursor={cursor}
                onGo={setCursor} opponent={g.opponent} />}
              <ul className="compare">
                {(data.comparison ?? []).map((c) => (
                  <li key={c.text} className={c.ok === true ? "good-ink" : c.ok === false ? "bad-ink" : ""}>
                    {c.ok === true ? "✓ " : c.ok === false ? "✗ " : "• "}<span className="ink">{c.text}</span>
                  </li>
                ))}
              </ul>
            </div>
              <div className="card">
                <h2>Your mistakes ({data.engine.mistakes.length})</h2>
                {data.engine.mistakes.length === 0 && <p className="muted">No moves lost 10% or more. Well played.</p>}
                <div className="mistakes">
                  {data.engine.mistakes.map((m) => (
                    <MistakeRow key={m.ply} m={m} gameId={gameId} types={data.error_types} onShow={() => setCursor(m.ply - 1)} onSaved={load} />
                  ))}
                </div>
              </div>
              <div className="card">
                <h2>{done ? "Lesson" : "State the lesson in one sentence"}</h2>
                <input type="text" className="lesson-input" value={lesson} maxLength={300} onChange={(e) => setLesson(e.target.value)}
                  placeholder="e.g. Before every move, check what the opponent's last move attacks." />
                <div className="row">
                  <button className="primary" disabled={lesson.trim().length < 3 || !!busy} onClick={finish}>
                    {done ? "Update lesson" : "Finish review"}
                  </button>
                  {done && <span className="small good-ink">✓ Reviewed.{quick ? "" : " Counted as analyzed on your plan."}</span>}
                </div>
              </div>
              <FollowUpsCard gameId={gameId} refresh={`${r.status}-${data.engine.mistakes.length}`} done={done} />
          </> }] : []),
          ...(showEngine ? [{ key: "lines", label: "Engine lines", content: (
            <div className="pad">
              <EnginePanel fen={fen} myColor={g.my_color} onPlay={(ucis) => lines.goTo([...lines.path, ...ucis])} onArrows={setEngArrows} />
              <p className="small muted">For whatever position is on the board, including your own lines. Click a move to play the line
                up to there; it becomes one of your lines.</p>
            </div>
          ) }] : []),
          { key: "book", label: "Opening book", content: (
            <div className="pad">
              <BookPanel fen={fen} color={g.my_color} path={lines.path} onPlay={(u) => lines.goTo([...lines.path, u])} onArrows={setBookArrows} />
            </div>
          ) },
          { key: "rep", label: "Repertoire", content: <RepertoireCard gameId={gameId} onShow={(ply) => setCursor(ply)} /> },
        ]}
      />
    </section>
  );
}

export const GLYPH_INFO: { g: Glyph; name: string; cls: string; tip: string }[] = [
  { g: "!!", name: "Brilliant", cls: "brill", tip: "The only good move, and it gives up material" },
  { g: "!", name: "Only move", cls: "good", tip: "The engine's move, at least 15% better than anything else" },
  { g: "!?", name: "Interesting", cls: "inter", tip: "A sacrifice within 5% of the best move" },
  { g: "?!", name: "Inaccuracy", cls: "inacc", tip: "Lost 10–20% winning chance" },
  { g: "?", name: "Mistake", cls: "mist", tip: "Lost 20–30% winning chance" },
  { g: "??", name: "Blunder", cls: "blund", tip: "Lost 30% or more winning chance" },
];
const glyphCls = (g: Glyph) => GLYPH_INFO.find((x) => x.g === g)?.cls ?? "";

/** The engine's symbols for both players: counts side by side; click a count to step through those moves. */
function MoveQuality({ marks, counts, cursor, onGo, opponent }: {
  marks: MoveMark[]; counts: Record<"me" | "opponent", Record<Glyph, number>>; cursor: number;
  onGo: (ply: number) => void; opponent: string;
}) {
  const go = (side: "me" | "opponent", g: Glyph) => {
    const list = marks.filter((m) => m.side === side && m.glyph === g);
    if (!list.length) return;
    const next = list.find((m) => m.ply > cursor) ?? list[0];   // the next one after the board, then wrap round
    onGo(next.ply);
  };
  return (
    <div className="move-quality">
      <table>
        <thead><tr><th /><th>You</th><th title={opponent}>Opponent</th></tr></thead>
        <tbody>
          {GLYPH_INFO.map((x) => (
            <tr key={x.g} title={x.tip}>
              <th scope="row"><span className={`qg ${x.cls}`}>{x.g}</span> {x.name}</th>
              {(["me", "opponent"] as const).map((side) => {
                const n = counts[side]?.[x.g] ?? 0;
                return (
                  <td key={side}>
                    {n ? <button className={`q-count ${x.cls}`} onClick={() => go(side, x.g)}
                      title={`Go to the ${n > 1 ? "next " : ""}${x.name.toLowerCase()}`}>{n}</button> : <span className="muted">0</span>}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="small muted">Click a number to step through those moves. Symbols are the engine's, for both sides.</p>
    </div>
  );
}

function GameTree({ lines, startFen, moves, review, notes, mistakes, glyphs }: {
  lines: ReturnType<typeof useLines>; startFen: string; moves: ReviewPayload["moves"]; review: ReviewRecord;
  notes: Record<string, string>; mistakes: Map<number, Mistake>; glyphs: Map<number, Glyph>;
}) {
  const isGame = (n: LineNode, p: string[]) => !!n.locked && p.length <= moves.length;
  return (
    <MoveTree tree={lines.tree} startFen={startFen} path={lines.path} line={lines.line} onSelect={lines.goTo} marked={lines.marked}
      commentFor={(p, n) => (isGame(n, p) ? notes[String(p.length)] || undefined : n.comment)}
      cellClass={(p, n) => {
        if (!isGame(n, p)) return "var-move";
        const m = moves[p.length - 1];
        const mk = mistakes.get(m.ply);
        return `${m.is_mine ? "mine" : ""}${mk ? ` sev-${mk.severity}` : ""}`;
      }}
      decorate={(p, n) => {
        if (!isGame(n, p)) return null;
        const ply = p.length;
        const gl = glyphs.get(ply);
        const flags = [
          review.turning_ply === ply && "⚑", review.confused_ply === ply && "?", review.distrust_ply === ply && "?!",
        ].filter(Boolean).join(" ");
        return (
          <>
            {gl && <span className={`qg-inline ${glyphCls(gl)}`}>{gl}</span>}
            {flags && <span className="flags"> {flags}</span>}
          </>
        );
      }} />
  );
}

function MistakeRow({ m, gameId, types, onShow, onSaved }: {
  m: Mistake; gameId: string; types: string[]; onShow: () => void; onSaved: () => void;
}) {
  const [cat, setCat] = useState(m.journal?.category ?? m.category ?? "");
  const [lesson, setLesson] = useState(m.journal?.lesson ?? "");
  const [open, setOpen] = useState(false);
  const add = async () => {
    await api.addJournal(gameId, m.ply, cat, lesson);
    setOpen(false);
    onSaved();
  };
  return (
    <div className={`mistake sev-${m.severity}`}>
      <div className="mistake-head">
        <button className="link" onClick={onShow}><strong>{m.label}</strong></button>
        <span className="sev-tag">{m.severity} · −{Math.round(m.loss)}%</span>
        {m.best_san && <span className="small">best <strong>{m.best_san}</strong></span>}
        {m.journal ? <span className="badge good">✓ In journal · {m.journal.category}</span>
          : <button className="small-btn" onClick={() => setOpen(!open)}>+ Journal</button>}
      </div>
      <p className="small muted">
        {m.category ? <><strong>Suggested: {m.category}.</strong> </> : null}{m.reason}
      </p>
      {open && (
        <div className="journal-form">
          <select value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Error type">
            <option value="">Choose an error type…</option>
            {types.map((t) => <option key={t}>{t}</option>)}
          </select>
          <input type="text" value={lesson} onChange={(e) => setLesson(e.target.value)} placeholder="Lesson (optional)" />
          <button className="primary small-btn" disabled={!cat} onClick={add}>Save</button>
        </div>
      )}
    </div>
  );
}
