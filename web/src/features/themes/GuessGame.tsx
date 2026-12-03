import { Chess } from "chess.js";
import { useEffect, useRef, useState } from "react";
import { api, type MasterGame, type MasterGuess, type MasterMoment, type MasterNotes, type Side } from "../../api";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { useResultFlash } from "../../lib/feedback";
import { PageLoading } from "../../components/Loading";

const label = (ply: number, san: string) => `${Math.ceil(ply / 2)}${ply % 2 ? "." : "..."}${san}`;
const THEME_NAME: Record<string, string> = {
  activity: "Activity", structure: "Structure", exchanges: "Exchanges", plans: "Plans", history: "Key moment", engine: "Engine",
};
const KIND_HINT: Record<string, string> = {
  only: "One move is clearly better than the rest here.",
  tactic: "There's a tactic here.",
  punish: "The opponent's last move was a mistake. Punish it.",
  mistake: "Careful: the master went wrong here. Can you do better?",
};
const MIN_GUESSES = 20;
const MAX_QUIET = 3;      // key-moment mode: after this many of my moves playing themselves, the next one is a guess
type Mode = "key" | "all";
type Logged = { ply: number; points: number; exact: boolean; better: boolean; guess: string; key: boolean };

export function GuessGame({ id, onExit }: { id: string; onExit: () => void }) {
  const [g, setG] = useState<MasterGame | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState<Side>("black");
  const [mode, setMode] = useState<Mode>("key");
  const [begun, setBegun] = useState(false);
  const [cur, setCur] = useState(0);
  const [view, setView] = useState<number | null>(null);     // browsing: plies shown on the board (≤ cur)
  const [last, setLast] = useState<(MasterGuess & { ply: number }) | null>(null);
  const [log, setLog] = useState<Logged[]>([]);
  const [busy, setBusy] = useState(false);
  const [hint, setHint] = useState(false);
  const [notes, setNotes] = useState<MasterNotes | null>(null);
  const [quiet, setQuiet] = useState(0);     // my moves that played themselves since my last guess
  const [saved, setSaved] = useState<{ counted: boolean } | null>(null);
  const flashCls = useResultFlash(last ? (last.exact || last.better ? true : last.points ? null : false) : null, last);
  const movesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.masterGame(id).then((x) => { setG(x); setCur(x.start_ply); if (x.guess) setSide(x.guess); })
      .catch(() => setError("Couldn't load this game from Lichess."));
  }, [id]);

  // the engine pass runs in the background; its notes arrive as positions are analysed
  useEffect(() => {
    if (!g) return;
    let alive = true;
    let t: number | undefined;
    const tick = async () => {
      try {
        const nt = await api.masterNotes(g.id);
        if (!alive) return;
        setNotes(nt);
        if (nt.progress?.running) t = window.setTimeout(tick, 2000);
      } catch { /* no notes: every move is a guess */ }
    };
    api.masterAnalyse(g.id).catch(() => {}).finally(tick);
    return () => { alive = false; if (t) window.clearTimeout(t); };
  }, [g?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const box = movesRef.current;
    const el = box?.querySelector(".cur") as HTMLElement | null;
    if (box && el) box.scrollTop = el.offsetTop - box.clientHeight / 2;
  }, [cur, view]);

  const n = g?.moves.length ?? 0;
  const mineAt = (i: number) => (g ? ((g.moves[i].ply % 2 === 1) ? "white" : "black") === side : false);
  const moment = (ply: number): MasterMoment | undefined => notes?.moves[String(ply)];
  const analysing = !!notes?.progress?.running;
  /** At move index i: guess it, let it play itself, or wait for the engine to say whether it's a key moment. */
  const stateAt = (i: number): "guess" | "auto" | "wait" => {
    if (!g || !mineAt(i)) return "auto";
    if (mode === "all") return "guess";
    const m = moment(g.moves[i].ply);
    if (m) return m.key || m.choice || quiet >= MAX_QUIET ? "guess" : "auto";
    return analysing || !notes ? "wait" : "guess";
  };

  // moves that aren't mine to guess play themselves (mine too, in key-moment mode, when nothing's at stake)
  useEffect(() => {
    if (!g || !begun || cur >= n || view !== null || stateAt(cur) !== "auto") return;
    const mine = mineAt(cur);
    const t = window.setTimeout(() => { if (mine) setQuiet((q) => q + 1); setCur((c) => c + 1); }, mine ? 900 : 650);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [g, cur, side, begun, view, notes, mode, quiet]);

  const points = log.reduce((a, b) => a + b.points, 0);
  const exact = log.filter((x) => x.exact).length;
  const finish = async (finished: boolean) => {
    if (!g || saved || !log.length) return;
    const r = await api.masterFinish(g.id, { side, guessed: log.length, exact, points, max_points: 2 * log.length, finished });
    setSaved({ counted: r.counted });
  };
  useEffect(() => { if (g && cur >= n && log.length) finish(true); }, [cur]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!g || (view === null && cur < n)) return;
      const v = view ?? cur;
      if (e.key === "ArrowLeft") setView(Math.max(g.start_ply, v - 1));
      else if (e.key === "ArrowRight") { const x = Math.min(cur, v + 1); setView(x >= cur && cur < n ? null : x); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!g) return <PageLoading label="Loading the game…" board />;

  const fenAt = (i: number) => {
    if (i < n) return g.moves[i].fen_before;
    const c = new Chess(g.moves[n - 1].fen_before);
    const u = g.moves[n - 1].uci;
    c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
    return c.fen();
  };
  const shownAt = view ?? cur;
  const fen = fenAt(shownAt);
  const st = cur < n ? stateAt(cur) : "auto";
  const myTurn = begun && view === null && cur < n && st === "guess";
  const km = cur < n ? moment(g.moves[cur].ply) : undefined;

  const guess = async (uci: string) => {
    if (!myTurn || busy) return;
    setBusy(true);
    try {
      const ply = g.moves[cur].ply;
      const r = await api.masterGuess(g.id, ply, uci);
      setLast({ ...r, ply });
      setLog((l) => [...l, { ply, points: r.points, exact: r.exact, better: !!r.better, guess: r.guess_san, key: !!moment(ply)?.key }]);
      setHint(false);
      setQuiet(0);
      setCur(cur + 1);
    } finally {
      setBusy(false);
    }
  };
  const skip = () => { setLast(null); setHint(false); setQuiet(0); setCur(cur + 1); };

  const shown = g.moves.slice(0, cur);
  const allNotes = (ply: number) => {
    const m = g.moves[ply - 1];
    return [...(moment(ply)?.notes ?? []).map((text) => ({ theme: "engine", text })), ...m.notes];
  };
  const recentNotes = view !== null
    ? (view > 0 ? [g.moves[view - 1]] : [])
    : shown.filter((m) => m.ply > g.start_ply && allNotes(m.ply).length).slice(-8).reverse();
  const arrows: BoardArrow[] = [];
  if (view !== null && view + 1 <= cur) {          // browsing a position whose next move was a slip: what was better
    const mm = moment(view + 1);
    if (mm && mm.symbol.includes("?")) {
      const played = g.moves[view].uci;
      arrows.push({ from: played.slice(0, 2), to: played.slice(2, 4), kind: "bad" });
      arrows.push({ from: mm.best.slice(0, 2), to: mm.best.slice(2, 4), kind: "good" });
    }
  }
  const over = cur >= n;
  const counted = mode === "all" ? `${log.length >= MIN_GUESSES ? "✓ counts for your plan" : `of ${MIN_GUESSES} to count (or finish the game)`}`
    : "finish the game to count it";

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>{g.white} – {g.black}</h1>
          <p className="muted small">{g.event} {g.date?.slice(0, 4)} · {g.start_name} · result {over ? g.result : "hidden until the end"}</p>
        </div>
        <div className="row">
          <button onClick={async () => { await finish(over); onExit(); }}>{log.length ? "Finish" : "Back"}</button>
        </div>
      </header>

      <div className="study">
        <div className={`study-board ${flashCls}`}>
          <PieceBoard drawable id={`mg-${g.id}-${shownAt}`} fen={fen} orientation={side} movableColor={side} askPromotion
            arrows={arrows} lastMove={shownAt > 0 ? g.moves[shownAt - 1].uci : null} onMove={myTurn && !busy ? guess : undefined} />
          {notes && notes.curve.some((x) => x !== null) && (
            <EvalCurve curve={notes.curve.slice(0, Math.max(0, cur - g.start_ply))} total={n - g.start_ply} startPly={g.start_ply}
              marks={notes.moves} view={view} onPick={(ply) => setView(ply)} />
          )}
          {analysing && notes?.progress && (
            <p className="small muted">Engine notes: {notes.progress.done} of {notes.progress.total} positions analysed…</p>
          )}
        </div>

        <aside className="study-side">
          {g.history && <p className="hint small"><strong>{g.history.unit_title}.</strong> {g.history.why}</p>}

          {!begun ? (
            <div className="card">
              <h2 style={{ marginTop: 0 }}>Guess the master's moves</h2>
              <div className="seg" style={{ marginBottom: ".5rem" }}>
                <button aria-pressed={side === "white"} onClick={() => setSide("white")}>Play {g.white} (White)</button>
                <button aria-pressed={side === "black"} onClick={() => setSide("black")}>Play {g.black} (Black)</button>
              </div>
              <div className="seg">
                <button aria-pressed={mode === "key"} onClick={() => setMode("key")}>Key moments</button>
                <button aria-pressed={mode === "all"} onClick={() => setMode("all")}>Every move</button>
              </div>
              <p className="small muted">{mode === "key"
                ? "You guess where it matters (only moves, tactics, a mistake to punish, a moment the master slipped, a real choice) and at least every fourth move; the rest play themselves with their notes."
                : "Guess every move of your side. Exact match: 2 points; within 3% of the master's move: 1 point."}</p>
              <button className="primary" onClick={() => setBegun(true)}>Start</button>
            </div>
          ) : (
            <div className="tiles compact">
              <div className="tile"><span className="tile-num">{log.length ? Math.round((100 * points) / (2 * log.length)) : 0}%</span>
                <span className="tile-label">score ({points}/{2 * log.length})</span></div>
              <div className="tile"><span className="tile-num">{exact}</span><span className="tile-label">exact guesses</span></div>
              <div className="tile"><span className="tile-num">{log.length}</span><span className="tile-label">{counted}</span></div>
            </div>
          )}

          <div className="card game-moves" ref={movesRef}>
            <p className="small game-text">
              {shown.length === 0 && <span className="muted">The moves appear here.</span>}
              {shown.map((m) => {
                const mm = m.ply > g.start_ply ? moment(m.ply) : undefined;
                const cls = [m.ply === shownAt ? "cur" : "", m.ply <= g.start_ply ? "book" : "", mm?.key ? "key-move" : "",
                  mm?.symbol.includes("?") ? "bad-ink" : ""].join(" ");
                return (
                  <span key={m.ply} className={cls} role="button" tabIndex={0} style={{ cursor: "pointer" }}
                    onClick={() => setView(m.ply >= cur && !over ? null : m.ply)} title="See this position">
                    {m.ply % 2 ? `${Math.ceil(m.ply / 2)}.` : ""}{m.san}{mm?.symbol ?? ""}{" "}
                  </span>
                );
              })}
            </p>
          </div>

          {view !== null ? (
            <div className="banner">
              <strong>{view > 0 ? `After ${label(view, g.moves[view - 1].san)}${moment(view)?.symbol ?? ""}` : "Start"}</strong>
              <span className="small muted">← → to step through{over ? " the game" : " the moves so far"}.</span>
              {!over && <button className="primary" onClick={() => setView(null)}>Back to the game</button>}
            </div>
          ) : over ? (
            <GameOver g={g} log={log} notes={notes} saved={saved} onView={setView} onExit={onExit} />
          ) : !begun ? null : myTurn ? (
            <>
              <h2 style={{ margin: 0 }}>{mode === "key" && km?.key ? "Key moment: " : "Your guess: "}what did {side === "white" ? g.white : g.black} play?</h2>
              <div className="row">
                {busy && <span className="muted">Checking…</span>}
                {km?.kind && !hint && <button className="link small" onClick={() => setHint(true)}>Hint</button>}
                <button className="link small" onClick={skip}>Show the move</button>
              </div>
              {hint && km?.kind && <p className="hint small">{KIND_HINT[km.kind]}</p>}
            </>
          ) : st === "wait" ? <p className="muted">The engine is looking at this position…</p>
            : <p className="muted">{mineAt(cur) ? "A quiet move: it plays itself." : `${side === "white" ? g.black : g.white} is moving…`}</p>}

          {last && view === null && !over && <GuessBanner last={last} />}

          <div className="card notes-card">
            <h3>{g.history ? "Key moments" : "Notes"}</h3>
            {recentNotes.length === 0 ? <p className="small muted">{g.history
              ? "Notes on the famous moments appear once each move is played."
              : "Engine notes (tactics, only moves, mistakes) and notes on activity, structure and exchanges appear as the moves are played."}</p> : (
              <ul className="notes">
                {recentNotes.map((m) => (
                  <li key={m.ply}><strong>{label(m.ply, m.san)}{moment(m.ply)?.symbol ?? ""}</strong>{" "}
                    {allNotes(m.ply).map((x, i) => <span key={i} className="note"><span className="badge">{THEME_NAME[x.theme] ?? x.theme}</span> {x.text} </span>)}
                    {view !== null && allNotes(m.ply).length === 0 && <span className="small muted">No notes on this move.</span>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}

function GuessBanner({ last }: { last: MasterGuess & { ply: number } }) {
  return (
    <div className={`banner ${last.exact || last.better ? "good" : last.points ? "" : "bad"}`}>
      <strong>{last.exact ? `✓ ${last.master_san}: exactly the master's move`
        : last.better ? `★ ${last.guess_san} is better than the master's ${last.master_san}`
        : last.points ? `≈ ${last.guess_san} is about as good as ${last.master_san}`
        : `✗ You: ${last.guess_san}. Master: ${last.master_san}`}</strong>
      {!last.exact && last.diff !== null && (
        <span className="small">Engine: the master's move keeps {Math.round(last.master_win ?? 0)}% for that side, yours {Math.round(last.guess_win ?? 0)}%
          {last.diff > 0 ? ` (−${Math.round(last.diff)}%)` : ""}.{last.best_san && !last.better ? ` Engine's choice: ${last.best_san}.` : ""}</span>
      )}
      {last.refutation && <span className="small">After your move: <strong>{last.refutation}</strong>.</span>}
    </div>
  );
}

function GameOver({ g, log, notes, saved, onView, onExit }: {
  g: MasterGame; log: Logged[]; notes: MasterNotes | null; saved: { counted: boolean } | null;
  onView: (ply: number) => void; onExit: () => void;
}) {
  const slips = Object.entries(notes?.moves ?? {}).filter(([, m]) => m.symbol.includes("?"))
    .map(([p, m]) => ({ ply: Number(p), m })).sort((a, b) => a.ply - b.ply);
  const keyLog = log.filter((x) => x.key);
  return (
    <div className="card">
      <h2 style={{ marginTop: 0 }}>Game over: {g.result}</h2>
      <p className="small">{saved?.counted ? "Saved, and counted as a master game on your plan." : "Saved."}
        {keyLog.length > 0 && ` Key moments: ${keyLog.filter((x) => x.exact || x.better || x.points).length} of ${keyLog.length} right or close.`}</p>
      {keyLog.length > 0 && (
        <>
          <h3>Your key moments</h3>
          <ul className="plain small">
            {keyLog.map((x) => {
              const m = g.moves[x.ply - 1];
              return (
                <li key={x.ply}><button className="link" onClick={() => onView(x.ply - 1)}>{label(x.ply, m.san)}</button>{" "}
                  {x.exact ? "✓ found" : x.better ? `★ ${x.guess} (better)` : x.points ? `≈ ${x.guess}` : `✗ ${x.guess}`}</li>
              );
            })}
          </ul>
        </>
      )}
      {slips.length > 0 && (
        <>
          <h3>Where the game turned</h3>
          <ul className="plain small">
            {slips.map(({ ply, m }) => (
              <li key={ply}><button className="link" onClick={() => onView(ply - 1)}>{label(ply, g.moves[ply - 1].san)}{m.symbol}</button>{" "}
                <span className="muted">better: {m.best_san} (−{Math.round(m.loss)}%)</span></li>
            ))}
          </ul>
        </>
      )}
      <div className="row">
        <NextGameButton current={g.id} theme={g.theme} />
        <button onClick={onExit}>{g.history ? "Back to history" : "Back to themes"}</button>
      </div>
    </div>
  );
}

/** White's winning chances move by move (only as far as the game has gone), with the slips marked. */
function EvalCurve({ curve, total, startPly, marks, view, onPick }: {
  curve: (number | null)[]; total: number; startPly: number; marks: Record<string, MasterMoment>;
  view: number | null; onPick: (ply: number) => void;
}) {
  const W = 400, H = 56;
  const x = (k: number) => (total <= 1 ? 0 : (k / (total - 1)) * W);
  const y = (w: number) => H - (w / 100) * H;
  const pts = curve.map((w, k) => (w === null ? null : `${x(k).toFixed(1)},${y(w).toFixed(1)}`)).filter(Boolean);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img" aria-label="Evaluation curve (White's chances)"
      style={{ display: "block", marginTop: ".5rem", cursor: "pointer" }}
      onClick={(e) => {
        const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
        const k = Math.round(((e.clientX - r.left) / r.width) * (total - 1));
        if (k < curve.length) onPick(startPly + k + 1);
      }}>
      <rect x={0} y={0} width={W} height={H / 2} fill="var(--surface-2, rgba(255,255,255,.06))" />
      <line x1={0} x2={W} y1={H / 2} y2={H / 2} stroke="currentColor" strokeOpacity={0.25} />
      <polyline points={pts.join(" ")} fill="none" stroke="var(--accent, #3b82f6)" strokeWidth={2} />
      {curve.map((w, k) => {
        const m = marks[String(startPly + k + 1)];
        if (w === null || !m || !m.symbol.includes("?")) return null;
        return <circle key={k} cx={x(k)} cy={y(w)} r={3.5} fill={m.symbol === "??" ? "#d9483b" : "#e0a030"} />;
      })}
      {view !== null && view > startPly && view - startPly - 1 < curve.length && (
        <line x1={x(view - startPly - 1)} x2={x(view - startPly - 1)} y1={0} y2={H} stroke="currentColor" strokeOpacity={0.6} />
      )}
    </svg>
  );
}

/** Go straight to the next master game of the theme that hasn't been studied yet. */
function NextGameButton({ current, theme }: { current: string; theme: string }) {
  const [nextId, setNextId] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (theme.startsWith("history-")) {     // history: the next game not studied yet, this unit first
      fetch("/api/history").then((r) => r.json()).then((d: { units: { key: string; games: { id: string; studied: boolean }[] }[] }) => {
        const all = d.units.flatMap((u) => u.games);
        const i = all.findIndex((x) => x.id === current);
        const after = [...all.slice(i + 1), ...all.slice(0, Math.max(0, i))];
        setNextId((after.find((x) => !x.studied) ?? null)?.id ?? null);
      }).catch(() => setNextId(null));
      return;
    }
    api.themes().then((d) => {
      const list = d.themes.find((t) => t.id === theme)?.masters ?? [];
      const i = list.findIndex((m) => m.id === current);
      const after = [...list.slice(i + 1), ...list.slice(0, Math.max(0, i))];
      setNextId((after.find((m) => !m.finished) ?? after[0])?.id ?? null);
    }).catch(() => setNextId(null));
  }, [current, theme]);
  if (!nextId) return null;
  return <a className="button primary" href={theme.startsWith("history-") ? `#/history/game/${nextId}` : `#/themes/master/${nextId}`}>Next game</a>;
}
