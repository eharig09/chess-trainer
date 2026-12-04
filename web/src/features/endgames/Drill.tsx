// Endgame drill: judge the position (win / draw, can the king hold?), then play it out against perfect defence, on
// the same board. In a test the play-out proves my judgement: I play the side and goal my answer commits me to, and
// only learn whether I was right once it's played (a wrong answer fails on the board). In training the answer and
// its explanation come first, then I play the right side. Every test position counts toward the topic's mastery.
import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type DrillItem, type EndgameQuizResult, type MasteryStatus, type StudyDetail } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow, type SquareMark } from "../../components/PieceBoard";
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
  if (item.side) return item.side;
  const placement = (item.fen ?? "").split(" ")[0];
  const pawnSide = /p/.test(placement) && !/P/.test(placement) ? "black" : "white";
  if (item.family === "qp") return "white";
  if (item.family === "square") return pawnSide === "white" ? "black" : "white";
  if (item.family === "race") return (item.fen ?? "").split(" ")[1] === "w" ? "white" : "black";
  return pawnSide;
}

/** mode "test" counts toward mastery; "train" gives hints and take-backs and records nothing. */
export function Drill({ topic, title, mode = "test" }: { topic: string; title?: string; mode?: "train" | "test" }) {
  const train = mode === "train";
  const [item, setItem] = useState<DrillItem | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [quiz, setQuiz] = useState<EndgameQuizResult | null>(null);
  const [study, setStudy] = useState<StudyDetail | null>(null);
  const [moves, setMoves] = useState<string[]>([]);
  const [log, setLog] = useState<{ san: string; mine: boolean; bad?: boolean; best?: string | null }[]>([]);
  const [statusText, setStatusText] = useState("");
  const [played, setPlayed] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [mastery, setMastery] = useState<MasteryStatus | null>(null);
  const [event, setEvent] = useState<MasteryStatus["event"]>(null);
  const [session, setSession] = useState({ n: 0, clean: 0 });
  const [error, setError] = useState<string | null>(null);
  const [offTrack, setOffTrack] = useState<string | null>(null);      // train: a move that gave the result away
  const [hint, setHint] = useState<{ level: number; from: string; uci: string; san: string; text: string } | null>(null);
  const [readout, setReadout] = useState<string | null>(null);
  const [claim, setClaim] = useState<string | null>(null);          // my answer, while I prove it
  const [review, setReview] = useState(false);                      // after a test: show the position I judged
  const [analysing, setAnalysing] = useState(false);                // after it: the play-out on an analysis board
  const started = useRef(Date.now());
  // the next position, fetched while I work on this one (setting one up can take a few tablebase lookups)
  const ahead = useRef<{ topic: string; next: Promise<DrillItem> } | null>(null);
  const flashCls = useResultFlash(phase === "judged" && quiz ? quiz.correct : phase === "done" ? played && quiz?.correct !== false : null, `${phase}-${item?.id ?? item?.study_id}`);

  const load = useCallback(async () => {
    setPhase("loading"); setQuiz(null); setStudy(null); setMoves([]); setLog([]); setStatusText(""); setPlayed(null); setEvent(null); setError(null);
    setOffTrack(null); setHint(null); setReadout(null); setClaim(null); setReview(false); setAnalysing(false);
    try {
      const pending = ahead.current?.topic === topic ? ahead.current.next : null;
      ahead.current = null;
      const it = (pending && (await pending.catch(() => null))) || (await api.practiceEndgameNext(topic));
      setItem(it);
      // a fetched-ahead position carries the mastery from before my last answer; the answer's own result is newer
      setMastery((m) => (pending && m ? m : it.status));
      const next = api.practiceEndgameNext(topic);
      next.catch(() => {});
      ahead.current = { topic, next };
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
      const r = await api.quizAnswer(item.id, opt, !train);
      const s = await api.endgameStudy(r.play_id);
      setQuiz(r);
      setClaim(opt);
      setStudy(s);
      setPhase(train ? "judged" : "play");
      started.current = Date.now();
    } finally {
      setBusy(false);
    }
  };

  const finish = async (ok: boolean, text: string) => {
    setPlayed(ok);
    setStatusText(text);
    setPhase("done");
    const judged = quiz ? quiz.correct : null;
    if (train) {
      setSession((s) => ({ n: s.n + 1, clean: s.clean + (judged !== false && ok ? 1 : 0) }));
      auto.start(judged !== false && ok ? 3 : 6);
      return;
    }
    const r = await api.practiceEndgameResult(topic, {
      item_id: item?.id ?? item?.study_id ?? null, judged, played: ok, seconds: (Date.now() - started.current) / 1000,
    }).catch(() => null);
    const clean = judged !== false && ok;
    setSession((s) => ({ n: s.n + 1, clean: s.clean + (clean ? 1 : 0) }));
    if (r) { setMastery(r); setEvent(r.event ?? null); }
    // after a miss, stay: the explanation is worth reading and the judged position worth another look
    if (clean && !(r?.event === "mastered" || r?.event === "lost")) auto.start(5);
  };

  const fen = useMemo(() => (study ? fenAfter(study.fen, moves) : item?.fen ?? null), [study, moves, item]);
  const myTurn = !!study && !!fen && fen.split(" ")[1] === (study.color === "white" ? "w" : "b");

  const onMove = async (uci: string) => {
    if (!study || !fen || phase !== "play" || busy || !myTurn || offTrack) return;
    setHint(null);
    const next = [...moves, uci];
    setMoves(next);
    setLog((l) => [...l, { san: sanOf(fen, uci), mine: true }]);
    setBusy(true);
    try {
      const r = await api.endgamePlay(study.id, next, mode);
      if (r.verdict.kind === "mistake") setLog((l) => l.map((x, i) => (i === l.length - 1 ? { ...x, bad: true, best: r.verdict.best_uci } : x)));
      if (r.status === "off_track") { setOffTrack(r.status_text || r.verdict.text); return; }
      setReadout(r.position?.text ?? null);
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

  const takeBack = () => {
    setMoves(moves.slice(0, -1));
    setLog((l) => l.slice(0, -1));
    setOffTrack(null);
  };
  const askHint = async () => {
    if (!study) return;
    if (hint && hint.level === 1) { setHint({ ...hint, level: 2 }); return; }
    const h = await api.endgameHint(study.id, moves).catch(() => null);
    if (h?.best_uci) setHint({ level: 1, from: h.best_uci.slice(0, 2), uci: h.best_uci, san: h.best_san ?? "", text: h.text ?? "" });
  };

  const marks: Record<string, SquareMark> = {};
  if (quiz && (phase === "judged" || review)) {
    for (const sq of quiz.zone) marks[sq] = "zone";
    for (const [sq, m] of Object.entries(quiz.marks ?? {})) marks[sq] = m;
  }
  if (hint && phase === "play") marks[hint.from] = "pick";
  const hintArrows: BoardArrow[] = hint && hint.level >= 2 && phase === "play" ? [{ from: hint.uci.slice(0, 2), to: hint.uci.slice(2, 4), kind: "info" }] : [];
  const orientation = study ? study.color : item ? judgeOrientation(item) : "white";
  const lastMove = moves.length ? moves[moves.length - 1] : null;
  const name = title ?? item?.title ?? "Endgame drill";

  const header = (
    <header className="page-head compact">
      <div>
        <button className="back-btn" onClick={goTo.shelf}>← Endgames</button>
        <h1>{name}</h1>
        <p className="small muted">{train ? <><strong>Training:</strong> hints and take-backs, nothing recorded.{" "}
          <a href={`#/endgames/drill/${topic}`}>Switch to the test</a>.</> : <>Judge it, then prove it against perfect defence; this counts toward mastery.{" "}
          <a href={`#/endgames/drill/${topic}?mode=train`}>Train with hints</a> · <a href={`#/endgames/learn/${topic}`}>Lesson</a>.</>}
          {session.n > 0 && ` This session: ${session.clean} of ${session.n} clean.`}</p>
      </div>
      {mastery && <div className="drill-mastery">{train && <span className="badge">Training: not counted</span>}<MasteryBar s={mastery} /></div>}
    </header>
  );

  if (analysing && study && phase === "done") {
    // the play-out as the main line, opened where it first went wrong; the coach's better move there beside it
    const slip = log.findIndex((x) => x.mine && x.bad);
    const extra = slip >= 0 && log[slip].best && log[slip].best !== moves[slip] ? [[...moves.slice(0, slip), log[slip].best!]] : [];
    return (
      <section className="page wide drill">
        {header}
        <AnalysisBoard id={`eg-${topic}-${study.id}`} startFen={study.fen} base={moves} extra={extra} orientation={study.color}
          startAt={slip >= 0 ? slip : 0} startTab="engine" onClose={() => setAnalysing(false)}>
          <div className={`banner ${played && quiz?.correct !== false ? "good" : "bad"}`}>
            <strong>{played ? "✓ " : "✗ "}{statusText || (played ? "Done" : "Not this time")}</strong>
            {quiz && <span className="small">{quiz.answer}: {quiz.explanation}</span>}
          </div>
          <p className="small muted">Main line: your play-out{slip >= 0 ? ", opened at the move that gave it away" : ""}.
            {extra.length > 0 && ` The coach's move there (${sanOf(fenAfter(study.fen, moves.slice(0, slip)), log[slip].best!)}) is in the tree too.`}
            {" "}Drag pieces for either side to try other lines.</p>
          <div className="row"><button className="primary" onClick={load}>Next position</button></div>
        </AnalysisBoard>
      </section>
    );
  }

  return (
    <section className="page wide drill">
      {header}

      {phase === "error" && <div className="callout">{error} <button className="link" onClick={load}>Try again</button></div>}
      {phase === "loading" && <InlineLoading label="Setting up a position and checking it with the tablebase…" />}

      {fen && phase !== "loading" && phase !== "error" && (
        <div className="study">
          <div className={`study-board ${flashCls}`}>
            <PieceBoard id={`drill-${topic}`} fen={phase === "judge" || phase === "judged" || review ? item!.fen! : fen} orientation={orientation}
              marks={marks} arrows={hintArrows} lastMove={(phase === "play" || phase === "done") && !review ? lastMove : null} drawable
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
                  : study.goal === "mate" ? "The defence is perfect: no stalemates." : train ? "Perfect defence; a move that gives the result away can be taken back."
                  : "Perfect defence: one move that throws the result away ends the attempt."}
                  {quiz && train ? ` You judged it ${quiz.correct ? "right" : "wrong"}.` : ""}</p>
                {claim && !train && phase === "play" && (
                  <p className="small"><strong>You said: {claim}.</strong> Prove it on the board; you'll see whether you were right afterwards.</p>
                )}
                {log.length > 0 && (
                  <ol className="drill-log">
                    {log.map((x, i) => <li key={i} className={`${x.mine ? "mine" : "theirs"}${x.bad ? " bad" : ""}`}>{x.san}</li>)}
                  </ol>
                )}
                {train && readout && phase === "play" && !offTrack && <p className="small readout">Position: {readout}</p>}
                {offTrack && (
                  <div className="banner bad">
                    <strong>✗ That gives it away</strong>
                    <span className="small">{offTrack}</span>
                    <div className="row"><button className="primary" onClick={takeBack} autoFocus>Take it back</button></div>
                  </div>
                )}
                {hint && phase === "play" && !offTrack && (
                  <p className="hint small">{hint.level === 1 ? `Move the piece on ${hint.from}.` : `Play ${hint.san}.`}{hint.text ? ` With best play: ${hint.text}.` : ""}
                    {hint.level === 1 && <> <button className="link small" onClick={askHint}>Show the move</button></>}</p>
                )}
                {phase === "play" && !offTrack && (
                  <div className="row">
                    {busy ? <InlineLoading label="Opponent thinking…" /> : <span className="small muted">{myTurn ? "Your move." : ""}</span>}
                    {train && myTurn && !busy && <button className="small-btn" onClick={askHint}>Hint</button>}
                    <button className="link small" disabled={busy} onClick={() => finish(false, "You stopped this one.")}>Give up</button>
                  </div>
                )}
              </>
            )}

            {phase === "done" && (
              <div className={`banner ${played && quiz?.correct !== false ? "good" : "bad"}`}>
                <strong>{!quiz ? (played ? "✓ Clean" : "✗ Not this time")
                  : train ? (played ? (quiz.correct ? "✓ Clean" : "✓ Played well, but the judgement was wrong") : "✗ Not this time")
                  : quiz.correct ? (played ? `✓ Right: ${quiz.answer}, and proved on the board` : `✓ Right (${quiz.answer}), but the play-out slipped`)
                  : `✗ It's ${quiz.answer}, not ${claim}`}</strong>
                <span className="small">{statusText}</span>
                {quiz && !train && <span className="small">{quiz.explanation}</span>}
                {quiz && !train && (
                  <button className="link small" onClick={() => { auto.stop(); setReview((v) => !v); }}>
                    {review ? "Back to the final position" : "See the position you judged"}
                  </button>
                )}
                {event === "mastered" && <span className="mastered-note">🎯 Topic mastered: 8 clean out of the last 10. It comes back for a short review in a week.</span>}
                {event === "kept" && <span className="small good-ink">Review passed: still mastered.</span>}
                {event === "lost" && <span className="small bad-ink">Review missed: back to practising until it's 8 of 10 again.</span>}
                {study && moves.length > 0 && (
                  <button className="small-btn" onClick={() => { auto.stop(); setAnalysing(true); }}>Analyse with the engine</button>
                )}
                <AutoNextBar auto={auto} onNext={load} label="Next position" />
              </div>
            )}
          </aside>
        </div>
      )}
    </section>
  );
}
