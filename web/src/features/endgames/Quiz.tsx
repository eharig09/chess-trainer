import { useCallback, useEffect, useState } from "react";
import { api, type EndgameQuiz, type EndgameQuizResult } from "../../api";
import { PieceBoard, type SquareMark } from "../../components/PieceBoard";
import { goTo } from "./Endgames";
import { useResultFlash } from "../../lib/feedback";
import { InlineLoading } from "../../components/Loading";

/** "Can it be done?" — answer first, then see why (the square / key squares) and prove it on the board. */
export function Quiz({ family }: { family: string }) {
  const [q, setQ] = useState<EndgameQuiz | null>(null);
  const [res, setRes] = useState<EndgameQuizResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [score, setScore] = useState({ n: 0, ok: 0 });
  const flashCls = useResultFlash(res ? res.correct : null);

  const next = useCallback(() => {
    setQ(null); setRes(null); setError(null);
    api.quizNext(family).then(setQ).catch(() => setError("Couldn't set up a position (the tablebase may be busy). Try again."));
  }, [family]);
  useEffect(next, [next]);

  const answer = async (a: string) => {
    if (!q || res || busy) return;
    setBusy(true);
    try {
      const r = await api.quizAnswer(q.id, a);
      setRes(r);
      setScore((s) => ({ n: s.n + 1, ok: s.ok + (r.correct ? 1 : 0) }));
    } finally {
      setBusy(false);
    }
  };

  const marks: Record<string, SquareMark> = {};
  if (res) for (const sq of res.zone) marks[sq] = "zone";
  const pawnSide = q && /p/.test(q.fen.split(" ")[0]) && !/P/.test(q.fen.split(" ")[0]) ? "black" : "white";
  const orientation = q?.family === "qp" ? "white" : q?.family === "square" ? (pawnSide === "white" ? "black" : "white") : pawnSide;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <button className="back-btn" onClick={goTo.shelf}>← Endgames</button>
          <h1>Can it be done?{q ? ` · ${q.title}` : ""}</h1>
          <p className="muted small">Judge the position first, then prove it on the board.
            {score.n > 0 && ` This session: ${score.ok}/${score.n} right.`}</p>
        </div>
      </header>
      {error && <div className="callout">{error} <button className="link" onClick={next}>Try again</button></div>}
      {!q && !error && <InlineLoading label="Setting up a position and checking it with the tablebase…" />}
      {q && (
        <div className="study">
          <div className={`study-board ${flashCls}`}>
            <PieceBoard id={`quiz-${q.id}`} fen={q.fen} orientation={orientation} marks={marks} drawable />
          </div>
          <aside className="study-side">
            <h2 style={{ margin: 0 }}>{q.question}</h2>
            {!res ? (
              <div className="seg wide">
                {q.options.map((o) => <button key={o} disabled={busy} onClick={() => answer(o)}>{o}</button>)}
              </div>
            ) : (
              <div className={`banner ${res.correct ? "good" : "bad"}`}>
                <strong>{res.correct ? `✓ ${res.answer}` : `✗ The answer is: ${res.answer}`}</strong>
                <span>{res.explanation}</span>
                <span className="small muted">Checked with the endgame tablebase (perfect play).</span>
                <div className="row wrap">
                  <button className="primary" onClick={next} autoFocus>Next position</button>
                  <button onClick={() => goTo.study(res.play_id, "train")}>
                    Prove it: {res.task_goal === "win" ? "win it" : "hold the draw"} on the board
                  </button>
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}
