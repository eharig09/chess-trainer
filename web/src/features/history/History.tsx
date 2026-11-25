// History track (section 7 of my plan): seven eras, famous games as guess-the-move, and my own answer to
// "what changed in chess thinking?" for each era.
// URL: #/history | #/history/game/<id>
import { useCallback, useEffect, useState } from "react";
import { shortDate } from "../../lib/format";
import { GuessGame } from "../themes/GuessGame";
import { PageLoading } from "../../components/Loading";

interface HGame {
  id: string; white: string; black: string; event: string; year: number; result: string; guess: "white" | "black";
  why: string; plies: number; studied: boolean; score: number | null; last: string | null;
}
interface Unit {
  n: number; key: string; title: string; people: string; intro: string; changed: string[]; question: string;
  games: HGame[]; note: string; note_updated: string | null; done: boolean;
}
interface Overview { units: Unit[]; current: string; last_session: string | null; next_due: string; every_days: number; sessions: number }

const parse = () => {
  const parts = window.location.hash.replace(/^#\/history\/?/, "").split("/").filter(Boolean);
  return parts[0] === "game" && parts[1] ? parts[1] : null;
};

export function ChessHistory() {
  const [gameId, setGameId] = useState<string | null>(parse);
  useEffect(() => {
    const on = () => { setGameId(parse()); window.scrollTo({ top: 0 }); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  if (gameId) return <GuessGame key={gameId} id={gameId} onExit={() => { window.location.hash = "#/history"; }} />;
  return <Track />;
}

function Track() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    fetch("/api/history").then((r) => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: Overview) => { setOv(d); setOpen((o) => (o.size ? o : new Set([d.current]))); })
      .catch(() => setError("Couldn't load the history track."));
  }, []);
  useEffect(load, [load]);

  if (error) return <section className="page"><p className="callout">{error}</p></section>;
  if (!ov) return <PageLoading label="Loading…" />;

  const today = new Date().toISOString().slice(0, 10);
  const days = Math.round((new Date(ov.next_due).getTime() - new Date(today).getTime()) / 86400000);
  const toggle = (k: string) => setOpen((o) => { const n = new Set(o); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const done = ov.units.filter((u) => u.done).length;

  return (
    <section className="page wide history">
      <header className="page-head">
        <div>
          <h1>Chess history</h1>
          <p className="muted">Section 7 of your plan: about 30 minutes every other week. Study each era through famous games
            (guess the winner's moves), then explain in your own words what changed in chess thinking.</p>
        </div>
        <div className={`history-due${days <= 0 ? " due" : ""}`}>
          <strong>{days <= 0 ? "A session is due" : `Next session in ${days} day${days === 1 ? "" : "s"}`}</strong>
          <span className="small muted">{ov.last_session ? `last: ${shortDate(ov.last_session)}` : "not started yet"} · {done}/7 eras done</span>
        </div>
      </header>

      <ol className="timeline">
        {ov.units.map((u) => {
          const isOpen = open.has(u.key);
          const studied = u.games.filter((g) => g.studied).length;
          return (
            <li key={u.key} className={`era${u.done ? " done" : ""}${u.key === ov.current ? " current" : ""}`}>
              <button className="era-head" aria-expanded={isOpen} onClick={() => toggle(u.key)}>
                <span className="era-no">{u.done ? "✓" : u.n}</span>
                <span className="era-title">
                  <strong>{u.title}</strong>
                  <span className="small muted">{u.people}</span>
                </span>
                <span className="small muted era-status">
                  {studied}/{u.games.length} games{u.note ? " · answer written" : ""}
                </span>
              </button>
              {isOpen && <UnitBody u={u} onSaved={load} />}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function UnitBody({ u, onSaved }: { u: Unit; onSaved: () => void }) {
  const [text, setText] = useState(u.note);
  const [saved, setSaved] = useState(false);
  const save = async () => {
    if (text.trim() === u.note.trim()) return;
    await fetch(`/api/history/${u.key}/note`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    setSaved(true);
    onSaved();
  };
  return (
    <div className="era-body">
      <p>{u.intro}</p>
      <h3>What changed in chess thinking</h3>
      <ul className="plain">{u.changed.map((c) => <li key={c}>{c}</li>)}</ul>

      <h3>Famous games</h3>
      <div className="hgames">
        {u.games.map((g) => (
          <article key={g.id} className={`hgame${g.studied ? " studied" : ""}`}>
            <div className="hgame-main">
              <strong>{g.white} – {g.black}</strong>
              <span className="small muted">{g.event}, {g.year} · {g.result} · {Math.ceil(g.plies / 2)} moves</span>
              <span className="small">{g.why}</span>
            </div>
            <div className="hgame-side">
              {g.studied && <span className="badge good">✓ studied{g.score !== null ? ` · ${Math.round(100 * g.score)}%` : ""}</span>}
              <a className={`button${g.studied ? "" : " primary"}`} href={`#/history/game/${g.id}`}>
                Guess {g.guess === "white" ? "White" : "Black"}'s moves ▶
              </a>
            </div>
          </article>
        ))}
      </div>

      <h3>Your answer</h3>
      <p className="small">{u.question}</p>
      <textarea className="lesson-input" rows={4} value={text} onChange={(e) => { setText(e.target.value); setSaved(false); }} onBlur={save}
        placeholder="In a few sentences: what changed in chess thinking in this era, and what does it mean for your own games?" />
      {saved && <span className="small good-ink">Saved</span>}
    </div>
  );
}
