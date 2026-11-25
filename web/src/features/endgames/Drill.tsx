// Endgame drill: judge the position (win / draw, can the king catch it?), then play it out against perfect
// defence, on the same board. Every position counts toward the topic's mastery; the next one comes by itself.
import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type DrillItem, type EndgameQuizResult, type MasteryStatus, type StudyDetail } from "../../api";
import { PieceBoard, type SquareMark } from "../../components/PieceBoard";
import { AutoNextBar, MasteryBar, useAutoNext } from "../../components/Mastery";
import { InlineLoading } from "../../components/Loading";
import { useResultFlash } from "../../lib/feedback";
import { goalText, goTo } from "./Endgames";

type Phase = "loading" | "judge" | "judged" | "play" | "done" | "error";

const fenAfter = (fen: string, moves: string[]) => {
  const g = new Chess(fen);
  for (const u of moves) g.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
  return g.fen();
};
const sanOf = (fen: string, uci: string) => {
  try { return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san; } catch { return uci; }
};

/** The side the question is about (the square: the king that has to catch the pawn; otherwise the pawn's side). */
function judgeOrientation(item: DrillItem): "white" | "black" {
  const placement = (item.fen ?? "").split(" ")[0];
  const pawnSide = /p/.test(placement) && !/P/.test(placement) ? "black" : "white";
  if (item.family === "qp") return "white";
  if (item.family === "square") return pawnSide === "white" ? "black" : "white";
  if (item.family === "race") return (item.fen ?? "").split(" ")[1] === "w" ? "white" : "black";
  return pawnSide;
}

export function Drill({ topic, title }: { topic: string; title?: string }) {
  const [item, setItem] = useState<DrillItem | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [quiz, setQuiz] = useState<EndgameQuizResult | null>(null);
  const [study, setStudy] = useState<StudyDetail | null>(null);
  const [moves, setMoves] = useState<string[]>([]);
  const [log, setLog] = useState<{ san: string; mine: boolean; bad?: boolean }[]>([]);
  const [statusText, setStatusText] = useState("");
  const [played, setPlayed] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [mastery, setMastery] = useState<MasteryStatus | null>(null);
  const [event, setEvent] = useState<MasteryStatus["event"]>(null);
  const [session, setSession] = useState({ n: 0, clean: 0 });
  const [error, setError] = useState<string | null>(null);
  const started = useRef(Date.now());
  const flashCls = useResultFlash(phase === "judged" && quiz ? quiz.correct : phase === "done" ? played : null, `${phase}-${item?.id ?? item?.study_id}`);

  const load = useCallback(async () => {
    setPhase("loading"); setQuiz(null); setStudy(null); setMoves([]); setLog([]); setStatusText(""); setPlayed(null); setEvent(null); setError(null);
    try {
      const it = await api.practiceEndgameNext(topic);
      setItem(it);
      setMastery(it.status);
      started.current = Date.now();
      if (it.kind === "judge") setPhase("judge");
      else { setStudy(await api.endgameStudy(it.study_id!)); setPhase("play"); }
    } catch {
      setError("Couldn't set up a checked position (the tablebase may be busy).");
      setPhase("error");
    }
  }, [topic]);
  useEffect(() => { load(); }, [load]);
  const auto = useAutoNext(load);

  const answer = async (opt: string) => {
    if (!item?.id || phase !== "judge" || busy) return;
    setBusy(true);
    try {
      const r = await api.quizAnswer(item.id, opt);
      setQuiz(r);
      setPhase("judged");
      setStudy(await api.endgameStudy(r.play_id));
    } finally {
      setBusy(false);
    }
  };

  const finish = async (ok: boolean, text: string) => {
    setPlayed(ok);
    setStatusText(text);
    setPhase("done");
    const judged = quiz ? quiz.correct : null;
    const r = await api.practiceEndgameResult(topic, {
      item_id: item?.id ?? item?.study_id ?? null, judged, played: ok, seconds: (Date.now() - started.current) / 1000,
    }).catch(() => null);
    const clean = judged !== false && ok;
    setSession((s) => ({ n: s.n + 1, clean: s.clean + (clean ? 1 : 0) }));
    if (r) { setMastery(r); setEvent(r.event ?? null); }
    if (!(r?.event === "mastered" || r?.event === "lost")) auto.start(clean ? 3 : 6);
  };

  const fen = useMemo(() => (study ? fenAfter(study.fen, moves) : item?.fen ?? null), [study, moves, item]);
  const myTurn = !!study && !!fen && fen.split(" ")[1] === (study.color === "white" ? "w" : "b");

  const onMove = async (uci: string) => {
    if (!study || !fen || phase !== "play" || busy || !myTurn) return;
    const next = [...moves, uci];
    setMoves(next);
    setLog((l) => [...l, { san: sanOf(fen, uci), mine: true }]);
    setBusy(true);
    try {
      const r = await api.endgamePlay(study.id, next, "test");
      if (r.verdict.kind === "mistake") setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, bad: true } : x)));
      if (r.reply) {
        setMoves([...next, r.reply.uci]);
        setLog((l) => [...l, { san: r.reply!.san, mine: false }]);
      }
      if (r.status === "success") await finish(true, r.status_text);
      else if (r.status === "failed") await finish(false, r.status_text);
    } catch {
      setMoves(moves);
      setLog((l) => l.slice(0, -1));
      setStatusText("The coach couldn't be reached. Is the API server running?");
    } finally {
      setBusy(false);
    }
  };

  const marks: Record<string, SquareMark> = {};
  if (quiz && (phase === "judged")) for (const sq of quiz.zone) marks[sq] = "zone";
  const orientation = study ? study.color : item ? judgeOrientation(item) : "white";
  const lastMove = moves.length ? moves[moves.length - 1] : null;
  const name = title ?? item?.title ?? "Endgame drill";

  return (
    <section className="page wide drill">
      <header className="page-head compact">
        <div>
          <button className="back-btn" onClick={goTo.shelf}>← Endgames</button>
          <h1>{name}</h1>
          <p className="small muted">Judge it, then prove it against perfect defence. Positions are checked with the tablebase.
            {session.n > 0 && ` This session: ${session.clean} of ${session.n} clean.`}</p>
        </div>
        {mastery && <div className="drill-mastery"><MasteryBar s={mastery} /></div>}
      </header>

      {phase === "error" && <div className="callout">{error} <button className="link" onClick={load}>Try again</button></div>}
      {phase === "loading" && <InlineLoading label="Setting up a position and checking it with the tablebase…" />}

      {fen && phase !== "loading" && phase !== "error" && (
        <div className="study">
          <div className={`study-board ${flashCls}`}>
            <PieceBoard id={`drill-${topic}`} fen={phase === "judge" || phase === "judged" ? item!.fen! : fen} orientation={orientation}
              marks={marks} lastMove={phase === "play" || phase === "done" ? lastMove : null} drawable
              onMove={phase === "play" && myTurn && !busy ? onMove : undefined} movableColor={study?.color} askPromotion />
          </div>
          <aside className="study-side">
            <ol className="drill-steps" aria-label="Steps">
              {item?.kind === "judge" && <li className={phase === "judge" ? "on" : "done"}>1 · Judge</li>}
              <li className={phase === "play" ? "on" : phase === "done" ? "done" : ""}>{item?.kind === "judge" ? "2 · " : ""}Play it out</li>
            </ol>

            {phase === "judge" && item && (
              <>
                <h2>{item.question}</h2>
                <div className="seg wide">
                  {item.options!.map((o) => <button key={o} disabled={busy} onClick={() => answer(o)}>{o}</button>)}
                </div>
              </>
            )}

            {phase === "judged" && quiz && (
              <div className={`banner ${quiz.correct ? "good" : "bad"}`}>
                <strong>{quiz.correct ? `✓ ${quiz.answer}` : `✗ It's: ${quiz.answer}`}</strong>
                <span className="small">{quiz.explanation}</span>
                <button className="primary" onClick={() => setPhase("play")} autoFocus disabled={!study}>
                  Now prove it: {quiz.task_goal === "win" ? "win it" : "hold the draw"} ▶
                </button>
              </div>
            )}

            {(phase === "play" || phase === "done") && study && (
              <>
                <h2>{goalText(study, study.goal === "mate" ? study.max_moves : undefined)}</h2>
                <p className="small muted">{study.goal === "draw" ? `Hold for ${study.hold_moves} moves, or until a draw is certain.`
                  : study.goal === "mate" ? "The defence is perfect: no stalemates." : "Perfect defence: one move that throws the result away ends the attempt."}
                  {quiz ? ` You judged it ${quiz.correct ? "right" : "wrong"}.` : ""}</p>
                {log.length > 0 && (
                  <ol className="drill-log">
                    {log.map((x, i) => <li key={i} className={`${x.mine ? "mine" : "theirs"}${x.bad ? " bad" : ""}`}>{x.san}</li>)}
                  </ol>
                )}
                {phase === "play" && (
                  <div className="row">
                    {busy ? <InlineLoading label="Opponent thinking…" /> : <span className="small muted">{myTurn ? "Your move." : ""}</span>}
                    <button className="link small" disabled={busy} onClick={() => finish(false, "You stopped this one.")}>Give up</button>
                  </div>
                )}
              </>
            )}

            {phase === "done" && (
              <div className={`banner ${played ? "good" : "bad"}`}>
                <strong>{played ? (quiz && !quiz.correct ? "✓ Played well, but the judgement was wrong" : "✓ Clean") : "✗ Not this time"}</strong>
                <span className="small">{statusText}</span>
                {event === "mastered" && <span className="mastered-note">🎯 Topic mastered: 8 clean out of the last 10. It comes back for a short review in a week.</span>}
                {event === "kept" && <span className="small good-ink">Review passed: still mastered.</span>}
                {event === "lost" && <span className="small bad-ink">Review missed: back to practising until it's 8 of 10 again.</span>}
                <AutoNextBar auto={auto} onNext={load} label="Next position" />
              </div>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}
