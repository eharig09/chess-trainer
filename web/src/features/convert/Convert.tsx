// Winning positions from my games that I didn't win: convert them against the engine (played with the endgame
// coach: it defends with the engine and stops me when a move throws the win away).
import { useEffect, useState } from "react";
import type { StudyProgress } from "../../api";
import { shortDate } from "../../lib/format";
import { PageLoading } from "../../components/Loading";

interface Pos {
  id: string; game_id: string; ply: number; date: string; opponent: string; color: string; speed: string; result: string;
  termination: string; lead: number; win: number; move_no: number; summary: string;
  slip: { ply: number; label: string; best: string | null; win_after: number } | null;
  progress: StudyProgress; mastered: boolean; due: boolean;
}

const study = (id: string, mode: "train" | "test") => `#/endgames/study/${encodeURIComponent(id)}?mode=${mode}`;

function status(p: Pos): { label: string; cls: string } {
  const pr = p.progress;
  if (p.mastered) return { label: "✓ Mastered", cls: "good" };
  if (p.due) return { label: "Due for a test", cls: "due" };
  if ((pr.test_passes ?? 0) > 0) return { label: "Converted in a test", cls: "good" };
  if ((pr.train_wins ?? 0) > 0) return { label: "Converted with the coach", cls: "" };
  if ((pr.train_attempts ?? 0) + (pr.test_attempts ?? 0) > 0) return { label: "Tried", cls: "" };
  return { label: "New", cls: "muted" };
}

export function Convert() {
  const [list, setList] = useState<Pos[] | null>(null);
  const [speed, setSpeed] = useState<"all" | "rapid" | "blitz">("rapid");
  const [error, setError] = useState(false);
  useEffect(() => { fetch("/api/endgames/conversion").then((r) => r.json()).then(setList).catch(() => setError(true)); }, []);

  if (error) return <section className="page"><p className="callout">Couldn't load the positions.</p></section>;
  if (!list) return <PageLoading label="Finding the positions…" />;
  const shown = list.filter((p) => speed === "all" || p.speed === speed);
  const done = list.filter((p) => (p.progress.test_passes ?? 0) > 0).length;

  return (
    <section className="page wide convert">
      <header className="page-head">
        <div>
          <h1>Winning positions</h1>
          <p className="muted">Games where you were at least 3 points up for two moves in a row, the engine agreed you were winning, and
            you still didn't win. Play each from that moment against the engine: the coach stops you when a move throws the win
            away, and it counts as converted once you're clearly winning ({list.length} positions · {done} converted in a test).</p>
        </div>
        <div className="seg" role="group" aria-label="Speed">
          {(["rapid", "blitz", "all"] as const).map((s) => (
            <button key={s} aria-pressed={speed === s} onClick={() => setSpeed(s)}>
              {s === "all" ? "All" : s[0].toUpperCase() + s.slice(1)} ({s === "all" ? list.length : list.filter((p) => p.speed === s).length})
            </button>
          ))}
        </div>
      </header>

      <div className="card convert-tips">
        <h3>How to convert</h3>
        <ul className="plain">
          <li>Trade pieces, not pawns: each exchange makes your extra material count for more.</li>
          <li>Check your opponent's threats before every move: their only hope is a tactic.</li>
          <li>Prefer the safe move that keeps the advantage over the flashy one that risks it.</li>
        </ul>
      </div>

      {shown.length === 0 ? <p className="muted">None at this speed.</p> : (
        <div className="study-list">
          {shown.map((p) => {
            const st = status(p);
            return (
              <article key={p.id} className="study-row conv-row">
                <div className="study-main">
                  <div className="study-title">
                    <strong>vs {p.opponent}</strong>
                    <span className="small muted">{shortDate(p.date)} · {p.speed} · you had {p.color} · move {p.move_no}</span>
                  </div>
                  <span className="small">
                    <strong className="good-ink">+{p.lead}</strong> material, {p.win}% win chance ·{" "}
                    <span className="bad-ink">{p.result === "draw" ? "drew" : p.termination === "Time forfeit" ? "lost on time" : "lost"}</span>
                    {p.slip && <> · slipped with <a href={`#/games/${p.game_id}?ply=${p.slip.ply - 1}`}>{p.slip.label}</a>
                      {p.slip.best ? <span className="muted"> (better {p.slip.best})</span> : null}</>}
                  </span>
                </div>
                <span className={`badge ${st.cls}`}>{st.label}</span>
                <div className="row">
                  <a className="button" href={study(p.id, "train")}>Train with coach</a>
                  <a className="button primary" href={study(p.id, "test")}>Test</a>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
