import { useCallback, useEffect, useState } from "react";
import { api, type PlanMeasures, type PlanOverview, type PlanWeek, type PuzzleRating, type TrackerRow } from "../../api";
import { formatTc } from "../../filters";
import { PlanSettings } from "./PlanSettings";
import { BookWork } from "../books/BookWork";
import { PageLoading } from "../../components/Loading";
import { SyncControl, syncedAt } from "../../components/SyncControl";

// Manual counters (things the app can't see yet): stored as w<week>-<item>-<n> checks.
const MANUAL = new Set(["tactics", "calc", "master_game", "repertoire", "teaching", "endgame"]);
const AUTO_NOTE: Record<string, string> = {
  serious_games: "from your Lichess games",
  analyzed: "tick games below",
  endgame: "auto from Endgames + manual",
  tactics: "auto from Tactics sessions + manual",
  blitz_max: "days with blitz/bullet",
  teaching: "auto from lessons you build or teach + manual",
  book: "days with 15+ minutes of book work",
};
// Plan's Phase 1 endgame topics → matching studies in the app
const TOPIC_LINKS: Record<string, string> = {
  "King and pawn versus king": "#/endgames/learn/kp",
  "Opposition and key squares": "#/endgames/learn/kp",
  "Basic pawn races": "#/endgames/learn/race",
  "Queen versus king": "#/endgames/learn/mate_kq",
  "Rook versus king": "#/endgames/learn/mate_kr",
  "Active king and rook principles": "#/endgames/learn/lucena",
  "Converting a simple extra pawn": "#/convert",
};

type PlanTab = "week" | "review" | "phase" | "progress" | "settings";
const PLAN_TABS: [PlanTab, string][] = [["week", "This week"], ["review", "Weekly review"], ["phase", "Phase & topics"], ["progress", "Progress"], ["settings", "Settings"]];
const tabFromHash = (): PlanTab => {
  const m = window.location.hash.match(/[?&]tab=(\w+)/);
  return (PLAN_TABS.find(([k]) => k === m?.[1])?.[0]) ?? "week";
};

const fmtDate = (iso: string) =>
  new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });

export function PlanHub() {
  const [ov, setOv] = useState<PlanOverview | null>(null);
  const [week, setWeek] = useState<PlanWeek | null>(null);
  const [measures, setMeasures] = useState<Record<string, PlanMeasures> | null>(null);
  const [tracker, setTracker] = useState<TrackerRow[] | null>(null);
  const [error, setError] = useState(false);
  const [tab, setTab] = useState<PlanTab>(tabFromHash);
  useEffect(() => {
    const on = () => setTab(tabFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const pickTab = (k: PlanTab) => {
    setTab(k);
    window.history.replaceState(null, "", k === "week" ? "#/plan" : `#/plan?tab=${k}`);
  };

  const load = useCallback(async () => {
    try {
      const o = await api.plan();
      setOv(o);
      const [w, m, t] = await Promise.all([api.planWeek(Math.max(1, o.today.week)), api.planMeasures(), api.planTracker()]);
      setWeek(w);
      setMeasures(m);
      setTracker(t);
    } catch {
      setError(true);
    }
  }, []);

  useEffect(() => {
    load().then(() => {});
  }, [load]);

  const check = async (key: string, done: boolean) => {
    await api.planCheck(key, done);
    await load();
  };

  if (error) return <section className="page"><p className="callout">Couldn't load your plan. Is the API server running?</p></section>;
  if (!ov || !week) return <PageLoading label="Loading your plan…" />;

  const t = ov.today;
  const phase = ov.phases.find((p) => p.n === t.phase)!;
  const base = ov.ratings.baseline;
  const cur = ov.ratings.current;
  const todaysGames = week.games.filter((g) => g.date === t.date);
  const nonSeriousToday = todaysGames.filter((g) => !g.serious);

  return (
    <section className="page wide plan">
      <header className="page-head">
        <div>
          <p className="eyebrow">Chess Improvement and Tutoring Plan</p>
          <h1>Week {t.week} of 16 · Day {t.day}</h1>
          <p className="muted">
            Phase {phase.n}: {phase.title} · {fmtDate(week.start)} – {fmtDate(week.end)}
          </p>
        </div>
        <SyncControl last={ov.last_sync} onSynced={() => load()} auto />
      </header>

      <div className="weeks-bar" aria-label={`Week ${t.week} of 16`}>
        {Array.from({ length: 16 }, (_, i) => {
          const w = i + 1;
          const ph = ov.phases.find((p) => p.weeks[0] <= w && w <= p.weeks[1])!;
          return <span key={w} className={`wk ph${ph.n}${w < t.week ? " past" : w === t.week ? " now" : ""}`} title={`Week ${w}: ${ph.title}`} />;
        })}
      </div>

      <div className="tabs page-tabs" role="tablist" aria-label="Plan sections">
        {PLAN_TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => pickTab(k)}>
            {label}{k === "review" && ov.today.weekday.day === "Sunday" ? <span className="tab-dot" title="Review day" /> : null}
          </button>
        ))}
      </div>

      {tab === "week" && <>
      <DueToday />

      <div className="tiles">
        <RatingTile label="Rapid" base={base.rapid?.rating} now={cur.rapid?.rating} target={`${ov.settings.target_rapid[0]}–${ov.settings.target_rapid[1]}`} />
        <RatingTile label="Blitz" base={base.blitz?.rating} now={cur.blitz?.rating} />
        <PuzzleTile start={ov.ratings.puzzle_start} refresh={ov.last_sync?.ts} />
        {ov.engine_running && (
          <div className="tile">
            <span className="tile-label">Engine analysis</span>
            <span className="tile-num small-num">Running</span>
            <span className="muted small">new games are being analysed</span>
          </div>
        )}
      </div>

      <div className="plan-grid">
        <div className="card today">
          <h2>Today · {ov.today.weekday.day}</h2>
          <p className="big-task">{t.weekday.task} <span className="muted small">({t.weekday.time})</span></p>
          {t.weekday.link && <a className="small" href={t.weekday.link}>Open in the app →</a>}
          {t.first7 && (
            <label className="first7">
              <input type="checkbox" checked={!!ov.checks[`day-${t.first7_index}`]}
                onChange={(e) => check(`day-${t.first7_index}`, e.target.checked)} />
              <span>
                <strong>First seven days, day {t.first7_index}:</strong> {t.first7.text}
                {t.first7.link && <> <a href={t.first7.link}>Open →</a></>}
              </span>
            </label>
          )}
          {nonSeriousToday.length > 0 && (
            <p className="note">
              ⚠ Today you played {nonSeriousToday.length} game{nonSeriousToday.length > 1 ? "s" : ""} at{" "}
              {[...new Set(nonSeriousToday.map((g) => formatTc(g.time_control)))].join(", ")}. Under your plan, serious
              games are rapid or slower; these don't count toward the 3 per week.
            </p>
          )}
          <details className="routine" open>
            <summary>In-game thinking routine</summary>
            <ol>{ov.thinking_routine.map(([k, q]) => <li key={k}><strong>{k}:</strong> {q}</li>)}</ol>
          </details>
        </div>

        <div className="card">
          <h2>This week</h2>
          {week.theme && <p className="small">Theme: <strong>{week.theme[0]}</strong> · {week.theme[1]}</p>}
          <ul className="targets">
            {Object.entries(week.targets).map(([k, target]) => {
              const n = week.counts[k] ?? 0;
              const manualN = n - (week.auto?.[k] ?? 0);   // keys of manual logs; app-counted ones aren't removable
              const isMax = k === "blitz_max";
              const over = isMax && n > target;
              const pct = isMax ? Math.min(100, (100 * n) / Math.max(1, target)) : Math.min(100, (100 * n) / Math.max(1, target));
              return (
                <li key={k}>
                  <div className="target-head">
                    <span>{ov.target_labels[k] ?? k}</span>
                    <span className={`num ${over ? "bad-ink" : n >= target && !isMax ? "good-ink" : ""}`}>
                      {n} {isMax ? `(max ${target})` : `/ ${target}`} {!isMax && n >= target && "✓"}
                    </span>
                  </div>
                  <div className={`progress${over ? " over" : ""}`}><div style={{ width: `${pct}%` }} /></div>
                  <div className="target-foot small muted">
                    <span>
                      {k === "tactics" ? <a href="#/tactics/slow">start a session</a>
                        : k === "calc" ? <a href="#/think/calc">start a worksheet</a>
                          : k === "master_game" ? <a href="#/themes">guess-the-move games</a>
                          : AUTO_NOTE[k] ?? (MANUAL.has(k) ? "log it here" : "")}
                    </span>
                    {MANUAL.has(k) && (
                      <span className="row">
                        <button className="small-btn" aria-label={`Remove one ${k}`} disabled={!manualN}
                          onClick={() => check(`w${week.week}-${k}-${manualN}`, false)}>−</button>
                        <button className="small-btn" aria-label={`Log one ${k}`}
                          onClick={() => check(`w${week.week}-${k}-${manualN + 1}`, true)}>+ Log</button>
                      </span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      </div>

      <div className="card book-card" id="books">
        <h2>Book work</h2>
        <BookWork onChanged={load} full />
      </div>

      <div className="card">
        <h2>Games this week</h2>
        {week.games.length === 0 ? (
          <p className="muted">No games yet this week. Sync after you play.</p>
        ) : (
          <table className="table">
            <thead>
              <tr><th>Date</th><th>Time control</th><th>Opponent</th><th>Opening</th><th>Result</th><th>Rating</th><th>Serious?</th><th>Analyzed before engine</th><th /></tr>
            </thead>
            <tbody>
              {week.games.map((g) => (
                <tr key={g.id}>
                  <td className="date">{fmtDate(g.date)}</td>
                  <td className="nowrap">{formatTc(g.time_control)} <span className="muted small">{g.speed}</span></td>
                  <td>{g.opponent} <span className="muted small">({g.my_color})</span></td>
                  <td className="small">{g.opening ?? "–"}</td>
                  <td className={`result-cell ${g.result === "win" ? "good-ink" : g.result === "loss" ? "bad-ink" : "muted"}`}>
                    {g.result}{g.termination === "Time forfeit" ? <span className="muted small"> (time)</span> : ""}</td>
                  <td className="num">{g.my_rating_diff != null ? (g.my_rating_diff > 0 ? `+${g.my_rating_diff}` : g.my_rating_diff) : "–"}</td>
                  <td>{g.serious ? <span className="badge good">serious</span> : <span className="muted small">no</span>}</td>
                  <td>
                    {g.serious ? (
                      <input type="checkbox" checked={g.analyzed} aria-label="Analyzed before engine"
                        onChange={(e) => check(`analyzed-${g.id}`, e.target.checked)} />
                    ) : <span className="muted small">–</span>}
                  </td>
                  <td className="nowrap">
                    <a href={`#/games/${g.id}`}>
                      {g.review_status === "done" ? "✓ Reviewed" : g.review_status ? "Continue review" : "Review"} →
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      </>}

      {tab === "review" && <div className="plan-narrow"><WeeklyReview ov={ov} week={week} onSaved={load} /></div>}

      {tab === "phase" && (
        <div className="plan-narrow">
        <div className="card">
          <h2>Phase {phase.n}: {phase.title}</h2>
          <ul className="plain">{phase.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
          {phase.endgame_topics && (
            <>
              <h3>Endgame topics</h3>
              <ul className="plain">
                {phase.endgame_topics.map((tp) => (
                  <li key={tp}>{TOPIC_LINKS[tp] ? <a href={TOPIC_LINKS[tp]}>{tp}</a> : <>{tp} <span className="muted small">(study coming)</span></>}</li>
                ))}
              </ul>
            </>
          )}
          <h3>Repertoire</h3>
          <ul className="plain">
            <li>White: {ov.settings.repertoire.white ?? <span className="muted">not chosen yet (plan suggests 1.e4)</span>}</li>
            <li>Against 1.e4: {ov.settings.repertoire.black_vs_e4 ?? <span className="muted">not chosen yet</span>}</li>
            <li>Against 1.d4: {ov.settings.repertoire.black_vs_d4 ?? <span className="muted">not chosen yet</span>}</li>
          </ul>
          <a className="small" href="#/openings/repertoire">Open repertoire →</a>
          <details>
            <summary>Post-game analysis questions</summary>
            <ul className="plain">{ov.analysis_questions.map((q) => <li key={q}>{q}</li>)}</ul>
          </details>
          <details>
            <summary>Slow-puzzle procedure</summary>
            <ul className="plain">{ov.slow_puzzle.map((q) => <li key={q}>{q}</li>)}</ul>
          </details>
        </div>
        </div>
      )}

      {tab === "settings" && <PlanSettings key={JSON.stringify(ov.settings)} ov={ov} onSaved={load} />}

      {tab === "progress" && <>
        {measures && <Measures m={measures} />}
        {tracker && <Tracker rows={tracker} current={t.week} onToggle={(w, d) => check(`week-${w}-done`, d)} />}
      </>}
    </section>
  );
}

function RatingTile({ label, base, now, target }: { label: string; base?: number; now?: number; target?: string }) {
  const diff = base != null && now != null ? now - base : null;
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-num">{now ?? "–"}</span>
      <span className="muted small">
        start {base ?? "–"}
        {diff !== null && diff !== 0 && <> · {diff > 0 ? `+${diff}` : diff}</>}
        {target && <> · target {target}</>}
      </span>
    </div>
  );
}

const PUZZLE_POLL_MS = 60_000;

/** My Lichess puzzle rating, live: asked for when the page opens, every minute while it's visible, when I come
 * back to the window, and after a sync. */
function PuzzleTile({ start, refresh }: { start: number | null; refresh?: string }) {
  const [r, setR] = useState<PuzzleRating | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    const pull = () => {
      if (document.visibilityState !== "visible") return;
      api.puzzleRating().then((x) => { if (alive) { setR(x); setFailed(false); } }).catch(() => alive && setFailed(true));
    };
    pull();
    const id = window.setInterval(pull, PUZZLE_POLL_MS);
    document.addEventListener("visibilitychange", pull);
    window.addEventListener("focus", pull);
    return () => {
      alive = false;
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", pull);
      window.removeEventListener("focus", pull);
    };
  }, [refresh]);

  const now = r?.rating ?? null;
  const diff = now != null && start != null ? now - start : null;
  const signed = (n: number) => (n > 0 ? `+${n}` : String(n));
  const stale = failed || !!r?.error;
  return (
    <div className="tile" title={r?.fetched_at ? `From Lichess, ${syncedAt(r.fetched_at)}${r.rd ? ` · deviation ${r.rd}` : ""}${r.games ? ` · ${r.games} puzzles` : ""}` : undefined}>
      <span className="tile-label">Puzzle{stale ? "" : <span className="live-dot" aria-label="live" />}</span>
      <span className="tile-num">{now ?? (r || failed ? start ?? "–" : "…")}{r?.provisional ? "?" : ""}</span>
      <span className="muted small">
        {start != null ? `start ${start}` : "start: your first reading"}
        {diff !== null && diff !== 0 && <> · {signed(diff)}</>}
        {r?.today_change != null && r.today_change !== 0 && (
          <> · <span className={r.today_change > 0 ? "good-ink" : "bad-ink"}>{signed(r.today_change)} today</span></>
        )}
        {stale && <> · {now == null ? "Lichess unreachable" : "last known"}</>}
      </span>
    </div>
  );
}

interface Suggest {
  suggestions: Record<string, { value: string; why: string }>;
  targets: { field: string; label: string; count: number; target: number; met: boolean }[];
  review_day: boolean;
}

function WeeklyReview({ ov, week, onSaved }: { ov: PlanOverview; week: PlanWeek; onSaved: () => void }) {
  const [draft, setDraft] = useState<Record<string, string>>(week.review);
  const [saved, setSaved] = useState<string | null>(null);
  const [sug, setSug] = useState<Suggest | null>(null);
  useEffect(() => setDraft(week.review), [week.review]);
  useEffect(() => {
    fetch(`/api/plan/week/${week.week}/suggest`).then((r) => r.json()).then(setSug).catch(() => setSug(null));
  }, [week.week, week.review]);
  const use = async (field: string, value: string) => {
    setDraft((d) => ({ ...d, [field]: value }));
    await api.planWeekly(week.week, field, value);
    setSaved(field);
    onSaved();
  };
  const fillable = sug ? Object.entries(sug.suggestions).filter(([f]) => !(draft[f] ?? "").trim()) : [];
  const fillAll = async () => {
    for (const [f, s] of fillable) await api.planWeekly(week.week, f, s.value);
    setDraft((d) => ({ ...d, ...Object.fromEntries(fillable.map(([f, s]) => [f, s.value])) }));
    setSaved("all");
    onSaved();
  };
  const save = async (field: string) => {
    if ((draft[field] ?? "") === (week.review[field] ?? "")) return;
    await api.planWeekly(week.week, field, draft[field] ?? "");
    setSaved(field);
    onSaved();
  };
  return (
    <div className="card" id="weekly-review">
      <div className="row spread">
        <h2 style={{ margin: 0 }}>Weekly review sheet</h2>
        {fillable.length > 0 && <button className="small-btn" onClick={fillAll}>Fill in the {fillable.length} suggestion{fillable.length === 1 ? "" : "s"}</button>}
      </div>
      {sug?.review_day && <p className="hint small">Review day: check the suggestions, change anything that isn't right, and settle next week's focus.</p>}
      <p className="small muted">Counts fill in from your games and logs. The written answers are suggested from what you did this
        week; use them or write your own. Saved when you leave a box.{saved === "all" && <span className="good-ink"> Suggestions saved.</span>}</p>
      {sug && (
        <ul className="week-targets" aria-label="This week's targets">
          {sug.targets.map((t) => (
            <li key={t.field} className={t.met ? "met" : "missed"} title={t.label}>
              {t.met ? "✓" : "○"} {t.label.replace(/ \(.*\)$/, "")} <span className="num">{t.field === "blitz_max" ? `${t.count} (max ${t.target})` : `${t.count}/${t.target}`}</span>
            </li>
          ))}
        </ul>
      )}
      <dl className="review">
        {ov.review_fields.map(([field, label, auto]) => (
          <div key={field} className="review-row">
            <dt>{label}</dt>
            <dd>
              {auto ? (
                <span className="num">{week.counts[field] ?? 0}</span>
              ) : field === "common_error" ? (
                <>
                  <select value={draft[field] ?? ""} onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                    onBlur={() => save(field)}>
                    <option value="">Choose…</option>
                    {ov.error_types.map((e) => <option key={e}>{e}</option>)}
                  </select>
                  {Object.keys(week.journal_week ?? {}).length > 0 && (
                    <span className="small muted">
                      Journal this week: {Object.entries(week.journal_week).map(([c, n]) => `${c} ×${n}`).join(", ")}
                    </span>
                  )}
                </>
              ) : (
                <input type="text" value={draft[field] ?? ""} onChange={(e) => setDraft({ ...draft, [field]: e.target.value })}
                  onBlur={() => save(field)} aria-label={label} />
              )}
              {saved === field && <span className="small good-ink"> saved</span>}
              {!auto && sug?.suggestions[field] && (draft[field] ?? "").trim() !== sug.suggestions[field].value && (
                <span className="suggestion small">
                  Suggested: <strong>{sug.suggestions[field].value}</strong>{" "}
                  <span className="muted">({sug.suggestions[field].why})</span>{" "}
                  <button className="link small" onClick={() => use(field, sug.suggestions[field].value)}>Use</button>
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Measures({ m }: { m: Record<string, PlanMeasures> }) {
  const cols = ["baseline", "since_all", "since_serious"].map((k) => m[k]);
  const rows: [keyof PlanMeasures, string, (v: number) => string, boolean][] = [
    ["games", "Games", (v) => String(v), false],
    ["score", "Score", (v) => `${v}%`, false],
    ["blunders_per_game", "Blunders per game (≥30% win chance lost)", (v) => v.toFixed(2), true],
    ["missed_tactics_per_game", "Missed short tactics per game", (v) => v.toFixed(2), true],
    ["missed_tactics_pct", "Share of your tactical chances missed", (v) => `${v}%`, true],
    ["lost_after_material_lead_pct", "Lost after a lasting material lead (3+ points)", (v) => `${v}%`, true],
    ["lost_on_time_pct", "Lost on time", (v) => `${v}%`, true],
    ["endgames_reached_pct", "Reached an endgame", (v) => `${v}%`, false],
  ];
  return (
    <div className="card">
      <h2>Progress measures</h2>
      <p className="small muted">The plan's end-of-cycle comparison, computed from your games.</p>
      <table className="table">
        <thead>
          <tr><th>Measure</th>{cols.map((c) => <th key={c.label} className="num">{c.label}{c.from ? <div className="muted small">{c.from} – {c.to}</div> : null}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map(([key, label, fmt]) => (
            <tr key={key}>
              <td>{label}</td>
              {cols.map((c) => {
                const v = c[key] as number | null | undefined;
                return <td key={c.label} className="num">{c.games && v != null ? fmt(v) : "–"}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Tracker({ rows, current, onToggle }: { rows: TrackerRow[]; current: number; onToggle: (w: number, d: boolean) => void }) {
  const cell = (r: TrackerRow, k: string) =>
    r.future || !r.counts ? "" : `${r.counts[k] ?? 0}${r.targets?.[k] ? `/${r.targets[k]}` : ""}`;
  return (
    <details className="card tracker-card">
      <summary><h2>Sixteen-week tracker</h2><span className="small muted">week {current} of 16 · click to open</span></summary>
      <table className="table tracker">
        <thead>
          <tr><th>Week</th><th>Dates</th><th className="num">Serious games</th><th className="num">Analyzed</th><th className="num">Tactics / calc</th><th>Study theme</th><th>Completed</th></tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.week} className={r.week === current ? "current" : r.future ? "future" : ""}>
              <td>{r.week}</td>
              <td className="small">{fmtDate(r.start)} – {fmtDate(r.end)}</td>
              <td className="num">{cell(r, "serious_games")}</td>
              <td className="num">{cell(r, "analyzed")}</td>
              <td className="num">{r.future || !r.counts ? "" : `${r.counts.tactics ?? 0} / ${r.counts.calc ?? 0}`}</td>
              <td className="small">{r.theme ?? ""}</td>
              <td>{!r.future && <input type="checkbox" checked={!!r.completed} aria-label={`Week ${r.week} completed`}
                onChange={(e) => onToggle(r.week, e.target.checked)} />}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** Everything waiting today, across the app, one click away. */
function DueToday() {
  const [q, setQ] = useState<Awaited<ReturnType<typeof api.planQueue>> | null>(null);
  useEffect(() => { api.planQueue().then(setQ).catch(() => setQ(null)); }, []);
  if (!q) return null;
  const items = [
    { n: q.unreviewed.length, label: "serious games to review", href: q.unreviewed[0] ? `#/games/${q.unreviewed[0].id}` : "#/games" },
    { n: q.tactics, label: "puzzles due", href: "#/tactics/due" },
    { n: q.library ?? 0, label: "puzzle themes to review", href: "#/tactics" },
    { n: q.journal, label: "journal cards due", href: "#/journal" },
    { n: q.endgames, label: "endgame reviews due", href: "#/endgames" },
    { n: q.repertoire.black + q.repertoire.white, label: "repertoire lines to drill", href: "#/openings/repertoire" },
    { n: q.history, label: "history session (every other week)", href: "#/history" },
  ];
  return (
    <div className="card">
      <div className="row spread" style={{ marginBottom: "0.6rem" }}>
        <h2 style={{ margin: 0 }}>Due today</h2>
        <a className="button primary" href="#/today">Start today's session ▶</a>
      </div>
      <ul className="due-today">
        {items.map((it) => (
          <li key={it.label}>
            <a href={it.href} className={it.n ? "has" : "zero"}><span className="n">{it.n}</span><span className="small">{it.label}</span></a>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** "today 7:54 PM", "yesterday 9:10 AM" or "Nov 20, 7:54 PM", in local time (the server stores UTC). */
