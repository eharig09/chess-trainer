import { useCallback, useEffect, useState } from "react";
import { api, type Mistake, type ReviewPayload, type ReviewRecord } from "../../api";
import { EvalGraph, type GraphMark } from "../../components/EvalGraph";
import { moveLabel, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { formatTc } from "../../filters";

const KINDS = [
  { id: "tactical", label: "Tactical" },
  { id: "strategic", label: "Strategic" },
  { id: "opening", label: "Opening-related" },
  { id: "time", label: "Time-related" },
];

const fmtClock = (s: number | null) =>
  s === null ? "" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function GameReview({ gameId }: { gameId: string }) {
  const [data, setData] = useState<ReviewPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cursor, setCursor] = useState(0);        // number of moves played on the board
  const [draft, setDraft] = useState<Partial<ReviewRecord>>({});
  const [noteDraft, setNoteDraft] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [lesson, setLesson] = useState("");

  const load = useCallback(() => {
    api.review(gameId).then((d) => {
      setData(d);
      setDraft(d.review);
      setLesson(d.review.lesson ?? "");
    }).catch(() => setError("Game not found."));
  }, [gameId]);
  useEffect(load, [load]);

  const moves = data?.moves ?? [];
  useEffect(() => setNoteDraft(data?.notes[String(cursor)] ?? ""), [cursor, data]);

  // keyboard navigation
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select")) return;
      if (e.key === "ArrowLeft") setCursor((c) => Math.max(0, c - 1));
      if (e.key === "ArrowRight") setCursor((c) => Math.min(moves.length, c + 1));
      if (e.key === "Home") setCursor(0);
      if (e.key === "End") setCursor(moves.length);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [moves.length]);

  if (error) return <section className="page"><p className="callout">{error}</p></section>;
  if (!data) return <section className="page"><p className="muted">Loading game…</p></section>;

  const g = data.game;
  const r = data.review;
  const revealed = r.status !== "notes";
  const done = r.status === "done";
  const fen = cursor === 0 ? moves[0]?.fen_before : moves[cursor - 1].fen_after;
  const label = (ply: number) => (ply >= 1 && ply <= moves.length ? moveLabel(ply, moves[ply - 1].san) : "start");
  const mistakeAt = new Map((data.engine?.mistakes ?? []).map((m) => [m.ply, m]));
  const next = mistakeAt.get(cursor + 1);   // showing the position before one of my mistakes?
  const arrows: BoardArrow[] = revealed && next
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
  const saveNote = async () => {
    if ((data.notes[String(cursor)] ?? "") === noteDraft.trim()) return;
    await api.saveNote(gameId, cursor, noteDraft);
    setData((d) => d && { ...d, notes: { ...d.notes, [String(cursor)]: noteDraft.trim() } });
  };
  const anyNotes = Object.values(data.notes).some((n) => n) || !!draft.considered?.trim() || !!draft.expected?.trim();
  const canReveal = !!draft.turning_ply && anyNotes;

  const doReveal = async () => {
    setBusy("Running the engine on this game…");
    try {
      const d = await api.reveal(gameId);
      setData(d);
    } catch {
      setError("Couldn't reveal: mark the turning point and write a note first.");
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

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <a href="#/games" className="small">← Games</a>
          <h1>vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""}</h1>
          <p className="muted">
            {g.date} · {formatTc(g.time_control)} {g.speed} · you had {g.my_color} · <strong>{g.result}</strong>
            {g.termination === "Time forfeit" ? " on time" : ""} · {g.opening ?? ""}
          </p>
        </div>
        <ol className="steps" aria-label="Review steps">
          <li className={!revealed ? "on" : "done"}>1 · Your analysis</li>
          <li className={revealed && !done ? "on" : done ? "done" : ""}>2 · Engine check</li>
          <li className={done ? "done" : ""}>3 · Lesson</li>
        </ol>
      </header>

      <div className="review-layout">
        <div className="review-board">
          {fen && <PieceBoard id="review" fen={fen} orientation={g.my_color} arrows={arrows}
            lastMove={curMove?.uci ?? null} />}
          <div className="row spread">
            <div className="row">
              <button onClick={() => setCursor(0)} title="Start (Home)">⏮</button>
              <button onClick={() => setCursor(Math.max(0, cursor - 1))} title="Back (←)">◀</button>
              <button onClick={() => setCursor(Math.min(moves.length, cursor + 1))} title="Forward (→)">▶</button>
              <button onClick={() => setCursor(moves.length)} title="End (End)">⏭</button>
            </div>
            <span className="small muted">
              {curMove ? `${label(cursor)}${curMove.clock_after !== null ? ` · ${fmtClock(curMove.clock_after)} left` : ""}` : "Start position"}
            </span>
          </div>
          {revealed && next && (
            <p className="small"><span className="bad-ink">Red</span>: your move {next.label}. <span className="good-ink">Green</span>: engine's {next.best_san}.</p>
          )}
          <MoveList moves={moves} cursor={cursor} onSelect={setCursor} review={r} notes={data.notes}
            mistakes={revealed ? mistakeAt : new Map()} />
        </div>

        <div className="review-side">
          {/* ---------- marks & note for the current move: always available */}
          <div className="card">
            <h2>{cursor ? `At ${label(cursor)}` : "Before the first move"}</h2>
            <div className="row wrap">
              <button aria-pressed={draft.turning_ply === cursor} disabled={!cursor} onClick={() => toggleMark("turning_ply")}>
                ⚑ Game became difficult here
              </button>
              <button aria-pressed={draft.confused_ply === cursor} disabled={!cursor} onClick={() => toggleMark("confused_ply")}>
                ? First felt confused here
              </button>
              <button aria-pressed={draft.distrust_ply === cursor} disabled={!curMove?.is_mine} onClick={() => toggleMark("distrust_ply")}>
                ?! First move I now distrust
              </button>
            </div>
            <label className="field-block">
              <span>Note for this move (what you saw, what you expected, candidates)</span>
              <textarea rows={3} value={noteDraft} onChange={(e) => setNoteDraft(e.target.value)} onBlur={saveNote}
                placeholder={cursor ? "e.g. Wanted Nf5 but feared ...g6; expected Qd2" : "Overall plan or feelings going in"} />
            </label>
            <p className="small muted">
              {draft.turning_ply ? `Turning point: ${label(draft.turning_ply)}` : "No turning point marked yet"}
              {draft.confused_ply ? ` · confused at ${label(draft.confused_ply)}` : ""}
              {draft.distrust_ply ? ` · distrust ${label(draft.distrust_ply)}` : ""}
            </p>
          </div>

          {!revealed && (
            <div className="card">
              <h2>Your analysis (no engine yet)</h2>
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
              <p className="small muted">Use the buttons above on the board position to answer "where did I first feel confused" and "which move do I now distrust".</p>
              <button className="primary big" disabled={!canReveal || !!busy} onClick={doReveal}>
                {busy ?? "Reveal the engine"}
              </button>
              {!canReveal && (
                <p className="small muted">
                  First {!draft.turning_ply ? "mark where the game became difficult" : ""}{!draft.turning_ply && !anyNotes ? " and " : ""}
                  {!anyNotes ? "write at least one note or answer" : ""}.
                </p>
              )}
            </div>
          )}

          {revealed && data.engine && (
            <>
              <div className="card">
                <h2>Engine check</h2>
                <EvalGraph curve={data.engine.curve} labelFor={label} cursor={cursor} onSelect={setCursor} marks={marks}
                  dots={data.engine.mistakes.map((m) => ({ ply: m.ply, severity: m.severity }))} />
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
                  {done && <span className="small good-ink">✓ Reviewed. Counted as analyzed on your plan.</span>}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function MoveList({ moves, cursor, onSelect, review, notes, mistakes }: {
  moves: ReviewPayload["moves"]; cursor: number; onSelect: (n: number) => void; review: ReviewRecord;
  notes: Record<string, string>; mistakes: Map<number, Mistake>;
}) {
  const rows = [];
  for (let i = 0; i < moves.length; i += 2) rows.push(moves.slice(i, i + 2));
  const cell = (m: ReviewPayload["moves"][number] | undefined) => {
    if (!m) return <span />;
    const mk = mistakes.get(m.ply);
    const flags = [
      review.turning_ply === m.ply && "⚑", review.confused_ply === m.ply && "?", review.distrust_ply === m.ply && "?!",
      notes[String(m.ply)] && "✎",
    ].filter(Boolean).join(" ");
    return (
      <button className={`mv-cell${cursor === m.ply ? " on" : ""}${m.is_mine ? " mine" : ""}${mk ? ` sev-${mk.severity}` : ""}`}
        onClick={() => onSelect(m.ply)}>
        {m.san}{mk && <span className="sev"> {mk.severity === "blunder" ? "??" : mk.severity === "mistake" ? "?" : "?!"}</span>}
        {flags && <span className="flags"> {flags}</span>}
      </button>
    );
  };
  return (
    <div className="mv-list" role="list">
      {rows.map((pair, i) => (
        <div key={i} className="mv-row" role="listitem">
          <span className="mv-no">{i + 1}.</span>
          {cell(pair[0])}
          {cell(pair[1])}
        </div>
      ))}
    </div>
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
