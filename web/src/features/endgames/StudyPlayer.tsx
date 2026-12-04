import { Chess } from "chess.js";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type PlayResult, type StudyDetail, type Verdict } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { moveLabel, PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { goalText, goTo } from "./Endgames";
import { useResultFlash } from "../../lib/feedback";
import { PageLoading } from "../../components/Loading";

type Mode = "train" | "test";
type Status = PlayResult["status"];

interface LogEntry {
  uci: string;
  san: string;
  mine: boolean;
  verdict?: Verdict;
}

const VERDICT_LABEL: Record<Verdict["kind"], { icon: string; label: string; cls: string }> = {
  best: { icon: "★", label: "Best", cls: "v-best" },
  good: { icon: "✓", label: "Good", cls: "v-good" },
  inaccuracy: { icon: "?!", label: "Inaccuracy", cls: "v-inacc" },
  mistake: { icon: "✗", label: "Mistake", cls: "v-mistake" },
};

function fenAfter(start: string, moves: string[]): string {
  const g = new Chess(start);
  for (const u of moves) g.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
  return g.fen();
}

function sanOf(fen: string, uci: string): string {
  const g = new Chess(fen);
  return g.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san;
}

export function StudyPlayer({ studyId, mode }: { studyId: string; mode: Mode }) {
  const [study, setStudy] = useState<StudyDetail | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [moves, setMoves] = useState<string[]>([]);
  const [log, setLog] = useState<LogEntry[]>([]);
  const [status, setStatus] = useState<Status>("ongoing");
  const [statusText, setStatusText] = useState("");
  const [position, setPosition] = useState<PlayResult["position"]>(null);
  const [busy, setBusy] = useState(false);
  const [hintLevel, setHintLevel] = useState(0);
  const [hintArrow, setHintArrow] = useState<BoardArrow | null>(null);
  const [hintText, setHintText] = useState<string | null>(null);
  const [counts, setCounts] = useState({ hints: 0, mistakes: 0 });
  const [review, setReview] = useState<string | null>(null);
  const [solStep, setSolStep] = useState<number | null>(null);
  const [netError, setNetError] = useState<string | null>(null);
  const [analysing, setAnalysing] = useState(false);
  const flashCls = useResultFlash(status === "success" ? true : status === "failed" ? false : null);
  const recorded = useRef(false);

  useEffect(() => {
    api.endgameStudy(studyId).then((s) => {
      // classic studies the endgame path now teaches open the path topic instead
      if (s.retired_to) { window.location.replace(`#/endgames/drill/${s.retired_to}${mode === "train" ? "?mode=train" : ""}`); return; }
      setStudy(s);
    }).catch(() => setLoadError(true));
  }, [studyId, mode]);

  const fen = useMemo(() => (study ? fenAfter(study.fen, moves) : null), [study, moves]);
  if (loadError) return <section className="page"><p className="callout">Study not found.</p></section>;
  if (!study || !fen) return <PageLoading label="Loading…" board />;

  // move numbers continue from the position's own move number (positions from my games start mid-game)
  const startPly = 2 * (Math.max(1, Number(study.fen.split(" ")[5]) || 1) - 1) + (study.fen.split(" ")[1] === "w" ? 1 : 2);
  const myTurn = fen.split(" ")[1] === (study.color === "white" ? "w" : "b");
  const myMoves = Math.ceil(moves.length / 2);
  const finished = status === "success" || status === "failed";
  const inSolution = solStep !== null && !!study.solution_moves;

  const record = (result: "success" | "failed" | "abandoned", mm: number, c = counts) => {
    if (recorded.current) return;
    recorded.current = true;
    api.endgameAttempt({ study_id: study.id, mode, result, my_moves: mm, hints: c.hints, mistakes: c.mistakes })
      .then((r) => r.review && setReview(r.review.streak
        ? `Passed ${r.review.streak} time${r.review.streak > 1 ? "s" : ""} in a row. Next test: ${r.review.due}.`
        : `Next test: ${r.review.due}.`))
      .catch(() => {});
  };

  const onMove = (uci: string) => {
    if (busy || status !== "ongoing" || !myTurn || inSolution) return;
    const next = [...moves, uci];
    const mine: LogEntry = { uci, san: sanOf(fen, uci), mine: true };
    setMoves(next);
    setLog((l) => [...l, mine]);
    setBusy(true);
    setHintArrow(null);
    setHintText(null);
    setNetError(null);
    api.endgamePlay(study.id, next, mode)
      .then((r) => {
        const c = { ...counts, mistakes: counts.mistakes + (r.verdict.kind === "mistake" ? 1 : 0) };
        setCounts(c);
        setLog((l) => {
          const out = [...l];
          out[out.length - 1] = { ...mine, verdict: r.verdict };
          if (r.reply) out.push({ uci: r.reply.uci, san: r.reply.san, mine: false });
          return out;
        });
        if (r.reply) setMoves([...next, r.reply.uci]);
        setStatus(r.status);
        setStatusText(r.status_text);
        setPosition(r.position);
        if (r.status === "success" || r.status === "failed") record(r.status, r.my_moves, c);
      })
      .catch(() => {
        setMoves(moves);
        setLog((l) => l.slice(0, -1));
        setNetError("The coach couldn't be reached. Is the API server running?");
      })
      .finally(() => setBusy(false));
  };

  const takeBack = (showBest = false) => {
    if (busy || moves.length === 0) return;
    const lastVerdict = [...log].reverse().find((e) => e.mine)?.verdict;
    // off track: only my move is on the board; otherwise remove the reply too (if there was one)
    const n = status === "off_track" || !myTurn ? 1 : Math.min(2, moves.length);
    recorded.current = false;   // a new finish after taking back counts as a new attempt
    setMoves(moves.slice(0, -n));
    setLog(log.slice(0, -n));
    setStatus("ongoing");
    setStatusText("");
    setPosition(null);
    if (showBest && lastVerdict?.best_uci) {
      setHintArrow({ from: lastVerdict.best_uci.slice(0, 2), to: lastVerdict.best_uci.slice(2, 4), kind: "good" });
      setHintText(`Best here: ${lastVerdict.best_san}`);
      setCounts((c) => ({ ...c, hints: c.hints + 1 }));
    }
  };

  const restart = () => {
    if (!recorded.current && moves.length && !finished) record("abandoned", myMoves);
    recorded.current = false;
    setMoves([]); setLog([]); setStatus("ongoing"); setStatusText(""); setPosition(null);
    setHintLevel(0); setHintArrow(null); setHintText(null); setCounts({ hints: 0, mistakes: 0 });
    setReview(null); setSolStep(null); setAnalysing(false);
  };

  const hint = () => {
    if (busy || !myTurn || status !== "ongoing") return;
    setCounts((c) => ({ ...c, hints: c.hints + 1 }));
    if (hintLevel < study.hints.length) {
      setHintText(study.hints[hintLevel]);
      setHintLevel(hintLevel + 1);
      return;
    }
    setBusy(true);
    api.endgameHint(study.id, moves)
      .then((h) => {
        if (h.best_uci) {
          setHintArrow({ from: h.best_uci.slice(0, 2), to: h.best_uci.slice(2, 4), kind: "info" });
          setHintText(`The coach suggests ${h.best_san}${h.text ? ` (${h.text})` : ""}.` +
            (h.n_good && h.n_good > 1 ? ` ${h.n_good - 1} other move${h.n_good > 2 ? "s" : ""} also keep the result.` : ""));
        }
      })
      .finally(() => setBusy(false));
  };

  const giveUp = () => {
    setStatus("failed");
    setStatusText("You gave up. Try it in Train mode with the coach.");
    record("failed", myMoves);
  };

  // Solution walkthrough (train mode, classic studies)
  const solFen = inSolution ? fenAfter(study.fen, study.solution_moves!.slice(0, solStep!).map((m) => m.uci)) : null;
  const solNote = inSolution && solStep! > 0 ? study.solution_notes[String(solStep! - 1)] : null;

  const limitText = study.goal === "draw"
    ? `Hold for ${study.hold_moves} moves · ${myMoves} played`
    : `${myMoves} of ${study.max_moves} moves`;
  const lastMove = inSolution ? (solStep! > 0 ? study.solution_moves![solStep! - 1].uci : null) : moves[moves.length - 1] ?? null;
  // after it: the play-out on an analysis board, opened at my first mistake with the coach's move there beside it
  const slip = log.findIndex((e) => e.mine && e.verdict?.kind === "mistake");
  const slipBest = slip >= 0 ? log[slip].verdict?.best_uci ?? null : null;
  const anExtra = slipBest && slipBest !== moves[slip] ? [[...moves.slice(0, slip), slipBest]] : [];

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          {study.id.startsWith("conv-")
            ? <a className="back" href="#/convert">← Winning positions</a>
            : <button className="back-btn" onClick={goTo.shelf}>← Endgames</button>}
          <h1>{study.title}</h1>
          <p className="muted">{goalText(study, study.goal === "mate" ? study.max_moves : undefined)}{study.source ? ` · ${study.source}` : ""}</p>
        </div>
        <div className="row wrap" style={{ justifyContent: "flex-end" }}>
        {study.variant_family && <VariantButton studyId={study.id} mode={mode} />}
        <div className="tabs" role="tablist" aria-label="Mode">
          <button role="tab" aria-selected={mode === "train"} onClick={() => goTo.study(study.id, "train")}>Train with coach</button>
          <button role="tab" aria-selected={mode === "test"} onClick={() => goTo.study(study.id, "test")}>Test myself</button>
        </div>
        </div>
      </header>

      {analysing && finished ? (
        <AnalysisBoard id={`study-an-${study.id}`} startFen={study.fen} base={moves} extra={anExtra} orientation={study.color}
          startAt={slip >= 0 ? slip : 0} startTab="engine" onClose={() => setAnalysing(false)}>
          <div className={`banner ${status === "success" ? "good" : "bad"}`}>
            <strong>{status === "success" ? "✓ " : "✗ "}{statusText}</strong>
          </div>
          <p className="small muted">Main line: your play-out{slip >= 0 ? `, opened at your first mistake (${log[slip].san})` : ""}.
            {anExtra.length > 0 && ` The coach's move there (${log[slip].verdict!.best_san}) is in the tree too.`}
            {" "}Drag pieces for either side to try other lines.</p>
          <div className="row"><button className="primary" onClick={restart}>{status === "success" ? "Again" : "Try again"}</button></div>
        </AnalysisBoard>
      ) : (
      <div className="study">
        <div className={`study-board ${flashCls}`}>
          <PieceBoard drawable
            id={`study-${study.id}`}
            fen={solFen ?? fen}
            orientation={study.color}
            movableColor={study.color}
            askPromotion
            lastMove={lastMove}
            arrows={hintArrow && !inSolution ? [hintArrow] : []}
            onMove={!inSolution && status === "ongoing" && myTurn && !busy ? onMove : undefined}
          />
          <div className="row spread small muted">
            <span>{busy ? "Coach is thinking…" : status === "ongoing" ? (myTurn ? "Your move" : "…") : ""}</span>
            <span>{limitText}</span>
          </div>
        </div>

        <aside className="study-side">
          <p>{study.summary}</p>

          {status === "off_track" && (
            <div className="banner bad" role="alert">
              <strong>✗ {statusText}</strong>
              <div className="row">
                <button className="primary" onClick={() => takeBack(false)}>Take back</button>
                <button onClick={() => takeBack(true)}>Take back and show the best move</button>
              </div>
            </div>
          )}
          {finished && (
            <div className={`banner ${status === "success" ? "good" : "bad"}`} role="status">
              <strong>{status === "success" ? "✓ " : "✗ "}{statusText}</strong>
              {review && <span className="small">{review}</span>}
              <div className="row">
                <button className="primary" onClick={restart}>{status === "success" ? "Again" : "Try again"}</button>
                {mode === "train" && status === "failed" && <button onClick={() => takeBack(false)}>Take back</button>}
                {mode === "train" && status === "success" && (
                  <button onClick={() => goTo.study(study.id, "test")}>Test myself</button>
                )}
                {mode === "test" && status === "failed" && (
                  <button onClick={() => goTo.study(study.id, "train")}>Train with coach</button>
                )}
                <button onClick={() => setAnalysing(true)}>Analyse with the engine</button>
              </div>
            </div>
          )}
          {netError && <p className="callout">{netError}</p>}

          {mode === "train" && !inSolution && (
            <>
              {position && status === "ongoing" && (
                <p className="small">Position: <strong>{position.text}</strong> <span className="muted">({position.source})</span></p>
              )}
              {hintText && <p className="hint">💡 {hintText}</p>}
              <div className="row">
                <button onClick={hint} disabled={busy || !myTurn || status !== "ongoing"}>
                  {hintLevel < study.hints.length ? `Hint (${hintLevel + 1}/${study.hints.length})` : "Show best move"}
                </button>
                <button onClick={() => takeBack(false)} disabled={busy || !moves.length || status === "success"}>Take back</button>
                <button onClick={restart} disabled={busy}>Restart</button>
                {study.solution_moves && (
                  <button onClick={() => setSolStep(0)} disabled={busy}>Show solution</button>
                )}
              </div>
              <details className="ideas" open={!moves.length}>
                <summary>Key ideas</summary>
                <ul>{study.ideas.map((i) => <li key={i}>{i}</li>)}</ul>
              </details>
            </>
          )}

          {inSolution && (
            <div className="solution">
              <h3>Solution</h3>
              <p className="small">
                {study.solution_moves!.map((m, i) => (
                  <span key={i} className={i < solStep! ? "sol-done" : "muted"}>{moveLabel(startPly + i, m.san)} </span>
                ))}
              </p>
              {solNote && <p className="hint">{solNote}</p>}
              <div className="row">
                <button onClick={() => setSolStep(Math.max(0, solStep! - 1))} disabled={solStep === 0}>◀ Back</button>
                <button onClick={() => setSolStep(Math.min(study.solution_moves!.length, solStep! + 1))}
                  disabled={solStep === study.solution_moves!.length}>Next ▶</button>
                <button className="link" onClick={() => setSolStep(null)}>Close solution</button>
              </div>
            </div>
          )}

          {mode === "test" && status === "ongoing" && (
            <div className="row">
              <span className="small muted">No hints or feedback until the end. Good luck.</span>
              <button onClick={restart} disabled={busy || !moves.length}>Restart</button>
              <button onClick={giveUp} disabled={busy || !moves.length}>Give up</button>
            </div>
          )}

          <h3>Moves</h3>
          {log.length === 0 ? (
            <p className="muted small">Make your move on the board.</p>
          ) : (
            <ol className="move-log">
              {log.map((e, i) => {
                const showVerdict = e.mine && e.verdict && (mode === "train" || finished);
                const v = e.verdict ? VERDICT_LABEL[e.verdict.kind] : null;
                return (
                  <li key={i} className={e.mine ? "mine" : "theirs"}>
                    <span className="mv">{moveLabel(startPly + i, e.san)}</span>
                    {showVerdict && v && (
                      <span className={`verdict ${v.cls}`}>
                        <span className="v-tag">{v.icon} {v.label}</span>
                        <span className="v-text">{e.verdict!.text}</span>
                      </span>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </aside>
      </div>
      )}
    </section>
  );
}

/** A fresh, tablebase-checked position of the same kind, so the study isn't always the same position. */
function VariantButton({ studyId, mode }: { studyId: string; mode: Mode }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(false);
  const go = async () => {
    setBusy(true); setErr(false);
    try {
      const r = await api.endgameVariant(studyId);
      goTo.study(r.id, mode);
    } catch {
      setErr(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button onClick={go} disabled={busy} title="A random position of the same kind, checked with the tablebase">
      {busy ? "Finding a position…" : err ? "Try again" : "New position like this"}
    </button>
  );
}
