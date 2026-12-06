import { lazy, Suspense, useEffect, useState } from "react";
import { BookOpen, Brain, ChartLine, Compass, Crown, Flame, GraduationCap, Grid3x3, Landmark, ListChecks, Map as MapIcon, NotebookPen,
  Fingerprint, PanelLeftClose, PanelLeftOpen, Settings as SettingsIcon, Swords, Timer, Trophy, Zap, type LucideIcon } from "lucide-react";
import { SettingsDialog } from "./components/SettingsDialog";
import { api, type GamesSummary, type Meta, type WDL } from "./api";
import { FilterBar, FilterProvider, useFilterKey, useFilters } from "./filters";
import { PlanHub } from "./features/plan/PlanHub";
import { RatingChart, type RatingPoint } from "./components/RatingChart";
import { InlineLoading, PageLoading } from "./components/Loading";
import { ErrorBoundary } from "./components/ErrorBoundary";
import logoUrl from "./assets/logo.png";   // hashed file name: a new logo is never shown stale from a cache

// every page except the home page loads its code on first visit
const Endgames = lazy(() => import("./features/endgames/Endgames").then((m) => ({ default: m.Endgames })));
const Openings = lazy(() => import("./features/openings/Openings").then((m) => ({ default: m.Openings })));
const GamesRoute = lazy(() => import("./features/review/GamesList").then((m) => ({ default: m.GamesRoute })));
const Journal = lazy(() => import("./features/review/Journal").then((m) => ({ default: m.Journal })));
const SquareTrainer = lazy(() => import("./features/squares/SquareTrainer").then((m) => ({ default: m.SquareTrainer })));
const Tactics = lazy(() => import("./features/tactics/Tactics").then((m) => ({ default: m.Tactics })));
const Think = lazy(() => import("./features/think/Think").then((m) => ({ default: m.Think })));
const Today = lazy(() => import("./features/today/Today").then((m) => ({ default: m.Today })));
const Warmup = lazy(() => import("./features/warmup/Warmup").then((m) => ({ default: m.Warmup })));
const Convert = lazy(() => import("./features/convert/Convert").then((m) => ({ default: m.Convert })));
const TimeUse = lazy(() => import("./features/timeuse/TimeUse").then((m) => ({ default: m.TimeUse })));
const Teach = lazy(() => import("./features/teach/Teach").then((m) => ({ default: m.Teach })));
const ChessHistory = lazy(() => import("./features/history/History").then((m) => ({ default: m.ChessHistory })));
const PlayStyle = lazy(() => import("./features/style/PlayStyle").then((m) => ({ default: m.PlayStyle })));
const Themes = lazy(() => import("./features/themes/Themes").then((m) => ({ default: m.Themes })));

type Route = "plan" | "games" | "journal" | "overview" | "squares" | "openings" | "tactics" | "think" | "themes" | "endgames" | "teach" | "history" | "today" | "time" | "style" | "convert" | "warmup";

const NAV: { id: Route; label: string; group: string; icon: LucideIcon }[] = [
  { id: "plan", label: "My plan", group: "", icon: MapIcon },
  { id: "today", label: "Today", group: "", icon: ListChecks },
  { id: "warmup", label: "Warm-up", group: "", icon: Flame },
  { id: "games", label: "Games", group: "Review", icon: Swords },
  { id: "journal", label: "Error journal", group: "Review", icon: NotebookPen },
  { id: "tactics", label: "Tactics", group: "Train", icon: Zap },
  { id: "think", label: "Think & calculate", group: "Train", icon: Brain },
  { id: "endgames", label: "Endgames", group: "Train", icon: Crown },
  { id: "convert", label: "Winning positions", group: "Train", icon: Trophy },
  { id: "squares", label: "Squares", group: "Train", icon: Grid3x3 },
  { id: "openings", label: "Openings", group: "Study", icon: BookOpen },
  { id: "themes", label: "Positional themes", group: "Study", icon: Compass },
  { id: "history", label: "Chess history", group: "Study", icon: Landmark },
  { id: "teach", label: "Teaching", group: "Teach", icon: GraduationCap },
  { id: "overview", label: "Overview", group: "Stats", icon: ChartLine },
  { id: "time", label: "Time use", group: "Stats", icon: Timer },
  { id: "style", label: "Play style", group: "Stats", icon: Fingerprint },
];
const TITLES: Record<Route, string> = Object.fromEntries(NAV.map((n) => [n.id, n.label])) as Record<Route, string>;

const routeFromHash = (): Route => {
  const h = window.location.hash.replace("#/", "").split(/[/?]/)[0] as Route;
  return NAV.some((n) => n.id === h) ? h : "plan";
};

/** What's waiting in each section (same numbers as "Due today"), refreshed on every page change. */
function useBadges(route: Route) {
  const [b, setB] = useState<Partial<Record<Route, { n: number | string; title: string }>>>({});
  useEffect(() => {
    api.planQueue().then((q) => {
      const rep = q.repertoire.black + q.repertoire.white;
      setB({
        games: q.unreviewed.length ? { n: q.unreviewed.length, title: "Serious games to review" } : undefined,
        journal: q.journal ? { n: q.journal, title: "Journal cards due" } : undefined,
        tactics: q.tactics + (q.library ?? 0) ? { n: q.tactics + (q.library ?? 0), title: "Puzzles and puzzle themes due" } : undefined,
        endgames: q.endgames ? { n: q.endgames, title: "Endgame reviews due" } : undefined,
        openings: rep ? { n: rep, title: "Repertoire lines to drill" } : undefined,
        history: q.history ? { n: "•", title: "A history session is due" } : undefined,
      });
      fetch("/api/today").then((r) => r.json()).then((t: { total_due: number }) => {
        const n = t.total_due;
        setB((cur) => ({ ...cur, today: n ? { n, title: `${n} thing${n === 1 ? "" : "s"} to do today` } : undefined }));
      }).catch(() => {});
    }).catch(() => {});
  }, [route]);
  return b;
}

function useMeta() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [offline, setOffline] = useState(false);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    const load = () =>
      api.meta().then((m) => { if (alive) { setMeta(m); setOffline(false); } }).catch(() => alive && setOffline(true));
    load();
    const id = window.setInterval(load, 15000); // keeps engine progress fresh
    return () => { alive = false; window.clearInterval(id); };
  }, [tick]);
  return { meta, offline, reload: () => setTick((t) => t + 1) };
}

export default function App() {
  const [route, setRoute] = useState<Route>(routeFromHash);
  useEffect(() => {
    const on = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { document.title = `${TITLES[route]} · Chess Lab`; }, [route]);
  const { meta, offline, reload } = useMeta();
  const badges = useBadges(route);
  // remembered; the first time, laptops start collapsed so the board gets the room
  const [collapsed, setCollapsed] = useState(() => {
    const saved = localStorage.getItem("trainer.navCollapsed");
    return saved === null ? window.innerWidth < 1500 : saved === "1";
  });
  useEffect(() => { localStorage.setItem("trainer.navCollapsed", collapsed ? "1" : "0"); }, [collapsed]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // collapsed sidebar: a quick label beside the icon (drawn outside the nav so its scrolling doesn't clip it)
  const [tip, setTip] = useState<{ label: string; y: number } | null>(null);
  const tipProps = (label: string) => collapsed ? {
    onMouseEnter: (e: React.MouseEvent<HTMLElement>) => { const r = e.currentTarget.getBoundingClientRect(); setTip({ label, y: r.top + r.height / 2 }); },
    onFocus: (e: React.FocusEvent<HTMLElement>) => { const r = e.currentTarget.getBoundingClientRect(); setTip({ label, y: r.top + r.height / 2 }); },
    onMouseLeave: () => setTip(null), onBlur: () => setTip(null), "aria-label": label,
  } : {};
  useEffect(() => { setTip(null); }, [collapsed, route]);
  let lastGroup = "";

  return (
    <FilterProvider>
      <div className={`shell${collapsed ? " nav-collapsed" : ""}`}>
        <nav className="nav">
          <div className="brand-row">
            <div className="brand"><img className="brand-mark" src={logoUrl} alt="" aria-hidden /><span className="nav-text">Chess <span className="brand-lab">Lab</span></span></div>
            <button className="nav-toggle" onClick={() => setCollapsed(!collapsed)}
              title={collapsed ? "Show the sidebar" : "Collapse the sidebar (more room for the board)"}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>{collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button>
          </div>
          {NAV.map((n) => {
            const head = n.group && n.group !== lastGroup ? n.group : null;
            lastGroup = n.group;
            return (
              <div key={n.id} className="nav-item">
                {head && <span className="nav-group">{head}</span>}
                <a href={`#/${n.id}`} aria-current={route === n.id ? "page" : undefined}
                  {...tipProps(badges[n.id] ? `${n.label} · ${badges[n.id]!.title}: ${badges[n.id]!.n}` : n.label)}>
                  <span className="nav-icon" aria-hidden><n.icon size={18} strokeWidth={1.9} /></span>
                  <span className="nav-text">{n.label}</span>
                  {badges[n.id] ? <span className="nav-badge" title={badges[n.id]!.title}>{badges[n.id]!.n}</span> : null}
                </a>
              </div>
            );
          })}
          <button className="nav-settings" onClick={() => setSettingsOpen(true)} {...tipProps("Settings")}>
            <span className="nav-icon" aria-hidden><SettingsIcon size={18} strokeWidth={1.9} /></span>
            <span className="nav-text">Settings</span>
          </button>
          <div className="nav-foot">
            {offline ? (
              <span className="muted small">API offline</span>
            ) : meta ? (
              <EngineProgress engine={meta.engine} compact />
            ) : null}
          </div>
        </nav>
        {settingsOpen && <SettingsDialog onClose={() => { setSettingsOpen(false); reload(); }} />}
        {tip && <div className="nav-tip" role="tooltip" style={{ top: tip.y }}>{tip.label}</div>}
        <main>
          {meta && (!meta.username || meta.games === 0) && (
            <FirstRun meta={meta} onSettings={() => setSettingsOpen(true)} onLoaded={() => { reload(); window.location.reload(); }} />
          )}
          <ErrorBoundary resetKey={route}>
          <Suspense fallback={<PageLoading />}>
          {route === "plan" && <PlanHub />}
          {route === "games" && <GamesRoute />}
          {route === "journal" && <Journal />}
          {route === "overview" && <Overview meta={meta} />}
          {route === "squares" && <SquareTrainer />}
          {route === "openings" && <Openings meta={meta} />}
          {route === "tactics" && <Tactics meta={meta} />}
          {route === "think" && <Think />}
          {route === "themes" && <Themes />}
          {route === "endgames" && <Endgames />}
          {route === "teach" && <Teach />}
          {route === "today" && <Today />}
          {route === "time" && <TimeUse meta={meta} />}
          {route === "style" && <PlayStyle meta={meta} />}
          {route === "convert" && <Convert />}
          {route === "warmup" && <Warmup />}
          {route === "history" && <ChessHistory />}
          </Suspense>
          </ErrorBoundary>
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
      <RatingCard />
      <div className="card data-card">
        <h2>Your data</h2>
        {meta && <EngineProgress engine={meta.engine} />}
        <BackupLine />
      </div>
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

function RatingCard() {
  const [speed, setSpeed] = useState<"rapid" | "blitz" | "puzzle">("rapid");
  const [pts, setPts] = useState<RatingPoint[] | null>(null);
  const [plan, setPlan] = useState<{ start: string; target: [number, number] } | null>(null);
  useEffect(() => { setPts(null); api.ratings(speed).then(setPts).catch(() => setPts([])); }, [speed]);
  useEffect(() => {
    api.plan().then((p) => setPlan({ start: p.settings.start_date, target: p.settings.target_rapid as [number, number] })).catch(() => {});
  }, []);
  return (
    <div className="card">
      <div className="card-head">
        <h2>Rating over time</h2>
        <div className="seg compact" role="group" aria-label="Speed">
          <button aria-pressed={speed === "rapid"} onClick={() => setSpeed("rapid")}>Rapid</button>
          <button aria-pressed={speed === "blitz"} onClick={() => setSpeed("blitz")}>Blitz</button>
          <button aria-pressed={speed === "puzzle"} onClick={() => setSpeed("puzzle")}>Puzzles</button>
        </div>
      </div>
      {pts === null ? <InlineLoading label="Loading…" /> : (
        <RatingChart key={speed} points={pts} label={speed === "rapid" ? "Rapid" : speed === "blitz" ? "Blitz" : "Lichess puzzle"}
          target={speed === "rapid" ? plan?.target : undefined} planStart={plan?.start} />
      )}
    </div>
  );
}

function BackupLine() {
  type B = { latest: { name: string; time: string; size_mb: number } | null; count: number; extra_folder: string | null };
  const [b, setB] = useState<B | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { fetch("/api/backup").then((r) => r.json()).then(setB).catch(() => setB(null)); }, []);
  const now = async () => {
    setBusy(true);
    try { setB(await fetch("/api/backup", { method: "POST" }).then((r) => r.json())); } finally { setBusy(false); }
  };
  if (!b) return null;
  const when = b.latest ? new Date(b.latest.time).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : null;
  return (
    <div className="row spread backup-line">
      <span className="small">
        {b.latest ? <>Last backup <strong>{when}</strong> · {b.count} kept · {b.latest.size_mb} MB</> : "No backup yet."}
        {b.extra_folder ? <span className="muted"> · also copied to {b.extra_folder}</span>
          : <span className="muted"> · only on this computer (see README to add a OneDrive copy)</span>}
      </span>
      <button className="small-btn" onClick={now} disabled={busy}>{busy ? "Backing up…" : "Back up now"}</button>
    </div>
  );
}

/** A new install: the two steps before anything else works. 1. connect the Lichess account (Settings), 2. load the games. */
function FirstRun({ meta, onSettings, onLoaded }: { meta: Meta; onSettings: () => void; onLoaded: () => void }) {
  const [state, setState] = useState<{ busy?: boolean; msg?: string; error?: boolean }>({});
  const load = async () => {
    setState({ busy: true, msg: "Downloading your games from Lichess… a few hundred games take a minute or two." });
    try {
      const r = await api.sync(true);
      if (r.error) { setState({ msg: `Couldn't load your games: ${r.error}`, error: true }); return; }
      setState({ msg: `${r.added} games loaded. The engine now analyses them in the background (progress at the bottom of the sidebar).` });
      window.setTimeout(onLoaded, 2500);
    } catch {
      setState({ msg: "Couldn't reach the app's server.", error: true });
    }
  };
  const step1 = !meta.username;
  return (
    <section className="first-run card">
      <h2>Welcome to Chess Lab</h2>
      <p className="muted">Two steps and the app is built from your own Lichess games.</p>
      <ol>
        <li className={step1 ? "now" : "done"}>
          <strong>Connect your Lichess account.</strong>{" "}
          {step1 ? <>Open Settings, choose <em>Connect a token</em>, create a token on Lichess with the link there and paste it in.</>
            : <>Connected: <strong>{meta.username}</strong>.</>}
          {step1 && <div className="row"><button className="primary" onClick={onSettings}>Open Settings</button></div>}
        </li>
        <li className={step1 ? "later" : "now"}>
          <strong>Load your games.</strong> Your whole Lichess history (blitz, rapid and classical) is downloaded once; after
          that, new games come in with <em>Sync</em> on the Today and Plan pages.
          {!step1 && <div className="row"><button className="primary" disabled={state.busy} onClick={load}>{state.busy ? "Loading…" : "Load my games"}</button></div>}
        </li>
      </ol>
      {state.msg && <p className={`small ${state.error ? "bad-ink" : "good-ink"}`}>{state.msg}</p>}
    </section>
  );
}
