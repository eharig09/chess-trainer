import { Chess } from "chess.js";
import { Check, Flame, Pause, Play, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Puzzle, type PuzzleAttemptResult, type TacticsDayTotals, type TacticsMode } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { formatTc } from "../../filters";
import { SoundToggle } from "../../components/SoundToggle";
import { playSound, useFlash } from "../../lib/feedback";
import { LastMove, useLastMoveReplay } from "../../components/LastMove";
import { PageLoading } from "../../components/Loading";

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

/** One finished puzzle, for the streak and the end-of-session summary. */
interface LogItem {
  id: string; correct: boolean; isTactic: boolean; decision: "tactic" | "quiet" | null; motifs: string[];
  seconds: number; answer: string; gameId: string | null; ctx: string; url?: string | null;
}

/** Where a puzzle comes from, in a few words (my game, the library, or my Lichess puzzles). */
function origin(p: Puzzle): string {
  const opening = p.opening ? `${p.opening} · ` : "";
  if (p.ext) {
    const rated = p.ext.rating ? ` · rated ${p.ext.rating}` : "";
    return opening + (p.ext.origin === "lichess" ? `A puzzle you missed on Lichess${rated}` : `Library puzzle (Lichess database)${rated}`);
  }
  return p.game ? `${opening}vs ${p.game.opponent} · ${p.game.date}` : "";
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
  const [day, setDay] = useState<TacticsDayTotals | null>(null);     // today's sittings of this kind, added up
  const [log, setLog] = useState<LogItem[]>([]);
  const [summary, setSummary] = useState(false);
  const [flashCls, flash] = useFlash();
  const atStart = !!p && fen === p.fen;
  const lm = useLastMoveReplay(fen, atStart ? p?.prev_fen : null, atStart ? p?.prev_uci : null);
  const pausedAt = useRef<number | null>(null);
  const started = useRef(Date.now());
  const stopped = useRef<number | null>(null);
  const timers = useRef<number[]>([]);
  const unannounced = mode === "slow" || mode === "due";
  const asks = unannounced && !p?.ext;      // "is there a tactic?" first: only for positions from my games

  const clearTimers = () => { timers.current.forEach(clearTimeout); timers.current = []; };

  const next = useCallback(async (sid: number | null) => {
    clearTimers();
    setStage("loading");
    const r = await api.tacticsNext(mode, sid, motif);
    const pz = r.puzzle;
    setP(pz);
    if (!pz) { setStage("empty"); return; }
    setFen(pz.fen); setStep(0); setLastMove(pz.prev_uci ?? null); setDecision(null); setSolved(false); setFeedback("");
    setWrongMove(null); setFirstUci(null); setLineText(""); setHints(0); setShowForcing(false);
    setTicked(steps.map(() => false)); setResult(null); setGuess(null); setAnalysing(false);
    started.current = Date.now(); stopped.current = null; setElapsed(0);
    setStage(unannounced && !pz.ext ? "decide" : "solve");    // library and Lichess puzzles are always tactics
  }, [mode, motif, steps, unannounced]);

  useEffect(() => {
    let alive = true;
    api.tacticsSession(mode).then(({ id, day: d }) => { if (alive) { setSession(id); setDay(d); next(id); } });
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
        session_id: session, decision: asks ? decision : null, solved: solvedNow, first_uci: firstUci,
        seconds: seconds(), line_text: lineText.trim() || null, motif_guess: motifGuess, hints,
      });
      setResult(r);
      if (r.session) { setSessStats(r.session); setDay(r.session.day); }
      setLog((l) => [...l, {
        id: p.id, correct: r.correct, isTactic: p.is_tactic, decision: asks ? decision : null, motifs: r.motif_labels,
        seconds: seconds(), answer: p.is_tactic ? numberedLine(p.fen, p.line_san.slice(0, 1)) : (p.best_moves[0] ?? ""),
        gameId: p.game_id, ctx: origin(p), url: p.ext?.url,
      }]);
      setStage("result");
    } finally {
      setBusy(false);
    }
  };

  const finish = (ok: boolean, msg: string) => {
    stopped.current = Date.now();
    setSolved(ok);
    setFeedback(msg);
    flash(ok ? "good" : "bad");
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
        playSound("tick");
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
        const lost = c.expected !== undefined ? Math.max(0, c.expected - c.win) : (p.win_best ?? c.win) - c.win;
        finish(false, p.is_tactic
          ? `${c.san} isn't it${lost >= 5 ? ` (your winning chances drop to ${Math.round(c.win)}%)` : ""}.`
          : `${c.san} costs about ${Math.round(Math.max(0, (p.win_best ?? c.win) - c.win))}%: a forcing move that doesn't work, or a loose one.`);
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

  function title() {
    return mode === "slow" ? (motif === "openings" ? "Slow session: puzzles from your openings" : "Slow session: new puzzles") : mode === "due" ? "Tactics review" : mode === "missed" ? "Shots I missed"
      : mode === "allowed" ? "Shots I allowed" : mode === "game" ? "Tactics from your game" : `Motif: ${guessable.find((g) => g.key === motif)?.label ?? motif}`;
  }

  const endSession = () => {
    if (!log.length) { onExit(); return; }
    pause();
    setSummary(true);
    playSound("done");
  };

  if (summary) {
    return <SessionSummary title={title()} log={log} stats={sessStats} day={day} slow={mode === "slow"} rule={rule} unannounced={unannounced}
      onExit={onExit} onContinue={() => { setSummary(false); resume(); }} canContinue={stage !== "empty"} />;
  }

  if (stage === "empty") {
    return (
      <section className="page">
        <div className="card empty-state">
          <p>No more puzzles in this set{mode === "due" ? " are due today" : ""}.</p>
          <div className="row">
            {log.length > 0 && <button className="primary" onClick={endSession}>See the session summary</button>}
            <button className={log.length ? "" : "primary"} onClick={onExit}>Back to tactics</button>
          </div>
        </div>
      </section>
    );
  }
  if (!p || stage === "loading") return <PageLoading label="Loading puzzle…" board />;

  const mineSide = p.game?.my_color === p.solver;
  const arrows: BoardArrow[] = [];
  if (wrongMove) arrows.push({ from: wrongMove.slice(0, 2), to: wrongMove.slice(2, 4), kind: "bad" });
  if (stage === "result" && p.is_tactic && fen === p.fen && p.line[0])
    arrows.push({ from: p.line[0].slice(0, 2), to: p.line[0].slice(2, 4), kind: "good" });
  const ctx = p.game ? `vs ${p.game.opponent}${p.game.opp_elo ? ` (${p.game.opp_elo})` : ""} · ${p.game.date} · ${formatTc(p.game.time_control)}` : "";
  const caption = p.ext ? <>{origin(p)}{p.ext.url && <> · <a href={p.ext.url} target="_blank" rel="noreferrer">on Lichess ↗</a></>}</>
    : <>{p.opening ? `${p.opening} · ` : ""}From your game {ctx}{mineSide ? "" : ` · you're playing your opponent's side (${sideName(p.solver)})`}</>;

  let prompt: string;
  if (stage === "decide") prompt = `Is there a tactic for ${sideName(p.solver)}?`;
  else if (p.ext && p.opening_mine === false) prompt = `Your opponents' side of this opening: find what ${sideName(p.solver)} plays against you.`;
  else if (p.ext) prompt = p.ext.origin === "lichess" ? "You missed this one on Lichess. Find the best move."
    : p.review ? "A library puzzle you missed before. Find the best move." : "A new puzzle. Find the best move.";
  else if (unannounced) prompt = decision === "tactic" ? "Find it." : "Play a sound move.";
  else if (p.source === "opponent") prompt = `Your opponent's chance. After your ${p.prev_san}, find what ${sideName(p.solver)} could play.`;
  else prompt = mode === "missed" ? "You missed a tactic here. Find it." : "Find the tactic.";


  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>{title()}</h1>
          <SessionProgress day={day} slow={mode === "slow"} live={stage === "solve" || stage === "decide" ? elapsed : 0} rule={rule} log={log} />
        </div>
        <div className="row head-actions">
          <SoundToggle />
          <button onClick={paused ? resume : pause} aria-pressed={paused} title="Pause (P): hides the board and stops the clock">
            {paused ? <><Play size={15} /> Resume</> : <><Pause size={15} /> Pause</>}
          </button>
          <button onClick={endSession}>End session</button>
        </div>
      </header>

      {analysing && result ? (
        <AnalysisBoard id={p.id} startFen={p.fen} base={p.line} orientation={p.solver}
          extra={p.played_uci && p.played_uci !== p.line[0] ? [[p.played_uci]] : []} onClose={() => setAnalysing(false)}>
          <ResultPanel p={p} r={result} feedback={feedback} decision={asks ? decision : null} guess={guess}
            onReplay={() => { setAnalysing(false); playSolution(); }} onNext={() => next(session)} onAnalyse={() => {}} analysing />
        </AnalysisBoard>
      ) : (
      <div className={`study${paused ? " is-paused" : ""}`}>
        <div className={`study-board ${flashCls}`}>
          {paused && (
            <div className="paused-cover" role="dialog" aria-label="Paused">
              <strong>Paused</strong>
              <span className="small">The clock is stopped and the position is hidden.</span>
              <button className="primary" onClick={resume} autoFocus><Play size={15} /> Resume</button>
              <span className="small muted">or press P</span>
            </div>
          )}
          <PieceBoard drawable id={`pz-${p.id}`} fen={lm.boardFen} orientation={p.solver} movableColor={p.solver} askPromotion
            lastMove={lm.replaying ? null : lastMove} arrows={lm.replaying ? [] : arrows}
            onMove={stage === "solve" && !busy && !paused && !lm.replaying ? onMove : undefined} />
          <p className="small muted">{caption}</p>
        </div>

        <aside className="study-side">
          <div className="card-head">
            <h2>{sideName(p.solver)} to move</h2>
            <span className={`timer${elapsed > 60 ? " slow" : ""}`} title="This puzzle. Slow is the point: take your time">⏱ {mmss(elapsed)}</span>
          </div>
          {p.prev_san && (stage === "decide" || stage === "solve") && step === 0 && (
            <LastMove san={p.prev_san} who={p.ext ? "the opponent's" : p.source === "opponent" ? "yours" : mineSide ? "your opponent's" : "yours"}
              onReplay={lm.replay} />
          )}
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
            <ResultPanel p={p} r={result} feedback={feedback} decision={asks ? decision : null} guess={guess}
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
  if (p.ext) story = p.ext.origin === "lichess" ? "You missed this puzzle on Lichess, so it came back here for review."
    : p.review ? "A library puzzle you missed before." : "A new puzzle from the Lichess database, picked near your library rating.";
  else if (p.source === "mine") story = `In the game you played ${p.played_san}, so this was a missed shot.`;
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
      <span className="small muted">{r.due ? `Next review: ${r.due}` : "Solved first time: a new puzzle doesn't come back for review."}
        {r.rating && <> · library rating {r.rating.rating} ({r.rating.change >= 0 ? "+" : ""}{r.rating.change})</>}</span>
      <div className="row">
        <button className="primary" onClick={onNext} autoFocus>Next puzzle</button>
        {!analysing && <button onClick={onAnalyse}>Analyse other lines</button>}
        {p.game_id ? <a className="small" href={`#/games/${p.game_id}`}>Open game review</a>
          : p.ext?.url && <a className="small" href={p.ext.url} target="_blank" rel="noreferrer">On Lichess ↗</a>}
      </div>
    </div>
  );
}

function streaks(log: LogItem[]) {
  let cur = 0, best = 0;
  for (const x of log) { cur = x.correct ? cur + 1 : 0; best = Math.max(best, cur); }
  return { cur, best };
}

/** The slow session a day's slow work earns, 0 or 1: N minutes or N puzzles of it (the server's rule, mirrored).
 *  A day counts once toward the weekly target, however long it runs. */
function earned(secs: number, n: number, rule: { minutes: number; puzzles: number }) {
  return secs >= rule.minutes * 60 || n >= rule.puzzles ? 1 : 0;
}

/** Today's progress, added up across sittings. Slow work: toward the next plan session (every N minutes or N puzzles
 *  of the day). Other modes: the day's puzzle practice, which the plan's slow-session target doesn't count. */
function SessionProgress({ day, slow, live, rule, log }: {
  day: TacticsDayTotals | null; slow: boolean; live: number; rule: { minutes: number; puzzles: number }; log: LogItem[];
}) {
  const { cur } = streaks(log);
  const secs = (day?.seconds ?? 0) + live;
  const n = day?.attempted ?? 0;
  const streak = cur >= 2 && <span className="streak" title="Correct answers in a row"><Flame size={14} /> {cur} in a row</span>;
  if (!slow) {
    return (
      <div className="sess-progress" aria-label="Today's puzzle practice">
        <span className="small muted">Today's puzzle practice: <span className="num">{n}</span> puzzle{n === 1 ? "" : "s"}
          {day ? <> · {day.solved} right</> : null} · <span className="num">{mmss(secs)}</span></span>
        {streak}
      </div>
    );
  }
  const li = day?.lichess;
  const bk = day?.book;
  // Lichess puzzle time counts toward the session (its count doesn't); book tactics count both ways
  const all = secs + (li?.seconds ?? 0) + (bk?.seconds ?? 0);
  const slowN = n + (bk?.puzzles ?? 0);
  const got = earned(all, slowN, rule);
  const tGoal = rule.minutes * 60, nGoal = rule.puzzles;
  return (
    <div className="sess-progress" aria-label="Today's slow tactics">
      <div className="sp-item" title={`Today's slow sittings add up: ${rule.minutes} minutes makes today's session for your plan`}>
        <span className="sp-label">Today</span>
        <span className="sp-bar"><span style={{ width: `${Math.min(100, (100 * all) / tGoal)}%` }} /></span>
        <span className="sp-num num">{mmss(all)} <span className="muted">/ {mmss(tGoal)}</span></span>
      </div>
      <div className="sp-item" title={`Today's slow sittings add up: ${rule.puzzles} puzzles makes today's session for your plan`}>
        <span className="sp-label">Puzzles</span>
        <span className="sp-bar"><span style={{ width: `${Math.min(100, (100 * slowN) / nGoal)}%` }} /></span>
        <span className="sp-num num">{slowN} <span className="muted">/ {nGoal}</span>{day ? <span className="muted"> · {day.solved} right</span> : null}</span>
      </div>
      {li && li.puzzles > 0 && <span className="small muted" title="Timed from when you finished each one on Lichess">
        incl. {li.puzzles} Lichess puzzle{li.puzzles === 1 ? "" : "s"} ({mmss(li.seconds)})</span>}
      {bk && bk.seconds > 0 && <span className="small muted" title="Tactics you logged from a book today">
        incl. book work ({mmss(bk.seconds)}{bk.puzzles ? `, ${bk.puzzles} puzzle${bk.puzzles === 1 ? "" : "s"}` : ""})</span>}
      {streak}
      {got > 0 && <span className="badge good" title="A day counts once toward the weekly target; keep going for the practice">
        ✓ today counts for this week's plan</span>}
    </div>
  );
}

/** End of session: what you did, what you missed, and every puzzle with a way back to its game. */
function SessionSummary({ title, log, stats, day, slow, rule, unannounced, onExit, onContinue, canContinue }: {
  title: string; log: LogItem[]; stats: { attempted: number; solved: number; seconds: number; counted: boolean } | null;
  day: TacticsDayTotals | null; slow: boolean;
  rule: { minutes: number; puzzles: number }; unannounced: boolean; onExit: () => void; onContinue: () => void; canContinue: boolean;
}) {
  const right = log.filter((x) => x.correct).length;
  const secs = stats?.seconds ?? log.reduce((a, x) => a + x.seconds, 0);
  const { best } = streaks(log);
  const got = slow && day ? earned(day.seconds + (day.lichess?.seconds ?? 0) + (day.book?.seconds ?? 0), day.attempted + (day.book?.puzzles ?? 0), rule) : 0;
  const counted = got > 0;
  const plural = (k: number, w: string) => `${k} ${w}${k === 1 ? "" : "s"}`;
  const dayLine = !slow
    ? "Puzzle practice: it adds to today's practice. The plan's tactics target counts slow sessions."
    : !day ? "" : day.sittings > 1
      ? `Today's ${day.sittings} slow sittings add up to ${mmss(day.seconds)} and ${plural(day.attempted, "puzzle")}: `
      : `Today's slow work: ${mmss(day.seconds)} and ${plural(day.attempted, "puzzle")}: `;
  const creditLine = !slow ? "" : counted
    ? "today counts as one session toward this week's tactics target (a day counts once)."
    : `it counts once the day reaches ${rule.minutes} minutes or ${rule.puzzles} puzzles.`;
  const tactics = log.filter((x) => x.isTactic && x.decision);
  const quiet = log.filter((x) => !x.isTactic && x.decision);
  const missed = new Map<string, number>();
  for (const x of log) if (!x.correct) for (const m of x.motifs) missed.set(m, (missed.get(m) ?? 0) + 1);
  const motifs = [...missed.entries()].sort((a, b) => b[1] - a[1]);
  const pct = log.length ? Math.round((100 * right) / log.length) : 0;
  const avg = log.length ? log.reduce((a, x) => a + x.seconds, 0) / log.length : 0;

  return (
    <section className="page session-summary">
      <header className="page-head">
        <div>
          <p className="eyebrow">Session complete</p>
          <h1>{title}</h1>
          <p className="muted">{dayLine}{creditLine}</p>
        </div>
        <div className="row">
          {canContinue && <button onClick={onContinue}>Keep going</button>}
          <button className="primary" onClick={onExit} autoFocus>Back to tactics</button>
        </div>
      </header>

      <div className="tiles">
        <div className="tile"><span className="tile-label">Puzzles</span><span className="tile-num">{log.length}</span><span className="small muted">{right} right</span></div>
        <div className="tile"><span className="tile-label">Accuracy</span><span className={`tile-num${pct >= 70 ? " good-ink" : ""}`}>{pct}%</span><span className="small muted">of this session</span></div>
        <div className="tile"><span className="tile-label">Time</span><span className="tile-num">{mmss(secs)}</span><span className="small muted">{mmss(avg)} per puzzle</span></div>
        <div className="tile"><span className="tile-label">Best streak</span><span className="tile-num">{best}</span><span className="small muted">in a row</span></div>
        {counted && <div className="tile tile-good"><span className="tile-label">Plan</span><span className="tile-num"><Check size={26} /></span><span className="small">{plural(got, "session")} today</span></div>}
      </div>

      <div className="report-grid">
        <div className="card">
          <h2>Puzzles</h2>
          <ol className="result-list">
            {log.map((x, i) => (
              <li key={`${x.id}-${i}`} className={x.correct ? "ok" : "miss"}>
                <span className="result-icon" aria-label={x.correct ? "right" : "missed"}>{x.correct ? <Check size={15} /> : <X size={15} />}</span>
                <span className="result-main">
                  <span><strong>{x.isTactic ? x.answer : "No tactic"}</strong>{x.motifs.length > 0 && <span className="muted"> · {x.motifs.join(", ")}</span>}</span>
                  <span className="small muted">{x.ctx}</span>
                </span>
                <span className="num small muted">{mmss(x.seconds)}</span>
                {x.gameId ? <a className="small" href={`#/games/${x.gameId}`}>Game</a>
                  : x.url ? <a className="small" href={x.url} target="_blank" rel="noreferrer">Lichess ↗</a> : <span />}
              </li>
            ))}
          </ol>
        </div>
        <div className="report-col">
          {unannounced && (tactics.length > 0 || quiet.length > 0) && (
            <div className="card">
              <h2>Spotting</h2>
              <p className="small">
                {tactics.length > 0 && <>You saw there was a tactic in <strong>{tactics.filter((x) => x.decision === "tactic").length} of {tactics.length}</strong> positions that had one. </>}
                {quiet.length > 0 && <>You recognised <strong>{quiet.filter((x) => x.decision === "quiet").length} of {quiet.length}</strong> quiet positions.</>}
              </p>
            </div>
          )}
          <div className="card">
            <h2>To work on</h2>
            {motifs.length ? (
              <div className="chips">
                {motifs.map(([m, n]) => <span key={m} className="badge due">{m}{n > 1 ? ` ×${n}` : ""}</span>)}
              </div>
            ) : (
              <p className="small muted">{right === log.length ? "Nothing missed this session." : "The misses had no named motif: material wins and quiet moves."}</p>
            )}
            <p className="small muted">Missed puzzles come back for review after 1, 3, 7, 16, 35 and 80 days.</p>
          </div>
        </div>
      </div>
    </section>
  );
}
