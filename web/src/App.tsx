import { useEffect, useState } from "react";
import { api, type GamesSummary, type Meta, type WDL } from "./api";
import { FilterBar, FilterProvider, useFilterKey, useFilters } from "./filters";
import { Endgames } from "./features/endgames/Endgames";
import { Openings } from "./features/openings/Openings";
import { PlanHub } from "./features/plan/PlanHub";
import { GamesRoute } from "./features/review/GamesList";
import { Journal } from "./features/review/Journal";
import { SquareTrainer } from "./features/squares/SquareTrainer";

type Route = "plan" | "games" | "journal" | "overview" | "squares" | "openings" | "tactics" | "endgames";

const NAV: { id: Route; label: string; ready: boolean }[] = [
  { id: "plan", label: "My plan", ready: true },
  { id: "games", label: "Games", ready: true },
  { id: "journal", label: "Error journal", ready: true },
  { id: "overview", label: "Overview", ready: true },
  { id: "squares", label: "Squares", ready: true },
  { id: "openings", label: "Openings", ready: true },
  { id: "tactics", label: "Tactics", ready: false },
  { id: "endgames", label: "Endgames", ready: true },
];

const routeFromHash = (): Route => {
  const h = window.location.hash.replace("#/", "").split(/[/?]/)[0] as Route;
  return NAV.some((n) => n.id === h) ? h : "plan";
};

function useMeta() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    let alive = true;
    const load = () =>
      api.meta().then((m) => { if (alive) { setMeta(m); setOffline(false); } }).catch(() => alive && setOffline(true));
    load();
    const id = window.setInterval(load, 15000); // keeps engine progress fresh
    return () => { alive = false; window.clearInterval(id); };
  }, []);
  return { meta, offline };
}

export default function App() {
  const [route, setRoute] = useState<Route>(routeFromHash);
  useEffect(() => {
    const on = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const { meta, offline } = useMeta();

  return (
    <FilterProvider>
      <div className="shell">
        <nav className="nav">
          <div className="brand">♞ Trainer</div>
          {NAV.map((n) => (
            <a key={n.id} href={`#/${n.id}`} aria-current={route === n.id ? "page" : undefined}>
              {n.label}
              {!n.ready && <small className="soon">soon</small>}
            </a>
          ))}
          <div className="nav-foot">
            {offline ? (
              <span className="muted small">API offline</span>
            ) : meta ? (
              <EngineProgress engine={meta.engine} compact />
            ) : null}
          </div>
        </nav>
        <main>
          {route === "plan" && <PlanHub />}
          {route === "games" && <GamesRoute />}
          {route === "journal" && <Journal />}
          {route === "overview" && <Overview meta={meta} />}
          {route === "squares" && <SquareTrainer />}
          {route === "openings" && <Openings meta={meta} />}
          {route === "tactics" && (
            <ComingSoon title="Tactics" meta={meta} items={[
              "Puzzles from your own games: tactics you missed, and tactics you let your opponent play.",
              "Tagged by theme (fork, pin, back-rank…) with your miss rate for each theme.",
              "Split by time left on the clock, game phase, and blitz vs rapid.",
            ]} />
          )}
          {route === "endgames" && <Endgames />}
        </main>
      </div>
    </FilterProvider>
  );
}

function EngineProgress({ engine, compact }: { engine: Meta["engine"]; compact?: boolean }) {
  const done = engine.done >= engine.total;
  return (
    <div className={compact ? "engine compact" : "engine"}>
      <div className="engine-label">
        <span>{done ? "Engine analysis complete" : "Engine analysis"}</span>
        <span className="num">{engine.pct}%</span>
      </div>
      <div className="progress" role="progressbar" aria-valuenow={engine.pct} aria-valuemin={0} aria-valuemax={100}>
        <div style={{ width: `${engine.pct}%` }} />
      </div>
      {!compact && (
        <span className="muted small">
          {engine.done.toLocaleString()} of {engine.total.toLocaleString()} positions
        </span>
      )}
    </div>
  );
}

function Overview({ meta }: { meta: Meta | null }) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [summary, setSummary] = useState<GamesSummary | null>(null);
  useEffect(() => {
    api.gamesSummary(filters).then(setSummary).catch(() => setSummary(null));
  }, [key]);

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Overview</h1>
          <p className="muted">
            {meta ? `${meta.games} games, ${meta.date_min} to ${meta.date_max}` : "Loading…"}. The filters
            below apply to every report.
          </p>
        </div>
      </header>
      <FilterBar meta={meta} />
      {summary && (
        <div className="tiles">
          <ResultTile label="As White" wdl={summary.white} />
          <ResultTile label="As Black" wdl={summary.black} />
        </div>
      )}
      {meta && <EngineProgress engine={meta.engine} />}
    </section>
  );
}

function ResultTile({ label, wdl }: { label: string; wdl: WDL }) {
  const n = wdl.win + wdl.draw + wdl.loss;
  const score = n ? Math.round((100 * (wdl.win + wdl.draw / 2)) / n) : null;
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-num">{score === null ? "–" : `${score}%`}</span>
      <span className="muted small">
        {n} games · {wdl.win}W {wdl.draw}D {wdl.loss}L
      </span>
    </div>
  );
}

function ComingSoon({ title, items, meta }: { title: string; items: string[]; meta: Meta | null }) {
  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>{title}</h1>
          <p className="muted">Not built yet. It needs the engine analysis, which is still running in the background.</p>
        </div>
      </header>
      {meta && <EngineProgress engine={meta.engine} />}
      <h3>What's planned</h3>
      <ul className="plain">{items.map((i) => <li key={i}>{i}</li>)}</ul>
    </section>
  );
}
