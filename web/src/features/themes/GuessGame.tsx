import { Chess } from "chess.js";
import { useEffect, useRef, useState } from "react";
import { api, type MasterGame, type MasterGuess, type Side } from "../../api";
import { PieceBoard } from "../../components/PieceBoard";
import { useResultFlash } from "../../lib/feedback";
import { PageLoading } from "../../components/Loading";

const label = (ply: number, san: string) => `${Math.ceil(ply / 2)}${ply % 2 ? "." : "..."}${san}`;
const THEME_NAME: Record<string, string> = { activity: "Activity", structure: "Structure", exchanges: "Exchanges", plans: "Plans", history: "Key moment" };
const MIN_GUESSES = 20;

export function GuessGame({ id, onExit }: { id: string; onExit: () => void }) {
  const [g, setG] = useState<MasterGame | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [side, setSide] = useState<Side>("black");
  const [cur, setCur] = useState(0);
  const [last, setLast] = useState<MasterGuess | null>(null);
  const [log, setLog] = useState<{ ply: number; points: number; exact: boolean }[]>([]);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<{ counted: boolean } | null>(null);
  const flashCls = useResultFlash(last ? (last.exact ? true : null) : null, last);
  const timer = useRef<number | null>(null);
  const movesRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = movesRef.current;
    const el = box?.querySelector(".cur") as HTMLElement | null;
    if (box && el) box.scrollTop = el.offsetTop - box.clientHeight / 2;
  }, [cur]);

  useEffect(() => {
    api.masterGame(id).then((x) => { setG(x); setCur(x.start_ply); if (x.guess) setSide(x.guess); }).catch(() => setError("Couldn't load this game from Lichess."));
  }, [id]);

  const n = g?.moves.length ?? 0;
  const mineAt = (i: number) => (g ? ((g.moves[i].ply % 2 === 1) ? "white" : "black") === side : false);

  // the opponent's moves play themselves
  useEffect(() => {
    if (!g || cur >= n || mineAt(cur)) return;
    timer.current = window.setTimeout(() => setCur((c) => c + 1), 650);
    return () => { if (timer.current) window.clearTimeout(timer.current); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [g, cur, side]);

  const points = log.reduce((a, b) => a + b.points, 0);
  const exact = log.filter((x) => x.exact).length;
  const finish = async (finished: boolean) => {
    if (!g || saved || !log.length) return;
    const r = await api.masterFinish(g.id, { side, guessed: log.length, exact, points, max_points: 2 * log.length, finished });
    setSaved({ counted: r.counted });
  };
  useEffect(() => { if (g && cur >= n && log.length) finish(true); }, [cur]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <section className="page"><p className="callout">{error}</p><button onClick={onExit}>Back</button></section>;
  if (!g) return <PageLoading label="Loading the game…" board />;

  let fen: string;
  if (cur < n) fen = g.moves[cur].fen_before;
  else {
    const c = new Chess(g.moves[n - 1].fen_before);
    const u = g.moves[n - 1].uci;
    c.move({ from: u.slice(0, 2), to: u.slice(2, 4), promotion: u[4] });
    fen = c.fen();
  }
  const myTurn = cur < n && mineAt(cur);

  const guess = async (uci: string) => {
    if (!myTurn || busy) return;
    setBusy(true);
    try {
      const r = await api.masterGuess(g.id, g.moves[cur].ply, uci);
      setLast(r);
      setLog((l) => [...l, { ply: g.moves[cur].ply, points: r.points, exact: r.exact }]);
      setCur(cur + 1);
    } finally {
      setBusy(false);
    }
  };
  const skip = () => { setLast(null); setCur(cur + 1); };

  const shown = g.moves.slice(0, cur);
  const recentNotes = shown.filter((m) => m.notes.length && m.ply > g.start_ply).slice(-8).reverse();
  const started = log.length > 0;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>{g.white} – {g.black}</h1>
          <p className="muted small">{g.event} {g.date?.slice(0, 4)} · {g.start_name} · result {g.result}</p>
        </div>
        <div className="row">
          {!started && (
            <div className="seg">
              <button aria-pressed={side === "white"} onClick={() => setSide("white")}>Guess White</button>
              <button aria-pressed={side === "black"} onClick={() => setSide("black")}>Guess Black</button>
            </div>
          )}
          <button onClick={async () => { await finish(cur >= n); onExit(); }}>{started ? "Finish" : "Back"}</button>
        </div>
      </header>

      <div className="study">
        <div className={`study-board ${flashCls}`}>
          <PieceBoard drawable id={`mg-${g.id}`} fen={fen} orientation={side} movableColor={side} askPromotion
            lastMove={cur > 0 ? g.moves[cur - 1].uci : null} onMove={myTurn && !busy ? guess : undefined} />
        </div>

        <aside className="study-side">
          {g.history && (
            <p className="hint small"><strong>{g.history.unit_title}.</strong> {g.history.why}</p>
          )}
          <div className="tiles compact">
            <div className="tile"><span className="tile-num">{log.length ? Math.round((100 * points) / (2 * log.length)) : 0}%</span>
              <span className="tile-label">score ({points}/{2 * log.length})</span></div>
            <div className="tile"><span className="tile-num">{exact}</span><span className="tile-label">exact guesses</span></div>
            <div className="tile"><span className="tile-num">{log.length}</span>
              <span className="tile-label">{log.length >= MIN_GUESSES ? "✓ counts for your plan" : `of ${MIN_GUESSES} to count (or finish the game)`}</span></div>
          </div>

          <div className="card game-moves" ref={movesRef}>
            <p className="small game-text">
              {shown.length === 0 && <span className="muted">The moves appear here.</span>}
              {shown.map((m) => (
                <span key={m.ply} className={m.ply === cur ? "cur" : m.ply <= g.start_ply ? "book" : ""}>
                  {m.ply % 2 ? `${Math.ceil(m.ply / 2)}.` : ""}{m.san}{" "}
                </span>
              ))}
            </p>
          </div>

          {cur >= n ? (
            <div className="banner good">
              <strong>Game over: {g.result}</strong>
              <span>{saved?.counted ? "Saved, and counted as a master game on your plan." : "Saved."}</span>
              <div className="row">
                <NextGameButton current={g.id} theme={g.theme} />
                <button onClick={onExit}>{g.history ? "Back to history" : "Back to themes"}</button>
              </div>
            </div>
          ) : myTurn ? (
            <>
              <h2 style={{ margin: 0 }}>Your guess: what did {side === "white" ? g.white : g.black} play?</h2>
              <p className="small muted">Exact match: 2 points. Within 3% of the master's move (engine): 1 point.</p>
              <div className="row">
                {busy && <span className="muted">Checking…</span>}
                <button className="link small" onClick={skip}>Show the move</button>
              </div>
            </>
          ) : <p className="muted">{side === "white" ? g.black : g.white} is moving…</p>}

          {last && (
            <div className={`banner ${last.exact ? "good" : last.points ? "" : "bad"}`}>
              <strong>{last.exact ? `✓ ${last.master_san}: exactly the master's move` : last.points
                ? `≈ ${last.guess_san} is about as good as ${last.master_san}` : `✗ You: ${last.guess_san}. Master: ${last.master_san}`}</strong>
              {!last.exact && last.diff !== null && (
                <span className="small">Engine: the master's move keeps {Math.round(last.master_win ?? 0)}% for that side, yours {Math.round(last.guess_win ?? 0)}%
                  {last.diff > 0 ? ` (−${Math.round(last.diff)}%)` : ""}.</span>
              )}
            </div>
          )}

          <div className="card notes-card">
            <h3>{g.history ? "Key moments" : "Theme notes"}</h3>
            {recentNotes.length === 0 ? <p className="small muted">{g.history
              ? "Notes on the famous moments appear once each move is played."
              : "Notes on piece activity, pawn structure and exchanges appear as the moves are played."}</p> : (
              <ul className="notes">
                {recentNotes.map((m) => (
                  <li key={m.ply}><strong>{label(m.ply, m.san)}</strong>{" "}
                    {m.notes.map((x, i) => <span key={i} className="note"><span className="badge">{THEME_NAME[x.theme] ?? x.theme}</span> {x.text} </span>)}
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
