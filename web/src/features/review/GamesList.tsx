import { useEffect, useState } from "react";
import { api, type GameListRow } from "../../api";
import { formatTc } from "../../filters";
import { shortDate } from "../../lib/format";
import { GameReview } from "./GameReview";

/** #/games → list, #/games/<id> → review */
export function GamesRoute() {
  const parse = () => window.location.hash.replace(/^#\/games\/?/, "").split("?")[0];
  const plyParam = () => Number(new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("ply")) || null;
  const [id, setId] = useState(parse);
  useEffect(() => {
    const on = () => setId(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return id ? <GameReview key={id} gameId={id} initialPly={plyParam()} /> : <GamesList />;
}

const STATUS: Record<string, { label: string; cls: string }> = {
  done: { label: "✓ Reviewed", cls: "good" },
  revealed: { label: "Engine shown: lesson to write", cls: "due" },
  notes: { label: "Notes started", cls: "" },
};

export function GamesList() {
  const [filter, setFilter] = useState<"all" | "serious" | "todo">("all");
  const [rows, setRows] = useState<GameListRow[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    setRows(null);
    api.games({ serious: filter === "serious", unreviewed: filter === "todo", limit: 80 })
      .then(setRows).catch(() => setError(true));
  }, [filter]);

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Games</h1>
          <p className="muted">
            Review a game the way your plan says: your own notes first, then the engine to test your reasoning, then one
            lesson.
          </p>
        </div>
        <div className="seg">
          <button aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All</button>
          <button aria-pressed={filter === "serious"} onClick={() => setFilter("serious")}>Serious (15+10+)</button>
          <button aria-pressed={filter === "todo"} onClick={() => setFilter("todo")}>Not reviewed</button>
        </div>
      </header>
      {error && <p className="callout">Couldn't load games.</p>}
      {rows && (
        <table className="table">
          <thead>
            <tr><th>Date</th><th>Time control</th><th>Opponent</th><th>Opening</th><th>Result</th><th>Review</th><th /></tr>
          </thead>
          <tbody>
            {rows.map((g) => {
              const st = g.review_status ? STATUS[g.review_status] : null;
              return (
                <tr key={g.id} className="clickable-row" onClick={() => { window.location.hash = `#/games/${g.id}`; }}>
                  <td className="date">{shortDate(g.date)}</td>
                  <td className="nowrap">{formatTc(g.time_control)} <span className="muted small">{g.speed}</span>{g.serious ? <span className="tag info">serious</span> : null}</td>
                  <td>{g.opponent} {g.opp_elo ? <span className="muted small">({g.opp_elo})</span> : null} <span className="muted small">· {g.my_color}</span></td>
                  <td className="small">{g.opening ?? "–"}</td>
                  <td className={`result-cell ${g.result === "win" ? "good-ink" : g.result === "loss" ? "bad-ink" : "muted"}`}>{g.result}{g.termination === "Time forfeit" ? <span className="muted small"> (time)</span> : null}</td>
                  <td>{st ? <span className={`badge nowrap ${st.cls}`}>{st.label}</span> : <span className="muted small">–</span>}</td>
                  <td className="nowrap">
                    <a href={`#/games/${g.id}`} onClick={(e) => e.stopPropagation()}
                      className={g.serious && g.review_status !== "done" ? "button primary small-btn" : ""}>
                      {g.review_status === "done" ? "Open" : "Review"} →
                    </a>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {rows && rows.length === 0 && <p className="muted">Nothing here.</p>}
    </section>
  );
}
