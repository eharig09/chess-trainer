import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Puzzle, type PuzzleAttemptResult, type TacticsMode } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { formatTc } from "../../filters";

type Stage = "loading" | "decide" | "solve" | "motif" | "result" | "empty";

const sideName = (s: "white" | "black") => (s === "white" ? "White" : "Black");
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function playUci(fen: string, uci: string): string {
  const c = new Chess(fen);
  c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.length > 4 ? uci[4] : undefined });
  return c.fen();
}

/** "17...Bxe2 18.Kxe2 O-O-O" from a SAN list starting at the given position. */
export function numberedLine(fen: string, sans: string[]): string {
  const parts = fen.split(" ");
  let n = Number(parts[5] || 1);
  let white = parts[1] === "w";
  return sans
    .map((s, i) => {
      const label = white ? `${n}.${s}` : i === 0 ? `${n}...${s}` : s;
      if (!white) n += 1;
      white = !white;
      return label;
    })
    .join(" ");
}

interface Props {
  mode: TacticsMode;
  motif: string | null;
  guessable: { key: string; label: string }[];
  steps: string[];
  rule: { minutes: number; puzzles: number };
  onExit: () => void;
}

export function Trainer({ mode, motif, guessable, steps, rule, onExit }: Props) {
  const [session, setSession] = useState<number | null>(null);
  const [p, setP] = useState<Puzzle | null>(null);
  const [stage, setStage] = useState<Stage>("loading");
  const [fen, setFen] = useState("");
  const [step, setStep] = useState(0);
  const [lastMove, setLastMove] = useState<string | null>(null);
  const [decision, setDecision] = useState<"tactic" | "quiet" | null>(null);
  const [busy, setBusy] = useState(false);
  const [solved, setSolved] = useState(false);
  const [feedback, setFeedback] = useState<string>("");
  const [wrongMove, setWrongMove] = useState<string | null>(null);
  const [firstUci, setFirstUci] = useState<string | null>(null);
  const [lineText, setLineText] = useState("");
  const [hints, setHints] = useState(0);
  const [showForcing, setShowForcing] = useState(false);
  const [ticked, setTicked] = useState<boolean[]>([]);
  const [result, setResult] = useState<PuzzleAttemptResult | null>(null);
  const [guess, setGuess] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [analysing, setAnalysing] = useState(false);
  const [paused, setPaused] = useState(false);
  const [sessStats, setSessStats] = useState<{ attempted: number; solved: number; seconds: number; counted: boolean } | null>(null);
  const pausedAt = useRef<number | null>(null);
  const started = useRef(Date.now());
  const stopped = useRef<number | null>(null);
  const timers = useRef<number[]>([]);
  const unannounced = mode === "slow" || mode === "due";

  const clearTimers = () => { timers.current.forEach(clearTimeout); timers.current = []; };

  const next = useCallback(async (sid: number | null) => {
    clearTimers();
    setStage("loading");
    const r = await api.tacticsNext(mode, sid, motif);
    const pz = r.puzzle;
    setP(pz);
    if (!pz) { setStage("empty"); return; }
    setFen(pz.fen); setStep(0); setLastMove(null); setDecision(null); setSolved(false); setFeedback("");
    setWrongMove(null); setFirstUci(null); setLineText(""); setHints(0); setShowForcing(false);
    setTicked(steps.map(() => false)); setResult(null); setGuess(null); setAnalysing(false);
    started.current = Date.now(); stopped.current = null; setElapsed(0);
    setStage(unannounced ? "decide" : "solve");
  }, [mode, motif, steps, unannounced]);

  useEffect(() => {
    let alive = true;
    api.tacticsSession(mode).then(({ id }) => { if (alive) { setSession(id); next(id); } });
    return () => { alive = false; clearTimers(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const id = window.setInterval(() => {
      if (stopped.current === null && pausedAt.current === null) setElapsed((Date.now() - started.current) / 1000);
    }, 1000);
    return () => window.clearInterval(id);
  }, []);

  const seconds = () => ((stopped.current ?? Date.now()) - started.current) / 1000;

  const pause = useCallback(() => {
    if (pausedAt.current !== null) return;
    pausedAt.current = Date.now();
    setPaused(true);
  }, []);
  const resume = useCallback(() => {
    if (pausedAt.current === null) return;
    if (stopped.current === null) started.current += Date.now() - pausedAt.current;   // paused time doesn't count
    pausedAt.current = null;
    setPaused(false);
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "p" || e.key === "P") { e.preventDefault(); if (pausedAt.current === null) pause(); else resume(); }
    };
    const onHide = () => { if (document.hidden) pause(); };      // switching tabs pauses, so the time stays honest
    window.addEventListener("keydown", onKey);
    document.addEventListener("visibilitychange", onHide);
    return () => { window.removeEventListener("keydown", onKey); document.removeEventListener("visibilitychange", onHide); };
  }, [pause, resume]);

  const submit = async (solvedNow: boolean, motifGuess: string | null) => {
    if (!p) return;
    setBusy(true);
    try {
      const r = await api.tacticsAttempt(p.id, {
        session_id: session, decision: unannounced ? decision : null, solved: solvedNow, first_uci: firstUci,
        seconds: seconds(), line_text: lineText.trim() || null, motif_guess: motifGuess, hints,
      });
      setResult(r);
      if (r.session) setSessStats(r.session);
      setStage("result");
    } finally {
      setBusy(false);
    }
  };

  const finish = (ok: boolean, msg: string) => {
    stopped.current = Date.now();
    setSolved(ok);
    setFeedback(msg);
    if (p?.is_tactic && ok) setStage("motif");     // naming the motif only makes sense once you've seen it
    else submit(ok, null);
  };

  const onMove = async (uci: string) => {
    if (!p || stage !== "solve" || busy) return;
    if (!firstUci) setFirstUci(uci);
    if (p.is_tactic) {
      const expected = p.line[step];
      if (uci === expected || (expected && uci.slice(0, 4) === expected.slice(0, 4) && expected.length === 4)) {
        const f1 = playUci(fen, expected);
        setFen(f1); setLastMove(expected);
        if (step + 1 >= p.line.length) { finish(true, "Solved."); return; }
        const reply = p.line[step + 1];
        setBusy(true);
        timers.current.push(window.setTimeout(() => {
          setFen(playUci(f1, reply)); setLastMove(reply); setStep(step + 2); setBusy(false);
        }, 450));
        return;
      }
    }
    setBusy(true);
    try {
      const c = await api.tacticsCheck(p.id, fen, uci);
      if (c.ok) {
        setFen(playUci(fen, uci)); setLastMove(uci);
        finish(true, p.is_tactic
          ? (c.mate ? `${c.san} is checkmate too.` : `${c.san} also works: the engine agrees it keeps the advantage.`)
          : `${c.san} is a sound move.`);
      } else {
        setWrongMove(uci);
        const lost = c.expected !== undefined ? Math.max(0, c.expected - c.win) : p.win_best - c.win;
        finish(false, p.is_tactic
          ? `${c.san} isn't it${lost >= 5 ? ` (your winning chances drop to ${Math.round(c.win)}%)` : ""}.`
          : `${c.san} costs about ${Math.round(Math.max(0, p.win_best - c.win))}%: a forcing move that doesn't work, or a loose one.`);
      }
    } finally {
      setBusy(false);
    }
  };

  const giveUp = () => finish(false, "Solution shown.");

  const playSolution = () => {
    if (!p) return;
    clearTimers();
    setWrongMove(null);
    let f = p.fen;
    setFen(f); setLastMove(null);
    p.line.forEach((u, i) => {
      timers.current.push(window.setTimeout(() => { f = playUci(f, u); setFen(f); setLastMove(u); }, 700 * (i + 1)));
    });
  };

  if (stage === "empty") {
    return (
      <section className="page">
        <p>No more puzzles in this set{mode === "due" ? " are due today" : ""}.</p>
        <button className="primary" onClick={onExit}>Back to tactics</button>
      </section>
    );
  }
  if (!p || stage === "loading") return <section className="page"><p className="muted">Loading puzzle…</p></section>;

  const mineSide = p.game?.my_color === p.solver;
  const arrows: BoardArrow[] = [];
  if (wrongMove) arrows.push({ from: wrongMove.slice(0, 2), to: wrongMove.slice(2, 4), kind: "bad" });
  if (stage === "result" && p.is_tactic && fen === p.fen && p.line[0])
    arrows.push({ from: p.line[0].slice(0, 2), to: p.line[0].slice(2, 4), kind: "good" });
  const ctx = p.game ? `vs ${p.game.opponent}${p.game.opp_elo ? ` (${p.game.opp_elo})` : ""} · ${p.game.date} · ${formatTc(p.game.time_control)}` : "";

  let prompt: string;
  if (stage === "decide") prompt = `Is there a tactic for ${sideName(p.solver)}?`;
  else if (unannounced) prompt = decision === "tactic" ? "Find it." : "Play a sound move.";
  else if (p.source === "opponent") prompt = `Your opponent's chance. After your ${p.prev_san}, find what ${sideName(p.solver)} could play.`;
  else prompt = mode === "missed" ? "You missed a tactic here. Find it." : "Find the tactic.";


  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>{mode === "slow" ? "Slow tactics session" : mode === "due" ? "Puzzles due" : mode === "missed" ? "Shots I missed" : mode === "allowed" ? "Shots I allowed" : `Motif: ${guessable.find((g) => g.key === motif)?.label ?? motif}`}</h1>
          <SessionProgress stats={sessStats} live={stage === "solve" || stage === "decide" ? elapsed : 0} rule={rule} />
        </div>
        <div className="row">
          <button onClick={paused ? resume : pause} aria-pressed={paused} title="Pause (P): hides the board and stops the clock">
            {paused ? "▶ Resume" : "❚❚ Pause"}
          </button>
          <button onClick={onExit}>End session</button>
        </div>
      </header>

      {analysing && result ? (
        <AnalysisBoard id={p.id} startFen={p.fen} base={p.line} orientation={p.solver}
          extra={p.played_uci && p.played_uci !== p.line[0] ? [[p.played_uci]] : []} onClose={() => setAnalysing(false)}>
          <ResultPanel p={p} r={result} feedback={feedback} decision={unannounced ? decision : null} guess={guess}
            onReplay={() => { setAnalysing(false); playSolution(); }} onNext={() => next(session)} onAnalyse={() => {}} analysing />
        </AnalysisBoard>
      ) : (
      <div className={`study${paused ? " is-paused" : ""}`}>
        <div className="study-board">
          {paused && (
            <div className="paused-cover" role="dialog" aria-label="Paused">
              <strong>Paused</strong>
              <span className="small">The clock is stopped and the position is hidden.</span>
              <button className="primary" onClick={resume} autoFocus>▶ Resume</button>
              <span className="small muted">or press P</span>
            </div>
          )}
          <PieceBoard drawable id={`pz-${p.id}`} fen={fen} orientation={p.solver} movableColor={p.solver} askPromotion
            lastMove={lastMove} arrows={arrows} onMove={stage === "solve" && !busy && !paused ? onMove : undefined} />
          <p className="small muted">From your game {ctx}{mineSide ? "" : ` · you're playing your opponent's side (${sideName(p.solver)})`}</p>
        </div>

        <aside className="study-side">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>{sideName(p.solver)} to move</h2>
            <span className={`timer${elapsed > 60 ? " slow" : ""}`} title="This puzzle. Slow is the point: take your time">⏱ {mmss(elapsed)}</span>
          </div>
          <p className="prompt">{prompt}</p>

          {(stage === "decide" || stage === "solve") && (
            <>
              <ol className="procedure">
                {steps.slice(0, 3).map((s, i) => (
                  <li key={s}>
                    <label>
                      <input type="checkbox" checked={ticked[i] ?? false}
                        onChange={(e) => setTicked(ticked.map((t, j) => (j === i ? e.target.checked : t)))} />
                      {s}
                    </label>
                    {i === 0 && (showForcing ? (
                      <span className="forcing">{p.forcing.length ? p.forcing.join(", ") : "No checks or captures."}</span>
                    ) : (
                      <button className="link small" onClick={() => { setShowForcing(true); setHints(hints + 1); }}>
                        check my list
                      </button>
                    ))}
                  </li>
                ))}
              </ol>
              <label className="field-block">
                <span>Your line, written before you move (optional)</span>
                <input className="line-input" value={lineText} onChange={(e) => setLineText(e.target.value)}
                  placeholder="e.g. Nxe5 dxe5 Qd5+ Kh8 Qxa8" disabled={stage !== "decide" && step > 0} />
              </label>
            </>
          )}

          {stage === "decide" && (
            <div className="seg wide">
              <button onClick={() => { setDecision("tactic"); setStage("solve"); }}>Yes, there's a tactic</button>
              <button onClick={() => { setDecision("quiet"); setStage("solve"); }}>No, a normal move</button>
            </div>
          )}

          {stage === "solve" && (
            <div className="row">
              {busy && <span className="muted">Checking…</span>}
              {p.is_tactic && <button className="link small" onClick={giveUp}>Show solution</button>}
            </div>
          )}

          {stage === "motif" && (
            <div className={`banner ${solved ? "good" : "bad"}`}>
              <strong>{solved ? "✓ " : "✗ "}{feedback}</strong>
              <span className="small">{steps[3] ?? "Name the tactical motif."} Pick the main one:</span>
              <div className="chips">
                {guessable.map((g) => (
                  <button key={g.key} className="chip" aria-pressed={guess === g.key} disabled={busy}
                    onClick={() => { setGuess(g.key); submit(solved, g.key); }}>{g.label}</button>
                ))}
              </div>
              <button className="link small" disabled={busy} onClick={() => submit(solved, null)}>Skip</button>
            </div>
          )}

          {stage === "result" && result && (
            <ResultPanel p={p} r={result} feedback={feedback} decision={unannounced ? decision : null} guess={guess}
              onReplay={playSolution} onNext={() => next(session)} onAnalyse={() => setAnalysing(true)} analysing={analysing} />
          )}
        </aside>
      </div>
      )}
    </section>
  );
}

function ResultPanel({ p, r, feedback, decision, guess, onReplay, onNext, onAnalyse, analysing }: {
  p: Puzzle; r: PuzzleAttemptResult; feedback: string; decision: "tactic" | "quiet" | null; guess: string | null;
  onReplay: () => void; onNext: () => void; onAnalyse: () => void; analysing: boolean;
}) {
  const mine = p.game?.my_color === p.solver;
  let story: string;
  if (p.source === "mine") story = `In the game you played ${p.played_san}, so this was a missed shot.`;
  else if (p.source === "opponent")
    story = `Your ${p.prev_san} allowed this. Your opponent ${p.found ? `found it (${p.played_san})` : `missed it and played ${p.played_san}`}.`;
  else if (p.false_alarm) story = `In the game you played ${p.played_san} here: a capture or check that didn't work.`;
  else story = `In the game ${mine ? "you" : "your opponent"} played ${p.played_san}.`;

  return (
    <div className={`banner ${r.correct ? "good" : "bad"}`}>
      <strong>{r.correct ? "✓ Correct" : "✗ Not this time"}</strong>
      {decision && (
        <span>
          {p.is_tactic
            ? decision === "tactic" ? "You spotted that there was a tactic." : "There was a tactic here and you said no. This is the gap the session is for."
            : decision === "quiet" ? "Right: no tactic here." : "You expected a tactic, but there wasn't one."}
        </span>
      )}
      <span>{feedback}</span>
      {p.is_tactic ? (
        <span>Solution: <strong>{numberedLine(p.fen, p.line_san)}</strong>{" "}
          <button className="link small" onClick={onReplay}>play it on the board</button></span>
      ) : (
        p.best_moves.length > 0 && <span>Engine's choices: <strong>{p.best_moves.join(", ")}</strong></span>
      )}
      {r.line_match !== null && (
        <span className="small">
          Your written line {r.line_written.length ? `(${r.line_written.join(" ")}) ` : ""}matched {r.line_match} of {r.line_len} moves
          {r.line_match === r.line_len ? ": the full line." : "."}
        </span>
      )}
      {p.is_tactic && (
        <span className="small">
          Motif: {r.motif_labels.length ? r.motif_labels.join(", ") : "material win (no named pattern)"}
          {guess && r.motif_ok !== null && <> · your answer {r.motif_ok ? "✓" : "✗"}</>}
        </span>
      )}
      <span className="small">{story}</span>
      <span className="small muted">Next review: {r.due}</span>
      <div className="row">
        <button className="primary" onClick={onNext} autoFocus>Next puzzle</button>
        {!analysing && <button onClick={onAnalyse}>Analyse other lines</button>}
        <a className="small" href={`#/games/${p.game_id}`}>Open game review</a>
      </div>
    </div>
  );
}

/** Session progress toward the plan's rule (a session counts at N minutes or N puzzles): time and puzzles. */
function SessionProgress({ stats, live, rule }: {
  stats: { attempted: number; solved: number; seconds: number; counted: boolean } | null; live: number;
  rule: { minutes: number; puzzles: number };
}) {
  const secs = (stats?.seconds ?? 0) + live;
  const n = stats?.attempted ?? 0;
  const tPct = Math.min(100, (100 * secs) / (rule.minutes * 60));
  const nPct = Math.min(100, (100 * n) / rule.puzzles);
  const counted = stats?.counted || tPct >= 100 || nPct >= 100;
  return (
    <div className="sess-progress" aria-label="Session progress">
      <div className="sp-item" title={`Counts for your plan at ${rule.minutes} minutes`}>
        <span className="sp-label">Time</span>
        <span className="sp-bar"><span style={{ width: `${tPct}%` }} /></span>
        <span className="sp-num num">{mmss(secs)} <span className="muted">/ {rule.minutes}:00</span></span>
      </div>
      <div className="sp-item" title={`Counts for your plan at ${rule.puzzles} puzzles`}>
        <span className="sp-label">Puzzles</span>
        <span className="sp-bar"><span style={{ width: `${nPct}%` }} /></span>
        <span className="sp-num num">{n} <span className="muted">/ {rule.puzzles}</span>{stats ? <span className="muted"> · {stats.solved} right</span> : null}</span>
      </div>
      {counted && <span className="badge good">✓ counts for this week's plan</span>}
    </div>
  );
}
