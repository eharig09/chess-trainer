import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type DrillPosition, type DrillSession, type RoutineStepResult } from "../../api";
import { PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
import { formatTc } from "../../filters";
import { InlineLoading, PageLoading } from "../../components/Loading";

type StepId = "changed" | "checks" | "candidates" | "hanging" | "move";
const STEP_IDS: StepId[] = ["changed", "checks", "candidates", "hanging", "move"];
const TASKS: Record<StepId, string> = {
  changed: "Click each of your pieces that their last move attacks: a new attacker, a discovered attack, or check. Nothing? Just press Check.",
  checks: "Find every legal check. Drag each one: they're collected, not played. Then switch to your opponent's side and do the same.",
  candidates: "Drag two or three reasonable moves. They're collected, not played.",
  hanging: "Click every piece, yours or theirs, that is hanging: attacked and undefended, or attacked by a cheaper piece.",
  move: "Now play your move.",
};
const SHORT: Record<StepId, string> = {
  changed: "Last move", checks: "All checks", candidates: "Candidates", hanging: "Hanging", move: "Move",
};

export function flipTurn(fen: string): string | null {
  const p = fen.split(" ");
  p[1] = p[1] === "w" ? "b" : "w";
  p[3] = "-";
  const f = p.join(" ");
  try {
    const c = new Chess(f);
    return c.isCheck() ? null : f;   // can't hand over the move while giving check
  } catch {
    return null;
  }
}

function moveInfo(fen: string, uci: string): { san: string; check: boolean } | null {
  try {
    const c = new Chess(fen);
    const m = c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    return { san: m.san, check: c.isCheck() };
  } catch {
    return null;
  }
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Routine({ onExit }: { onExit: () => void }) {
  const [session, setSession] = useState<number | null>(null);
  const [sess, setSess] = useState<DrillSession | null>(null);
  const [pos, setPos] = useState<DrillPosition | null>(null);
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<string[]>([]);
  const [mine, setMine] = useState<{ uci: string; san: string }[]>([]);
  const [theirs, setTheirs] = useState<{ uci: string; san: string }[]>([]);
  const [side, setSide] = useState<"mine" | "theirs">("mine");
  const [cands, setCands] = useState<{ uci: string; san: string }[]>([]);
  const [result, setResult] = useState<RoutineStepResult | null>(null);
  const [scores, setScores] = useState<Partial<Record<StepId, number>>>({});
  const [flash, setFlash] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const started = useRef(Date.now());

  const load = useCallback(async () => {
    setPos(null); setStep(0); setPicked([]); setMine([]); setTheirs([]); setSide("mine"); setCands([]);
    setResult(null); setScores({}); setFlash(null); setError(null);
    try {
      setPos(await api.drillPosition("routine"));
      started.current = Date.now();
    } catch {
      setError("No positions available yet.");
    }
  }, []);

  useEffect(() => {
    api.drillSession("routine").then(({ id }) => setSession(id));
    load();
  }, [load]);

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!pos) return <PageLoading label="Loading a position from your games…" board />;

  const id = STEP_IDS[step];
  const routine = pos.routine;
  const question = id === "move" ? "Play your move" : `${routine[step]?.label}: ${routine[step]?.text}`;
  const theirFen = flipTurn(pos.fen);
  const boardFen = id === "checks" && side === "theirs" && theirFen ? theirFen : pos.fen;
  const done = step >= STEP_IDS.length;

  const check = async (extra?: { moves?: string[] }) => {
    setBusy(true);
    try {
      const r = await api.routineStep({
        game_id: pos.game_id, ply: pos.ply, step: id, squares: picked,
        moves: extra?.moves ?? (id === "checks" ? mine.map((m) => m.uci) : cands.map((m) => m.uci)),
        their_moves: theirs.map((m) => m.uci),
      });
      setResult(r);
      const sc = { ...scores, [id]: r.score };
      setScores(sc);
      if (id === "move") {
        const total = Object.values(sc).reduce((a, b) => a + (b ?? 0), 0) / STEP_IDS.length;
        const a = await api.drillAttempt({ session_id: session, kind: "routine", game_id: pos.game_id, ply: pos.ply,
          seconds: (Date.now() - started.current) / 1000, score: total, detail: sc as Record<string, number> });
        setSess(a.session);
      }
    } finally {
      setBusy(false);
    }
  };

  const nextStep = () => { setResult(null); setPicked([]); setFlash(null); setStep(step + 1); };

  const onSquare = (sq: string) => {
    if (result || (id !== "changed" && id !== "hanging")) return;
    const c = new Chess(pos.fen);
    if (!c.get(sq as never)) return;
    setPicked(picked.includes(sq) ? picked.filter((x) => x !== sq) : [...picked, sq]);
  };

  const onMove = (uci: string) => {
    if (result || busy) return;
    if (id === "checks") {
      const info = moveInfo(boardFen, uci);
      if (!info) return;
      if (!info.check) { setFlash(`${info.san} isn't a check.`); return; }
      setFlash(null);
      const list = side === "mine" ? mine : theirs;
      if (list.some((m) => m.uci === uci)) return;
      (side === "mine" ? setMine : setTheirs)([...list, { uci, san: info.san }]);
    } else if (id === "candidates") {
      const info = moveInfo(pos.fen, uci);
      if (!info || cands.some((m) => m.uci === uci) || cands.length >= 4) return;
      setCands([...cands, { uci, san: info.san }]);
    } else if (id === "move") {
      check({ moves: [uci] });
    }
  };

  // board marks
  const marks: Record<string, SquareMark> = {};
  if ((id === "changed" || id === "hanging") && !done) {
    if (result) {
      result.found.forEach((s) => (marks[s] = "good"));
      result.missed.forEach((s) => (marks[s] = "miss"));
      result.extra.forEach((s) => (marks[s] = "bad"));
    } else picked.forEach((s) => (marks[s] = "pick"));
  }
  const arrows: BoardArrow[] = [];
  if (result?.threat && id === "changed") arrows.push({ from: result.threat.uci.slice(0, 2), to: result.threat.uci.slice(2, 4), kind: "bad" });
  if (result && (id === "candidates" || id === "move") && result.engine_best?.[0])
    arrows.push({ from: result.engine_best[0].uci.slice(0, 2), to: result.engine_best[0].uci.slice(2, 4), kind: "good" });
  const movable = !result && !busy && (id === "checks" || id === "candidates" || id === "move");
  const g = pos.game;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Thinking routine</h1>
          <p className="muted small">
            The plan's four in-game questions, one at a time, on a position from your games.
            {sess && ` This session: ${sess.attempted} position${sess.attempted === 1 ? "" : "s"}, ${mmss(sess.seconds)}.`}
          </p>
        </div>
        <button onClick={onExit}>End</button>
      </header>
      <ol className="steps" aria-label="Routine steps">
        {STEP_IDS.map((s, i) => (
          <li key={s} className={i === step ? "on" : i < step ? "done" : ""}>
            {SHORT[s]}{scores[s] !== undefined && ` · ${Math.round(100 * (scores[s] ?? 0))}%`}
          </li>
        ))}
      </ol>

      <div className="study" style={{ marginTop: "1rem" }}>
        <div className="study-board">
          <PieceBoard drawable id={`rt-${pos.game_id}-${pos.ply}-${side}`} fen={boardFen} orientation={pos.color} marks={marks}
            arrows={arrows} lastMove={id === "checks" && side === "theirs" ? null : pos.last_move?.uci ?? null}
            onSquareClick={onSquare} onMove={movable ? onMove : undefined} askPromotion={id === "move"} />
          <p className="small muted">
            From your game vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""} · {g.date} · {formatTc(g.time_control)}.
            You're {pos.color}. {pos.last_move && <>Their last move: <strong>{pos.last_move.label}</strong>.</>}
          </p>
        </div>

        <aside className="study-side">
          {done ? (
            <Summary scores={scores} onNext={load} pos={pos} />
          ) : (
            <>
              <h2 style={{ margin: 0 }}>{question}</h2>
              <p className="small">{TASKS[id]}</p>

              {id === "checks" && (
                <>
                  <div className="seg">
                    <button aria-pressed={side === "mine"} onClick={() => setSide("mine")}>My checks ({mine.length})</button>
                    <button aria-pressed={side === "theirs"} disabled={!theirFen} onClick={() => setSide("theirs")}
                      title={theirFen ? "" : "Not available: you're in check"}>Their checks ({theirs.length})</button>
                  </div>
                  <MoveChips label="Mine" list={mine} onRemove={(u) => setMine(mine.filter((m) => m.uci !== u))} disabled={!!result} />
                  <MoveChips label="Theirs" list={theirs} onRemove={(u) => setTheirs(theirs.filter((m) => m.uci !== u))} disabled={!!result} />
                </>
              )}
              {id === "candidates" && (
                <MoveChips label="Candidates" list={cands} onRemove={(u) => setCands(cands.filter((m) => m.uci !== u))} disabled={!!result} />
              )}
              {flash && <p className="small bad-ink">{flash}</p>}

              {!result && id !== "move" && (
                <button className="primary" disabled={busy || (id === "candidates" && cands.length < 2)} onClick={() => check()}>
                  {busy ? "Checking…" : id === "candidates" && cands.length < 2 ? "Add at least two" : "Check"}
                </button>
              )}
              {busy && id === "move" && <InlineLoading label="Checking…" />}

              {result && <StepResult id={id} r={result} />}
              {result && <button className="primary" onClick={nextStep}>{step + 1 < STEP_IDS.length ? "Next question" : "See summary"}</button>}
            </>
          )}
        </aside>
      </div>
    </section>
  );
}

function MoveChips({ label, list, onRemove, disabled }: {
  label: string; list: { uci: string; san: string }[]; onRemove: (u: string) => void; disabled: boolean;
}) {
  return (
    <div className="chips-row">
      <span className="small muted">{label}:</span>
      {list.length === 0 ? <span className="small muted">none yet</span> : list.map((m) => (
        <button key={m.uci} className="chip" disabled={disabled} onClick={() => onRemove(m.uci)} title="Remove">{m.san} ×</button>
      ))}
    </div>
  );
}

const pct = (x: number) => `${Math.round(100 * x)}%`;

function StepResult({ id, r }: { id: StepId; r: RoutineStepResult }) {
  const good = r.score >= 0.99;
  return (
    <div className={`banner ${good ? "good" : r.score >= 0.5 ? "" : "bad"}`}>
      <strong>{good ? "✓ " : ""}{pct(r.score)}</strong>
      {id === "changed" && (
        <>
          <span>
            {r.correct.length ? <>Newly attacked: {(r.details ?? []).join(", ")}.</> : "The last move didn't attack anything new."}
            {r.check && " It's check."}{r.captured && ` It captured your ${r.captured}.`}
          </span>
          {r.missed.length > 0 && <span className="small">Missed (orange): {r.missed.join(", ")}.</span>}
          {r.extra.length > 0 && <span className="small">Not newly attacked (red): {r.extra.join(", ")}.</span>}
          {r.threat && (
            <span className="small">
              {r.threat.real
                ? <>Their threat if you ignore it: <strong>{r.threat.san}</strong> (red arrow, about {Math.round(r.threat.swing)}% swing).</>
                : <>No serious threat: their best follow-up would be {r.threat.san}.</>}
            </span>
          )}
        </>
      )}
      {id === "checks" && (
        <>
          <span>Your checks: {r.mine?.length ? r.mine.join(", ") : "none"}. Theirs: {r.theirs?.length ? r.theirs.join(", ") : "none"}.</span>
          {(r.missed_mine?.length || r.missed_theirs?.length) ? (
            <span className="small">Missed: {[...(r.missed_mine ?? []), ...(r.missed_theirs ?? []).map((s) => `${s} (theirs)`)].join(", ")}.</span>
          ) : null}
          {r.captures && r.captures.length > 0 && <span className="small muted">Your captures: {r.captures.join(", ")}.</span>}
        </>
      )}
      {id === "candidates" && (
        <>
          <ul className="plain small">
            {r.moves?.map((m) => <li key={m.uci}>{m.ok ? "✓" : "✗"} {m.san}{m.loss !== null && m.loss >= 0.5 ? ` (−${Math.round(m.loss)}%)` : ""}</li>)}
          </ul>
          <span className="small">Engine's top moves: {r.engine_best?.map((m) => m.san).join(", ")}{r.has_best ? ": you had the best one." : "."}</span>
        </>
      )}
      {id === "hanging" && (
        <>
          <span>{r.correct.length ? <>Hanging: {(r.details ?? []).join(", ")}.</> : "Nothing was hanging."}</span>
          {r.missed.length > 0 && <span className="small">Missed (orange): {r.missed.join(", ")}.</span>}
          {r.extra.length > 0 && <span className="small">Not hanging (red): {r.extra.join(", ")}: defended well enough.</span>}
        </>
      )}
      {id === "move" && (
        <>
          <span>{r.ok ? `${r.san} is a good move.` : `${r.san} loses about ${Math.round(r.loss ?? 0)}%.`} Engine's best: <strong>{r.engine_best?.[0]?.san}</strong>.</span>
          <span className="small">In the game you played {r.played_in_game}.</span>
        </>
      )}
    </div>
  );
}

function Summary({ scores, onNext, pos }: { scores: Partial<Record<StepId, number>>; onNext: () => void; pos: DrillPosition }) {
  const total = Object.values(scores).reduce((a, b) => a + (b ?? 0), 0) / STEP_IDS.length;
  return (
    <div className="card">
      <h2>Routine done: {pct(total)}</h2>
      <ul className="plain">
        {STEP_IDS.map((s) => <li key={s}>{SHORT[s]}: <strong>{pct(scores[s] ?? 0)}</strong></li>)}
      </ul>
      <div className="row">
        <button className="primary" onClick={onNext} autoFocus>Next position</button>
        <a className="small" href={`#/games/${pos.game_id}`}>Open the game</a>
      </div>
    </div>
  );
}
