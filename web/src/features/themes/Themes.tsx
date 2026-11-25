import { useCallback, useEffect, useState } from "react";
import { api, type ThemeAttemptResult, type ThemeExample, type ThemeInfo } from "../../api";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { PieceBoard, type BoardArrow } from "../../components/PieceBoard";
import { formatTc } from "../../filters";
import { GuessGame } from "./GuessGame";
import { useResultFlash } from "../../lib/feedback";
import { InlineLoading, PageLoading } from "../../components/Loading";

// #/themes, #/themes/<theme>, #/themes/<theme>/practice/<kind>, #/themes/master/<game id>
type View = { theme: string | null; practice: string | null; master: string | null };
function parse(): View {
  const parts = window.location.hash.replace(/^#\/themes\/?/, "").split("/").filter(Boolean);
  if (parts[0] === "master") return { theme: null, practice: null, master: parts[1] ?? null };
  return { theme: parts[0] ?? null, practice: parts[1] === "practice" ? parts[2] ?? "" : null, master: null };
}

const HINTS: Record<string, string> = {
  worst_piece: "Which of your pieces does the least? Find it a better square.",
  rook: "Where would a rook be more active: an open file, a half-open file, the 7th rank?",
  development: "Pieces still at home don't fight. Which one comes out?",
  pawn_break: "Which pawn move challenges the opponent's chain and opens lines?",
  passed: "Passed pawns must be pushed. How?",
  weakened: "Keep your pawns healthy: what's a move that doesn't create a weakness?",
  trade_ahead: "When ahead, simplify. Which trade helps?",
  bad_trade: "Not every trade is good. What's better than the trade you made?",
  convert: "You're winning. What's the calm move that keeps control?",
  patience: "No need to force matters. Look for a quiet, improving move.",
};

export function Themes() {
  const [view, setView] = useState<View>(parse);
  const [data, setData] = useState<{ themes: ThemeInfo[]; week: number; has_token: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = useCallback(() => api.themes().then(setData).catch(() => setData(null)), []);
  useEffect(() => {
    const on = () => setView(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  // (re)load whenever we land on a theme page or a practice page, including from a direct link or reload
  useEffect(() => { if (!view.master) load(); }, [view.practice, view.master, view.theme, load]);

  if (view.master) return <GuessGame id={view.master} onExit={() => history.back()} />;
  if (!data) return <PageLoading label="Loading themes…" />;
  const current = data.themes.find((t) => t.week === data.week);
  const themeId = view.theme ?? current?.id ?? data.themes[0].id;
  const t = data.themes.find((x) => x.id === themeId) ?? data.themes[0];
  if (view.practice !== null) return <Practice theme={t} kind={view.practice || null} onExit={() => { window.location.hash = `#/themes/${t.id}`; }} />;

  const fetchMasters = async () => {
    setBusy("Loading master games from Lichess…"); setMsg(null);
    try {
      const r = await api.fetchMasters(t.id);
      setMsg(r.added ? `Added ${r.added} games.` : "No new games found.");
      await load();
    } catch {
      setMsg("Couldn't reach the Lichess masters database.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Positional themes</h1>
          <p className="muted">
            Weeks 5–8 of your plan: one theme a week, with examples from your own games and master games in your
            repertoire played as guess-the-move.
            {data.week < 5 ? ` You're in week ${data.week}; this phase starts in week 5, but you can start early.` : ""}
          </p>
        </div>
      </header>
      <div className="tabs" role="tablist">
        {data.themes.map((x) => (
          <button key={x.id} role="tab" aria-selected={x.id === t.id} onClick={() => { window.location.hash = `#/themes/${x.id}`; }}>
            Week {x.week} · {x.title}{x.week === data.week ? " (this week)" : ""}
          </button>
        ))}
      </div>
      <p className="hint" style={{ marginTop: "0.8rem" }}><strong>{t.title}:</strong> {t.focus}.</p>

      <div className="report-grid">
        <div className="card">
          <h2>From your games</h2>
          <p className="small muted">Positions where the engine's move shows the theme and you played something else. Find
            the move; the explanation follows.</p>
          <ul className="theme-kinds">
            {t.kinds.map((k) => (
              <li key={k.kind}>
                <div>
                  <strong>{k.label}</strong> <span className="muted small">{k.n} positions</span>
                  {k.tried > 0 && <span className="small"> · {k.correct}/{k.tried} right</span>}
                </div>
                <a className={`button${k.n ? "" : " disabled"}`} href={k.n ? `#/themes/${t.id}/practice/${k.kind}` : undefined}>Practice</a>
              </li>
            ))}
          </ul>
          <a className="button primary" href={`#/themes/${t.id}/practice/`}>Practice a mix</a>
        </div>

        <div className="card">
          <h2>Master games: guess the move</h2>
          <p className="small muted">
            Top games from {t.starts.map((s) => s.name).join(" and ")}: positions from your Caro-Kann / Slav that show
            this theme. Guess {"Black's"} moves (your side); notes point out the theme as it happens. Guessing 20 moves
            or to the end counts as a master game for your plan.
          </p>
          {t.masters.length === 0 ? (
            data.has_token ? (
              <button className="primary" disabled={!!busy} onClick={fetchMasters}>{busy ?? "Load master games"}</button>
            ) : <p className="callout small">Add LICHESS_TOKEN to .env to load master games.</p>
          ) : (
            <table className="table compact">
              <thead><tr><th>Game</th><th>Line</th><th>Year</th><th>Result</th><th>You</th></tr></thead>
              <tbody>
                {t.masters.map((g) => (
                  <tr key={g.id} className="clickable-row" onClick={() => { window.location.hash = `#/themes/master/${g.id}`; }}>
                    <td><strong>{g.white}</strong> – <strong>{g.black}</strong></td>
                    <td className="small">{g.start_name}</td>
                    <td>{g.year}</td>
                    <td>{g.winner === "white" ? "1–0" : g.winner === "black" ? "0–1" : "½–½"}</td>
                    <td>{g.finished ? <span className="badge good">✓ {g.best}%</span> : g.best !== null ? `${g.best}%` : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {msg && <p className="small muted">{msg}</p>}
          {t.masters.length > 0 && data.has_token && (
            <button className="link small" disabled={!!busy} onClick={fetchMasters}>{busy ?? "Look for more games"}</button>
          )}
        </div>
      </div>
    </section>
  );
}

function Practice({ theme, kind, onExit }: { theme: ThemeInfo; kind: string | null; onExit: () => void }) {
  const [ex, setEx] = useState<ThemeExample | null>(null);
  const [res, setRes] = useState<ThemeAttemptResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState({ n: 0, ok: 0 });
  const [analysing, setAnalysing] = useState(false);
  const flashCls = useResultFlash(res ? res.correct : null);
  const next = useCallback(() => {
    setRes(null); setEx(null); setAnalysing(false);
    api.themeExample(theme.id, kind).then(setEx).catch(() => setEx(null));
  }, [theme.id, kind]);
  useEffect(next, [next]);

  if (!ex) return <PageLoading label="Loading a position…" board />;
  const play = async (uci: string) => {
    if (busy || res) return;
    setBusy(true);
    try {
      const r = await api.themeAttempt(ex.id, uci);
      setRes(r);
      setDone((d) => ({ n: d.n + 1, ok: d.ok + (r.correct ? 1 : 0) }));
    } finally {
      setBusy(false);
    }
  };
  const arrows: BoardArrow[] = res ? [
    { from: res.best_uci.slice(0, 2), to: res.best_uci.slice(2, 4), kind: "good" },
    ...(res.played_uci !== res.best_uci ? [{ from: res.played_uci.slice(0, 2), to: res.played_uci.slice(2, 4), kind: "bad" as const }] : []),
  ] : [];
  const g = ex.game;
  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>{theme.title}: {ex.label}</h1>
          <p className="muted small">{done.n ? `${done.ok}/${done.n} right this session` : "Positions from your games"}</p>
        </div>
        <button onClick={onExit}>Back to {theme.title}</button>
      </header>
      {analysing && res ? (
        <AnalysisBoard id={ex.id} startFen={ex.fen} base={[res.best_uci]} extra={res.played_uci !== res.best_uci ? [[res.played_uci]] : []}
          orientation={ex.color} onClose={() => setAnalysing(false)}>
          <div className={`banner ${res.correct ? "good" : "bad"}`}>
            <strong>{res.correct ? `✓ ${res.san}` : `✗ ${res.san}`} · engine: {res.best_san} · game: {res.played_san}</strong>
            <span className="small">{res.note}</span>
            <div className="row"><button className="primary" onClick={next}>Next position</button></div>
          </div>
        </AnalysisBoard>
      ) : (
      <div className="study">
        <div className={`study-board ${flashCls}`}>
            <PieceBoard drawable id={`th-${ex.id}`} fen={ex.fen} orientation={ex.color} movableColor={ex.color} askPromotion
              arrows={arrows} lastMove={ex.last_move?.uci ?? null} onMove={!res && !busy ? play : undefined} />
          <p className="small muted">From your game vs {g.opponent}{g.opp_elo ? ` (${g.opp_elo})` : ""} · {g.date} · {formatTc(g.time_control)}.
            {ex.last_move && <> Their last move: <strong>{ex.last_move.label}</strong>.</>}</p>
        </div>
        <aside className="study-side">
          <h2 style={{ margin: 0 }}>{ex.color === "white" ? "White" : "Black"} to move</h2>
          <p className="prompt">{HINTS[ex.kind] ?? "Find the engine's move."}</p>
          {busy && <InlineLoading label="Checking…" />}
          {res && (
            <div className={`banner ${res.correct ? "good" : "bad"}`}>
              <strong>{res.correct ? (res.exact ? `✓ ${res.san}: the engine's move` : `✓ ${res.san} works too`) : `✗ ${res.san} isn't it`}</strong>
              <span>{res.note}</span>
              <span className="small">Engine: <strong>{res.best_san}</strong> (green). In the game you played {res.played_san} (red),
                which cost {Math.round(res.game_loss)}%.{!res.correct && res.loss >= 1 ? ` Your move here: −${Math.round(res.loss)}%.` : ""}</span>
              <div className="row">
                <button className="primary" onClick={next} autoFocus>Next position</button>
                {!analysing && <button onClick={() => setAnalysing(true)}>Analyse other lines</button>}
                <a className="small" href={`#/games/${ex.game_id}`}>Open the game</a>
              </div>
            </div>
          )}
        </aside>
      </div>
      )}
    </section>
  );
}
