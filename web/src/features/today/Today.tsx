// Today's session: everything due, in order, one button. Each step runs right here and comes back to the list;
// "Start" walks through the steps that still have work, one after another. Every day mixes review (what's due again)
// with new material (new puzzles every day; endgames, openings and the plan's other work on their days: see
// analysis/schedule.py), and each step says which it is.
import { useCallback, useEffect, useRef, useState } from "react";
import { Flame } from "lucide-react";
import { api, type Activity, type JournalEntry, type PlanOverview, type PlanWeek, type Side, type TacticsOverview } from "../../api";
import { ActivityCalendar } from "../../components/ActivityCalendar";
import { useFilters } from "../../filters";
import { BookWork } from "../books/BookWork";
import { RepertoireDrill } from "../openings/RepertoireDrill";
import { Cards } from "../review/Journal";
import { Trainer } from "../tactics/Trainer";
import { PageLoading } from "../../components/Loading";
import { SyncControl } from "../../components/SyncControl";
import { SafetyCheck } from "../think/SafetyCheck";
import { Scan } from "../think/Scan";

type StepKind = "review" | "new" | "play" | "plan";
interface Step {
  key: "puzzles" | "journal" | "repertoire" | "endgames" | "themes" | "slow" | "review" | "followups" | "weekly"
    | "endgame_session" | "opening" | "calc" | "master" | "game" | "scan" | "safety" | "book";
  kind: StepKind;
  title: string; due: number; done: number; minutes: number; why: string;
  /** Tactics review: how many are due in all, and the day's cap (the rest wait for tomorrow). */
  waiting?: number; cap?: number;
  /** New puzzles: the day's goal, today's Lichess puzzles, and the plan sessions earned today. */
  goal?: number; puzzles?: number; credit?: number; book?: { seconds: number; puzzles: number }; lichess?: { puzzles: number; solved: number; seconds: number; sittings: number };
  /** Endgame session: positions needed for it to count. Opening study: the gap to prepare. */
  need?: number; focus?: string | null; gap?: { label: string; line: string; club_pct: number; mine: number } | null;
  week_games?: number; week_sessions?: number; target?: number | null;
  /** What's due in this step, each with its own page (endgame path topics, puzzle sets, study tests). */
  items?: { title: string; href: string; kind: string; source?: string; lesson?: { title: string; href: string } | null }[];
  /** The review step: a game played in the last two days (the step comes first). */
  fresh?: boolean;
  href?: string | null;
  next?: { title: string; href: string; action: string; clean: number; need: number; recent?: number; window?: number } | null;
  color?: Side | null; study_id?: string | null; game?: { id: string; opponent: string; date: string } | null;
}
interface RhythmDay {
  date: string; weekday: string; today: boolean; past: boolean;
  blocks: { key: string; label: string; kind: StepKind | "mix"; done: boolean | null }[];
}
interface TodayData {
  steps: Step[]; total_due: number; minutes: number;
  mix: { review: number; new: number; play: number };
  week: { n: number; start: string; end: string; days: RhythmDay[] };
}
const KIND_LABEL: Record<StepKind, string> = { review: "Review", new: "New", play: "Play", plan: "Plan" };

const INLINE = new Set(["puzzles", "journal", "repertoire", "slow", "scan", "safety"]);
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Today() {
  const [data, setData] = useState<TodayData | null>(null);
  const [running, setRunning] = useState<Step["key"] | null>(null);
  const [upNext, setUpNext] = useState<Step | null>(null);   // after a step: what comes next (you choose to go on)
  const [finished, setFinished] = useState<Step["key"] | null>(null);
  const [bookOpen, setBookOpen] = useState(0);               // counts up to open the book form
  const [started, setStarted] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const [tov, setTov] = useState<TacticsOverview | null>(null);
  const [cards, setCards] = useState<JournalEntry[] | null>(null);
  const { filters } = useFilters();
  const lastKey = useRef<Step["key"] | null>(null);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [plan, setPlan] = useState<{ ov: PlanOverview; week: PlanWeek } | null>(null);

  const load = useCallback(() => fetch("/api/today").then((r) => r.json()).then((d: TodayData) => { setData(d); return d; }), []);
  useEffect(() => { load(); }, [load]);
  // the side column: streak, calendar and this week's targets (refreshed when you come back from a step)
  const loadSide = useCallback(() => {
    api.activity().then(setActivity).catch(() => {});
    api.plan().then((ov) => api.planWeek(Math.max(1, ov.today.week)).then((week) => setPlan({ ov, week }))).catch(() => {});
  }, []);
  useEffect(() => { loadSide(); }, [loadSide]);
  useEffect(() => { if (!started) return; const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, [started]);

  const open = async (s: Step) => {
    if (s.key === "book") {               // the form is in the step itself
      setBookOpen((n) => n + 1);
      document.getElementById("book-step")?.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }
    if (!started) setStarted(Date.now());
    lastKey.current = s.key;
    if (s.key === "puzzles" || s.key === "slow") {
      if (!tov) setTov(await api.tacticsOverview(filters));
    }
    if (s.key === "journal") {
      const j = await api.journal();
      setCards(j.entries.filter((e) => e.is_due));
    }
    if (s.key === "endgames" || s.key === "themes" || s.key === "followups" || s.key === "endgame_session"
        || s.key === "opening" || s.key === "calc" || s.key === "master" || s.key === "game") {
      window.location.hash = s.href ?? (s.key === "themes" ? "#/tactics" : s.key === "followups" ? "#/games"
        : s.key === "opening" ? "#/openings/repertoire" : "#/endgames");
      return;
    }
    if (s.key === "review" && s.game) { window.location.hash = `#/games/${s.game.id}`; return; }
    if (s.key === "weekly") {
      window.location.hash = "#/plan?tab=review";
      return;
    }
    setRunning(s.key);
    window.scrollTo({ top: 0 });
  };
  const nextPending = (d: TodayData, after: Step["key"] | null) => {
    const order = d.steps.filter((s) => s.due > 0);
    const i = after ? d.steps.findIndex((s) => s.key === after) : -1;
    return order.find((s) => d.steps.indexOf(s) > i && INLINE.has(s.key)) ?? null;
  };
  const back = async () => {
    setRunning(null);
    loadSide();
    const d = await load();
    setFinished(lastKey.current);
    setUpNext(nextPending(d, lastKey.current) ?? nextPending(d, null));
    window.scrollTo({ top: 0 });
  };
  const startAll = () => {
    if (!data) return;
    const first = upNext ?? nextPending(data, null);
    setUpNext(null);
    if (first) open(first);
  };

  if (!data) return <PageLoading label="Loading…" />;

  if (running === "puzzles" || running === "slow") {
    if (!tov) return <PageLoading label="Loading…" />;
    const slowFocus = running === "slow" ? data.steps.find((x) => x.key === "slow")?.focus : null;
    return <Trainer key={running} mode={running === "puzzles" ? "due" : "slow"} motif={slowFocus === "openings" ? "openings" : null} guessable={tov.guessable}
      steps={tov.slow_puzzle} rule={tov.session_rule} onExit={back} />;
  }
  if (running === "scan") return <Scan onExit={back} />;
  if (running === "safety") return <SafetyCheck onExit={back} />;
  if (running === "journal" && cards) {
    return (
      <section className="page wide">
        <header className="page-head compact"><div><button className="back-btn" onClick={back}>← Today's session</button>
          <h1>Error journal cards</h1></div></header>
        <Cards entries={cards} allDone={false} onDone={back} />
      </section>
    );
  }
  if (running === "repertoire") {
    const s = data.steps.find((x) => x.key === "repertoire");
    return <RepertoireDrill color={(s?.color ?? "black") as Side} onExit={back} />;
  }

  const pending = data.steps.filter((s) => s.due > 0);
  const elapsed = started ? (now - started) / 1000 : 0;

  const tracked = data.steps.filter((s) => s.due > 0 || s.done > 0);
  const doneCount = tracked.filter((s) => s.due === 0).length;
  const first = pending[0] ?? null;

  return (
    <section className="page wide today">
      <header className="page-head">
        <div>
          <h1>Today's session</h1>
          <p className="muted">
            {pending.length ? `${pending.length} thing${pending.length === 1 ? "" : "s"} to do, about ${data.minutes} minutes: ${mixText(data.mix)}.`
              : "Nothing due right now. A slow tactics session or a serious game is always worth it."}
            {" "}Each step comes back here when you finish.
          </p>
        </div>
        <div className="today-actions">
          {started && <span className="timer-pill" title="Time in this session">⏱ {mmss(elapsed)}</span>}
          {/* new games bring their review (and, once reviewed, their follow-ups) into the session */}
          <SyncControl last={plan ? plan.ov.last_sync : undefined} auto
            onSynced={(r) => { if (r.added) { load(); loadSide(); } }} />
        </div>
      </header>

      <div className="today-layout">
        <div className="today-main">
          {tracked.length > 0 && (
            <div className="today-progress" aria-label={`${doneCount} of ${tracked.length} done today`}>
              <div className="progress"><div style={{ width: `${(100 * doneCount) / tracked.length}%` }} /></div>
              <span className="small muted num">{doneCount} of {tracked.length} done today</span>
            </div>
          )}

          {finished ? (
            <div className={`banner ${upNext ? "" : "good"} next-banner`}>
              <strong>{upNext ? `Next: ${upNext.title}` : "✓ That's everything due today."}</strong>
              <span className="small">{upNext ? upNext.why : "Well done. A serious game or a review is the best use of any time left."}</span>
              {upNext && (
                <div className="row">
                  <button className="primary" onClick={startAll}>Go on ▶</button>
                  <button onClick={() => { setUpNext(null); setFinished(null); }}>Stop here</button>
                </div>
              )}
            </div>
          ) : first ? (
            <div className="up-next">
              <div className="up-next-text">
                <span className="eyebrow">Up next{pending.length > 1 ? ` · 1 of ${pending.length}` : ""} · about {first.minutes || 5} min</span>
                <strong className="up-next-title">{first.title}</strong>
                <span className="small">{first.why} <span className="muted">{stepDue(first)}</span></span>
              </div>
              <button className="primary up-next-go" onClick={() => (INLINE.has(first.key) ? startAll() : open(first))}>
                {started ? "Continue" : "Start"} ▶
              </button>
            </div>
          ) : (
            <div className="banner good next-banner"><strong>✓ Nothing due.</strong>
              <span className="small">Good time for a <a href="#/tactics/slow">slow tactics session</a> or a serious game (do the <a href="#/warmup">warm-up</a> first).</span></div>
          )}

          <ol className="today-steps">
            {data.steps.map((s) => {
              const state = s.due > 0 ? "todo" : s.done > 0 ? "done" : "none";
              const no = pending.indexOf(s) + 1;
              return (
                <li key={s.key} id={s.key === "book" ? "book-step" : undefined}
                  className={`today-step ${s.key === "book" && state === "none" ? "book" : state}`}>
                  <span className="step-mark" aria-hidden>{state === "done" ? "✓" : state === "none" ? "–" : no}</span>
                  <div className="step-main">
                    <strong>{s.title} <span className={`kind-badge ${s.kind}`}>{KIND_LABEL[s.kind]}</span></strong>
                    <span className="small muted">{s.why}</span>
                    <span className="small">
                      {s.due > 0 ? <>{stepDue(s)}</> : null}
                      {s.done > 0 && <span className="good-ink">{s.due > 0 ? " · " : ""}{doneText(s)}</span>}
                      {s.due === 0 && s.done === 0 && s.key !== "book" && <span className="muted">Nothing due</span>}
                    </span>
                    {s.key === "book" && <BookWork openSignal={bookOpen} onChanged={() => { load(); loadSide(); }} />}
                    {s.key === "followups" && s.items && s.items.length > 0 && (
                      <ul className="followup-list">
                        {s.items.map((it) => (
                          <li key={it.href}>
                            <a href={it.href}>{it.title}</a> <span className="small muted">from your game {it.source}</span>
                            {it.lesson && <> · <a className="small" href={it.lesson.href}>lesson: {it.lesson.title}</a></>}
                          </li>
                        ))}
                      </ul>
                    )}
                    {s.key !== "followups" && s.items && s.items.length > 0 && (
                      <span className="step-items">
                        {s.items.map((it) => <a key={it.href} className="step-chip" href={it.href}>{it.title}</a>)}
                      </span>
                    )}
                    {s.due === 0 && s.next && (
                      <span className="small">Next on the endgame path: <a href={s.next.href}>{s.next.action}: {s.next.title}</a>
                        {s.next.recent ? <span className="muted"> ({s.next.clean} clean in your last {s.next.recent};
                          mastered at {s.next.need} of {s.next.window ?? 10})</span> : null}</span>
                    )}
                  </div>
                  {s.due > 0 && s.key !== "book" && (
                    <button onClick={() => open(s)} title={INLINE.has(s.key) ? undefined : "Opens on its own page"}>
                      {INLINE.has(s.key) ? "Start" : "Open"}
                    </button>
                  )}
                </li>
              );
            })}
          </ol>
          <p className="small"><a href="#/warmup">Playing a serious game now? Do the five-minute warm-up first →</a></p>
          <p className="small muted">Endgame tests, game reviews and the training from them open on their own page; come back here
            afterwards and the list updates.</p>
        </div>

        <aside className="today-side">
          {activity && (
            <div className="card streak-card">
              <div className={`streak-big${activity.streak ? " on" : ""}`}>
                <span className="streak-icon"><Flame size={22} /></span>
                <span className="streak-n num">{activity.streak}</span>
                <span className="streak-label">day{activity.streak === 1 ? "" : "s"} in a row</span>
              </div>
              <p className="small muted">
                {activity.active_today ? "You've trained today." : activity.streak ? "Train today to keep it going." : "Any training today starts a streak."}
                {activity.best_streak > 1 && ` Best: ${activity.best_streak} days.`}
              </p>
            </div>
          )}
          {activity && (
            <div className="card">
              <h2>Study days</h2>
              <ActivityCalendar data={activity} />
            </div>
          )}
          <RhythmCard week={data.week} />
          {plan && <WeekCard ov={plan.ov} week={plan.week} />}
        </aside>
      </div>
    </section>
  );
}

function mixText(m: TodayData["mix"]): string {
  const parts = [m.review && `${m.review} review`, m.new && `${m.new} new`, m.play && `${m.play} to play`].filter(Boolean);
  return parts.join(", ") || "plan work";
}

/** The plan week at a glance: what each day holds (tactics every day; endgames, openings and games on theirs). */
function RhythmCard({ week }: { week: TodayData["week"] }) {
  return (
    <div className="card rhythm-card">
      <div className="card-head">
        <h2>Week {week.n} rhythm</h2>
        <a className="small" href="#/plan">Plan →</a>
      </div>
      <ol className="rhythm">
        {week.days.map((d) => (
          <li key={d.date} className={d.today ? "today" : d.past ? "past" : ""}>
            <span className="rh-day">{d.weekday.slice(0, 3)}</span>
            <span className="rh-blocks">
              {d.blocks.filter((b) => b.key !== "tactics").map((b) => (
                <span key={b.key} className={`rh-block ${b.kind}${b.done === true ? " done" : b.done === false && d.past && b.key === "endgame" ? " missed" : ""}`}
                  title={b.done === true ? "Done" : b.done === false && d.past && b.key === "endgame" ? "Not done (a missed endgame session carries over)" : undefined}>
                  {b.done === true ? "✓ " : ""}{b.label}
                </span>
              ))}
              {d.blocks.length === 1 && <span className="rh-block mix muted">Tactics and reviews only</span>}
            </span>
          </li>
        ))}
      </ol>
      <p className="small muted">Every day: tactics review and new puzzles, plus the lines and cards that are due.</p>
    </div>
  );
}

/** This week's plan targets, compact. */
function WeekCard({ ov, week }: { ov: PlanOverview; week: PlanWeek }) {
  const entries = Object.entries(week.targets);
  const met = entries.filter(([k, t]) => (k === "blitz_max" ? (week.counts[k] ?? 0) <= t : (week.counts[k] ?? 0) >= t)).length;
  return (
    <div className="card week-card">
      <div className="card-head">
        <h2>Week {week.week} targets</h2>
        <a className="small" href="#/plan">Plan →</a>
      </div>
      <ul className="mini-targets">
        {entries.map(([k, t]) => {
          const n = week.counts[k] ?? 0;
          const isMax = k === "blitz_max";
          const ok = isMax ? n <= t : n >= t;
          const pct = Math.min(100, (100 * n) / Math.max(1, t));
          return (
            <li key={k} className={ok && !isMax ? "met" : isMax && n > t ? "over" : ""}>
              <span className="mt-label">{ov.target_labels[k] ?? k}</span>
              <span className="num small">{n}{isMax ? ` (max ${t})` : ` / ${t}`}</span>
              <span className="mini-bar"><span style={{ width: `${pct}%` }} /></span>
            </li>
          );
        })}
      </ul>
      <p className="small muted">{met} of {entries.length} on track this week.</p>
    </div>
  );
}

function stepDue(s: Step): string {
  switch (s.key) {
    case "puzzles": return `${s.due} due today${s.waiting && s.waiting > s.due ? ` (${s.waiting - s.due} more wait for tomorrow: ${s.cap} a day)` : ""}`;
    case "journal": return `${s.due} card${s.due === 1 ? "" : "s"} due`;
    case "repertoire": return `${s.due} line${s.due === 1 ? "" : "s"} due${s.color ? ` (${s.color})` : ""}${s.waiting ? ` (${s.waiting} more wait for the next days: ${s.cap} a day)` : ""}`;
    case "endgames": return `${s.due} to review`;
    case "themes": return `${s.due} theme${s.due === 1 ? "" : "s"} to review`;
    case "slow": return `${s.due} more new puzzle${s.due === 1 ? "" : "s"} today, or 15 minutes`;
    case "endgame_session": return `${s.due} more position${s.due === 1 ? "" : "s"} or puzzles for a session`;
    case "opening": return s.gap ? `${s.gap.label} after ${s.gap.line || "the start"}${s.gap.mine ? ` · in ${s.gap.mine} of your games` : ""}` : "your Gaps tab";
    case "calc": case "master": return "about 20–25 minutes";
    case "game": return `${s.week_games ?? 0} of ${s.target ?? 3} serious games this week`;
    case "review": return s.game ? `${s.due > 1 ? `${s.due} games waiting · ` : ""}first: vs ${s.game.opponent}, ${s.game.date}` : `${s.due} waiting`;
    case "followups": return `${s.due} thing${s.due === 1 ? "" : "s"} to train`;
    case "weekly": return "most answers are suggested";
    case "book": return `${s.week_sessions ?? 0} of ${s.target ?? 0} book sessions this week`;
    case "scan": return "one round of 8 positions, about 3 minutes";
    case "safety": return `${s.due} more move${s.due === 1 ? "" : "s"} to check today`;
  }
}

function doneText(s: Step): string {
  switch (s.key) {
    case "slow": {
      const from = [s.lichess?.puzzles && `${s.lichess.puzzles} on Lichess`, s.book?.puzzles && `${s.book.puzzles} from a book`].filter(Boolean);
      const li = from.length ? ` (${from.join(", ")})` : "";
      const n = s.puzzles ?? s.done;
      if (!n) return `✓ ${Math.round((s.book?.seconds ?? 0) / 60)} minutes of book tactics · counts for the plan`;
      return s.due ? `${n} new so far today${li}` : `✓ ${n} new puzzle${n === 1 ? "" : "s"} today${li}${s.credit ? " · counts for the plan" : ""}`;
    }
    case "endgame_session": return s.due ? `${s.done} so far` : "✓ session done today";
    case "opening": return "✓ opening work done today";
    case "calc": return "✓ calculation session done";
    case "master": return "✓ master game studied";
    case "game": return `✓ ${s.done} serious game${s.done === 1 ? "" : "s"} today`;
    case "puzzles": return `${s.done} reviewed today`;
    case "journal": return `${s.done} card${s.done === 1 ? "" : "s"} done today`;
    case "repertoire": return `${s.done} lines drilled today`;
    case "endgames": return `${s.done} endgame positions today`;
    case "themes": return `${s.done} library puzzles today`;
    case "weekly": return "✓ next week's focus is set";
    case "followups": return `${s.done} done today`;
    case "book": return `✓ ${s.done} minutes today`;
    case "scan": return s.due ? `${s.done} positions so far` : `✓ ${s.done} positions scanned today`;
    case "safety": return `${s.done} moves checked today`;
    default: return "";
  }
}
