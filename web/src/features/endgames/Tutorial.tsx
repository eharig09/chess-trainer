// Endgame tutorial: a short lesson per topic, step by step. Explanations show the idea on the board (the square,
// key squares, the corner); "Your move" steps ask for the key move; demonstrations play the plan through.
// Every position and accepted move was checked with the tablebase when the lesson was built.
import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Tutorial as TutorialData, type TutorialStep } from "../../api";
import { PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
import { PageLoading } from "../../components/Loading";
import { useResultFlash } from "../../lib/feedback";
import { goTo } from "./Endgames";

const apply = (fen: string, uci: string) => {
  const g = new Chess(fen);
  g.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
  return g.fen();
};
const sanOf = (fen: string, uci: string) => {
  try { return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san; } catch { return uci; }
};
const side = (fen: string) => (fen.split(" ")[1] === "w" ? "White" : "Black");
const claimText = (st: TutorialStep) => !st.claim ? null
  : `${side(st.fen)} to move: ${st.claim === "win" ? "winning" : st.claim === "draw" ? "a draw" : "losing"}`;

export function Tutorial({ topic }: { topic: string }) {
  const [t, setT] = useState<TutorialData | null>(null);
  const [error, setError] = useState(false);
  const [i, setI] = useState(0);
  useEffect(() => { api.practiceTutorial(topic).then(setT).catch(() => setError(true)); }, [topic]);

  const last = t ? i >= t.steps.length : false;
  useEffect(() => { if (t && last && !t.done) api.practiceTutorialDone(topic).then(() => setT({ ...t, done: true })).catch(() => {}); }, [last]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea") || !t) return;
      if (e.key === "ArrowRight") setI((x) => Math.min(t.steps.length, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [t]);

  if (error) return <section className="page"><p className="callout">Couldn't load the tutorial.</p></section>;
  if (!t) return <PageLoading label="Loading the lesson…" board />;

  return (
    <section className="page wide tutorial">
      <header className="page-head compact">
        <div>
          <button className="back-btn" onClick={goTo.shelf}>← Endgames</button>
          <p className="eyebrow">Learn · {t.title}</p>
          <h1>{last ? "Lesson complete" : t.steps[i].title}</h1>
        </div>
        <div className="tut-progress" aria-label={`Step ${Math.min(i + 1, t.steps.length)} of ${t.steps.length}`}>
          {t.steps.map((s, k) => (
            <button key={k} className={`dot${k === i ? " on" : k < i ? " done" : ""}`} title={s.title} onClick={() => setI(k)} aria-label={`Step ${k + 1}: ${s.title}`} />
          ))}
          <button className={`dot finish${last ? " on" : ""}`} title="The end of the lesson" onClick={() => setI(t.steps.length)} aria-label="Go to the end of the lesson" />
        </div>
      </header>
      {last ? (
        <div className="card tut-finish">
          <h2>✓ {t.title}: lesson done</h2>
          <p>Now make it stick. <strong>Train</strong> with hints and take-backs until it feels easy, then <strong>Test</strong> yourself:
            every test position counts toward mastery (8 clean out of the last 10).</p>
          <div className="row">
            <a className="button" href={`#/endgames/drill/${topic}?mode=train`}>Train with hints</a>
            <a className="button primary" href={`#/endgames/drill/${topic}`}>Test: counts toward mastery</a>
            <button className="link" onClick={() => setI(0)}>Go through it again</button>
          </div>
        </div>
      ) : (
        <Step key={`${topic}-${i}`} st={t.steps[i]} n={i} total={t.steps.length} onPrev={() => setI(Math.max(0, i - 1))} onNext={() => setI(i + 1)} />
      )}
    </section>
  );
}

function Step({ st, n, total, onPrev, onNext }: { st: TutorialStep; n: number; total: number; onPrev: () => void; onNext: () => void }) {
  const [fen, setFen] = useState(st.fen);
  const [lastMove, setLastMove] = useState<string | null>(null);
  const [result, setResult] = useState<{ ok: boolean; text: string; uci: string } | null>(null);
  const [shown, setShown] = useState(false);
  const [lineAt, setLineAt] = useState(0);
  const timers = useRef<number[]>([]);
  const flashCls = useResultFlash(result ? result.ok : null);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);

  const marks = useMemo(() => {
    const m: Record<string, SquareMark> = {};
    if (!result && !lineAt) for (const [k, sqs] of Object.entries(st.marks ?? {})) for (const sq of sqs ?? []) m[sq] = k as SquareMark;
    return m;
  }, [st, result, lineAt]);

  const task = st.task;
  const onMove = task && !result ? (uci: string) => {
    const ok = task.accept.includes(uci) || task.accept.some((a) => a.slice(0, 4) === uci.slice(0, 4) && a.length === 5 && uci.length === 4);
    setFen(apply(st.fen, uci));
    setLastMove(uci);
    const played = sanOf(st.fen, uci);
    if (ok) setResult({ ok: true, uci, text: uci === task.move ? task.right : `${played} works too. The textbook move is ${task.san}: ${task.right}` });
    else setResult({ ok: false, uci, text: task.mate ? `${played} isn't mate.` : `${played} gives the result away: the position is no longer ${st.claim === "win" ? "won" : "held"}.` });
  } : undefined;

  const retry = () => { setFen(st.fen); setLastMove(null); setResult(null); setShown(false); };
  const showMe = () => {
    if (!task) return;
    setFen(apply(st.fen, task.move)); setLastMove(task.move); setShown(true);
    setResult({ ok: true, uci: task.move, text: `${task.san}: ${task.right}` });
  };
  const play = useCallback(() => {
    if (!st.line) return;
    timers.current.forEach(clearTimeout);
    timers.current = [];
    let f = st.fen;
    setFen(f); setLastMove(null); setLineAt(0);
    st.line.forEach((u, k) => {
      timers.current.push(window.setTimeout(() => { f = apply(f, u); setFen(f); setLastMove(u); setLineAt(k + 1); }, 850 * (k + 1)));
    });
  }, [st]);
  const stepLine = (to: number) => {
    if (!st.line) return;
    timers.current.forEach(clearTimeout);
    let f = st.fen;
    for (const u of st.line.slice(0, to)) f = apply(f, u);
    setFen(f); setLastMove(to ? st.line[to - 1] : null); setLineAt(to);
  };

  const arrows: BoardArrow[] = [];
  if (result && !result.ok && task) arrows.push({ from: result.uci.slice(0, 2), to: result.uci.slice(2, 4), kind: "bad" });
  const canNext = !task || (result?.ok ?? false);
  const claim = claimText(st);
  const mover = st.fen.split(" ")[1] === "w" ? "white" : "black";

  return (
    <div className="study">
      <div className={`study-board ${flashCls}`}>
        <PieceBoard id={`tut-${n}`} fen={fen} orientation={st.orientation} marks={marks} arrows={arrows} lastMove={lastMove}
          movableColor={mover} askPromotion onMove={onMove} drawable />
      </div>
      <aside className="study-side">
        <p className="small muted">Step {n + 1} of {total}{claim ? ` · ${claim}` : ""}{claim && <span title="Checked with the endgame tablebase (perfect play)"> ✓</span>}</p>
        <p className="tut-text">{st.text}</p>
        {task && !result && <p className="tut-task">{task.mate ? "Your move: mate in one." : "Your move: play it on the board."}</p>}
        {result && (
          <div className={`banner ${result.ok ? "good" : "bad"}`}>
            <strong>{result.ok ? (shown ? "Here it is" : "✓ Right") : "✗ Not that"}</strong>
            <span>{result.text}</span>
            {!result.ok && (
              <div className="row">
                <button onClick={retry} autoFocus>Try again</button>
                <button className="link" onClick={showMe}>Show me</button>
              </div>
            )}
          </div>
        )}
        {task && !result && <button className="link small" onClick={showMe}>Show me</button>}
        {st.line && st.line_san && (
          <div className="tut-line">
            <div className="row">
              <button className="small-btn" onClick={play}>▶ Play it through</button>
              <button className="small-btn" disabled={lineAt === 0} onClick={() => stepLine(lineAt - 1)}>‹</button>
              <button className="small-btn" disabled={lineAt >= st.line.length} onClick={() => stepLine(lineAt + 1)}>›</button>
            </div>
            <p className="small tut-line-moves">
              {st.line_san.map((s, k) => <span key={k} className={k < lineAt ? "played" : ""}>{s} </span>)}
            </p>
          </div>
        )}
        <div className="row tut-nav">
          <button onClick={onPrev} disabled={n === 0}>← Back</button>
          <button className="primary" onClick={onNext} disabled={!canNext}>{n + 1 === total ? "Finish" : "Next →"}</button>
        </div>
      </aside>
    </div>
  );
}
