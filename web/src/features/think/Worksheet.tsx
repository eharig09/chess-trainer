import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type DrillPosition, type DrillSession, type WorksheetResult } from "../../api";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { formatTc } from "../../filters";
import { PageLoading } from "../../components/Loading";

const EVALS = [
  { id: "winning", label: "I'm winning" }, { id: "better", label: "Better" }, { id: "equal", label: "Equal" },
  { id: "worse", label: "Worse" }, { id: "losing", label: "Losing" },
];
const pct = (x: number) => `${Math.round(100 * x)}%`;
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Worksheet({ onExit }: { onExit: () => void }) {
  const [session, setSession] = useState<number | null>(null);
  const [sess, setSess] = useState<DrillSession | null>(null);
  const [pos, setPos] = useState<DrillPosition | null>(null);
  const [cands, setCands] = useState("");
  const [line, setLine] = useState("");
  const [defence, setDefence] = useState("");
  const [evaluation, setEvaluation] = useState("");
  const [result, setResult] = useState<WorksheetResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState(0);         // after grading: plies of my line shown on the board
  const [elapsed, setElapsed] = useState(0);
  const started = useRef(Date.now());

  const load = useCallback(async () => {
    setPos(null); setCands(""); setLine(""); setDefence(""); setEvaluation(""); setResult(null); setView(0); setError(null);
    try {
      setPos(await api.drillPosition("calc"));
      started.current = Date.now();
    } catch {
      setError("No positions available yet.");
    }
  }, []);
  useEffect(() => {
    api.drillSession("calc").then(({ id }) => setSession(id));
    load();
  }, [load]);
  useEffect(() => {
    const t = window.setInterval(() => !result && setElapsed((Date.now() - started.current) / 1000), 1000);
    return () => window.clearInterval(t);
  }, [result]);

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!pos) return <PageLoading label="Loading a position from your games…" board />;

  const grade = async () => {
    setBusy(true);
    try {
      const r = await api.gradeWorksheet({ game_id: pos.game_id, ply: pos.ply, candidates: cands, line, defence, evaluation });
      setResult(r);
      setView(0);
      const detail: Record<string, number> = { candidates: r.candidates.score, line: r.line.score, evaluation: r.evaluation.score };
      if (!r.defence.na) detail.defence = r.defence.score;
      const a = await api.drillAttempt({ session_id: session, kind: "calc", game_id: pos.game_id, ply: pos.ply,
        seconds: (Date.now() - started.current) / 1000, score: r.score, detail });
      setSess(a.session);
    } finally {
      setBusy(false);
    }
  };

  // board: the start position until graded, then my line ply by ply
  const plies = result?.line.plies ?? [];
  let fen = pos.fen;
  let last: string | null = pos.last_move?.uci ?? null;
  if (result && view > 0) {
    const c = new Chess(pos.fen);
    for (const p of plies.slice(0, view)) c.move({ from: p.uci.slice(0, 2), to: p.uci.slice(2, 4), promotion: p.uci[4] });
    fen = c.fen();
    last = plies[view - 1].uci;
  }
  const arrows: BoardArrow[] = [];
  if (result && view < plies.length && plies[view] && !plies[view].ok && plies[view].best_uci) {
    const b = plies[view].best_uci!;
    arrows.push({ from: b.slice(0, 2), to: b.slice(2, 4), kind: "good" });
  }
  if (result && view === 0 && !plies.length && result.engine_best[0]) {
    const b = result.engine_best[0].uci;
    arrows.push({ from: b.slice(0, 2), to: b.slice(2, 4), kind: "good" });
  }
  const g = pos.game;
  const canGrade = (cands.trim() || line.trim()) && !busy;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Calculation worksheet</h1>
          <p className="muted small">
            Don't move the pieces: write it all down, then let the engine grade each part.
            {sess && ` This session: ${sess.attempted} worksheet${sess.attempted === 1 ? "" : "s"}, ${mmss(sess.seconds)}`}
            {sess?.counted && <span className="badge good" style={{ marginLeft: 6 }}>✓ counted toward your plan</span>}
          </p>
        </div>
        <button onClick={onExit}>End</button>
      </header>

      <div className="study">
        <div className="study-board">
          <PieceBoard drawable id={`ws-${pos.game_id}-${pos.ply}`} fen={fen} orientation={pos.color} lastMove={last} arrows={arrows} />
          {result && plies.length > 0 && (
            <div className="row">
              <button onClick={() => setView(0)} disabled={view === 0}>⏮</button>
              <button onClick={() => setView(Math.max(0, view - 1))} disabled={view === 0}>◀</button>
              <button onClick={() => setView(Math.min(plies.length, view + 1))} disabled={view >= plies.length}>▶</button>
              <span className="small muted">Your line on the board: {view}/{plies.length}. Green arrow: the engine's move where yours wasn't best.</span>
            </div>
          )}
          <p className="small muted">
            From your game vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""} · {g.date} · {formatTc(g.time_control)}.
            You're {pos.color}, to move. {pos.last_move && <>Their last move: <strong>{pos.last_move.label}</strong>.</>}
          </p>
        </div>

        <aside className="study-side">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>{pos.color === "white" ? "White" : "Black"} to move</h2>
            {!result && <span className="timer">⏱ {mmss(elapsed)}</span>}
          </div>
          <label className="field-block">
            <span>1. Candidate moves (two or three)</span>
            <input className="line-input" value={cands} onChange={(e) => setCands(e.target.value)} disabled={!!result}
              placeholder="e.g. Nxe5, Qh5, d4" />
          </label>
          <label className="field-block">
            <span>2. Your main line, as far as you can see it</span>
            <input className="line-input" value={line} onChange={(e) => setLine(e.target.value)} disabled={!!result}
              placeholder="e.g. Nxe5 dxe5 Qh5 g6 Qxe5" />
          </label>
          <label className="field-block">
            <span>3. Your opponent's best defence to your first move</span>
            <input className="line-input" value={defence} onChange={(e) => setDefence(e.target.value)} disabled={!!result}
              placeholder="e.g. Qe7" />
          </label>
          <fieldset className="opt">
            <legend>4. Evaluation at the end of your line</legend>
            <div className="seg">
              {EVALS.map((e) => (
                <button key={e.id} aria-pressed={evaluation === e.id} disabled={!!result} onClick={() => setEvaluation(e.id)}>{e.label}</button>
              ))}
            </div>
          </fieldset>
          {!result && (
            <button className="primary" disabled={!canGrade} onClick={grade}>{busy ? "The engine is checking your line…" : "Grade my worksheet"}</button>
          )}
          {result && <Graded r={result} />}
          {result && (
            <div className="row">
              <button className="primary" onClick={load} autoFocus>Next position</button>
              <a className="small" href={`#/games/${pos.game_id}`}>Open the game</a>
            </div>
          )}
        </aside>
      </div>
    </section>
  );
}

function Graded({ r }: { r: WorksheetResult }) {
  const c = r.candidates, l = r.line, d = r.defence, e = r.evaluation;
  return (
    <div className="worksheet-result">
      <div className={`banner ${r.score >= 0.75 ? "good" : r.score < 0.4 ? "bad" : ""}`}>
        <strong>Overall {pct(r.score)}</strong>
        <span className="small">Engine's top moves: {r.engine_best.map((m) => `${m.san} (${Math.round(m.win)}%)`).join(", ")}. In the game you played {r.played_in_game}.</span>
      </div>
      <section>
        <h3>Candidates · {pct(c.score)}</h3>
        {c.error && <p className="small bad-ink">{c.error}</p>}
        <p className="small">
          {c.moves.map((m) => `${m.ok ? "✓" : "✗"} ${m.san}${m.loss && m.loss >= 0.5 ? ` (−${Math.round(m.loss)}%)` : ""}`).join("  ·  ") || "None given."}
          {c.has_best ? "  You included the engine's best move." : r.engine_best[0] ? `  The best move, ${r.engine_best[0].san}, wasn't on your list.` : ""}
        </p>
      </section>
      <section>
        <h3>Main line · {pct(l.score)}</h3>
        {l.error && <p className="small bad-ink">{l.error} Everything before it is graded; a move that isn't legal usually means a piece was misplaced in your head.</p>}
        {l.plies.length > 0 && (
          <table className="table compact">
            <tbody>
              {l.plies.map((p, i) => (
                <tr key={i}>
                  <td>{p.mine ? "You" : "Them"}</td>
                  <td><strong>{p.san}</strong></td>
                  <td>{p.ok ? "✓" : "✗"}</td>
                  <td className="small">
                    {p.ok ? (p.best_san && p.best_san !== p.san ? `fine (engine: ${p.best_san})` : "best")
                      : p.mine ? `loses ${Math.round(p.loss ?? 0)}%: ${p.best_san} instead`
                        : `they have better: ${p.best_san}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section>
        <h3>Best defence · {d.na ? "n/a" : pct(d.score)}</h3>
        <p className="small">
          {d.na ? "Your first move ends the game: nothing to defend."
            : d.error ? d.error
              : !d.given ? `You didn't name one. The engine's best defence is ${d.engine ?? "–"}.`
                : d.exact ? `✓ ${d.given} is the engine's best defence.`
                  : d.ok ? `${d.given} is a reasonable defence; the engine's best is ${d.engine}.`
                    : `${d.given} is weaker; the defence to calculate is ${d.engine}.`}
        </p>
      </section>
      <section>
        <h3>Evaluation · {pct(e.score)}</h3>
        <p className="small">
          You said <strong>{e.given ?? "nothing"}</strong>; the engine says <strong>{e.engine}</strong>
          {e.win !== null && ` (${Math.round(e.win)}% for you)`} at the end of {l.plies.length ? "your line" : "the position"}.
        </p>
      </section>
    </div>
  );
}
