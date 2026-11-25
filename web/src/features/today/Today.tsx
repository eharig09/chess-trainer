// Today's session: everything due, in order, one button. Each step runs right here and comes back to the list;
// "Start" walks through the steps that still have work, one after another.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type JournalEntry, type Side, type TacticsOverview } from "../../api";
import { useFilters } from "../../filters";
import { RepertoireDrill } from "../openings/RepertoireDrill";
import { Cards } from "../review/Journal";
import { Trainer } from "../tactics/Trainer";

interface Step {
  key: "puzzles" | "journal" | "repertoire" | "endgames" | "slow" | "review" | "weekly";
  title: string; due: number; done: number; minutes: number; why: string;
  color?: Side | null; study_id?: string | null; game?: { id: string; opponent: string; date: string } | null;
}
interface TodayData { steps: Step[]; total_due: number; minutes: number }

const INLINE = new Set(["puzzles", "journal", "repertoire", "slow"]);
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export function Today() {
  const [data, setData] = useState<TodayData | null>(null);
  const [running, setRunning] = useState<Step["key"] | null>(null);
  const [upNext, setUpNext] = useState<Step | null>(null);   // after a step: what comes next (you choose to go on)
  const [finished, setFinished] = useState<Step["key"] | null>(null);
  const [started, setStarted] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const [tov, setTov] = useState<TacticsOverview | null>(null);
  const [cards, setCards] = useState<JournalEntry[] | null>(null);
  const { filters } = useFilters();
  const lastKey = useRef<Step["key"] | null>(null);

  const load = useCallback(() => fetch("/api/today").then((r) => r.json()).then((d: TodayData) => { setData(d); return d; }), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (!started) return; const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, [started]);

  const open = async (s: Step) => {
    if (!started) setStarted(Date.now());
    lastKey.current = s.key;
    if (s.key === "puzzles" || s.key === "slow") {
      if (!tov) setTov(await api.tacticsOverview(filters));
    }
    if (s.key === "journal") {
      const j = await api.journal();
      setCards(j.entries.filter((e) => e.is_due));
    }
    if (s.key === "endgames" && s.study_id) { window.location.hash = `#/endgames/study/${encodeURIComponent(s.study_id)}?mode=test`; return; }
    if (s.key === "review" && s.game) { window.location.hash = `#/games/${s.game.id}`; return; }
    if (s.key === "weekly") {
      window.location.hash = "#/plan";
      window.setTimeout(() => document.getElementById("weekly-review")?.scrollIntoView({ behavior: "smooth" }), 600);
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

  if (!data) return <section className="page"><p className="muted">Loading…</p></section>;

  if (running === "puzzles" || running === "slow") {
    if (!tov) return <section className="page"><p className="muted">Loading…</p></section>;
    return <Trainer key={running} mode={running === "puzzles" ? "due" : "slow"} motif={null} guessable={tov.guessable}
      steps={tov.slow_puzzle} rule={tov.session_rule} onExit={back} />;
  }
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
  const inlinePending = pending.filter((s) => INLINE.has(s.key));
  const elapsed = started ? (now - started) / 1000 : 0;

  return (
    <section className="page today">
      <header className="page-head">
        <div>
          <h1>Today's session</h1>
          <p className="muted">
            {pending.length ? `${pending.length} thing${pending.length === 1 ? "" : "s"} to do, about ${data.minutes} minutes.`
              : "Nothing due right now. A slow tactics session or a serious game is always worth it."}
            {" "}Each step comes back here when you finish.
          </p>
        </div>
        <div className="today-actions">
          {started && <span className="timer-pill" title="Time in this session">⏱ {mmss(elapsed)}</span>}
          {inlinePending.length > 0 && !upNext && (
            <button className="primary" onClick={startAll}>{started ? "Continue" : "Start"} ▶</button>
          )}
        </div>
      </header>

      {finished && (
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
      )}

      <ol className="today-steps">
        {data.steps.map((s) => {
          const state = s.due > 0 ? "todo" : s.done > 0 ? "done" : "none";
          const no = pending.indexOf(s) + 1;
          return (
            <li key={s.key} className={`today-step ${state}`}>
              <span className="step-mark" aria-hidden>{state === "done" ? "✓" : state === "none" ? "–" : no}</span>
              <div className="step-main">
                <strong>{s.title}</strong>
                <span className="small muted">{s.why}</span>
                <span className="small">
                  {s.due > 0 ? <>{stepDue(s)}</> : null}
                  {s.done > 0 && <span className="good-ink">{s.due > 0 ? " · " : ""}{doneText(s)}</span>}
                  {s.due === 0 && s.done === 0 && <span className="muted">Nothing due</span>}
                </span>
              </div>
              {s.due > 0 && (
                <button onClick={() => open(s)} title={INLINE.has(s.key) ? undefined : "Opens on its own page"}>
                  {INLINE.has(s.key) ? "Start" : "Open"}
                </button>
              )}
            </li>
          );
        })}
      </ol>
      <p className="small"><a href="#/warmup">Playing a serious game now? Do the five-minute warm-up first →</a></p>
      <p className="small muted">Endgame tests and the game review open on their own page; come back here afterwards and the
        list updates.</p>
    </section>
  );
}

function stepDue(s: Step): string {
  switch (s.key) {
    case "puzzles": return `${s.due} due`;
    case "journal": return `${s.due} card${s.due === 1 ? "" : "s"} due`;
    case "repertoire": return `${s.due} line${s.due === 1 ? "" : "s"} due (${s.color})`;
    case "endgames": return `${s.due} test${s.due === 1 ? "" : "s"} due`;
    case "slow": return "15 minutes or 10 puzzles";
    case "review": return s.game ? `vs ${s.game.opponent}, ${s.game.date}` : `${s.due} waiting`;
    case "weekly": return "most answers are suggested";
  }
}

function doneText(s: Step): string {
  switch (s.key) {
    case "slow": return s.due ? `${s.done} puzzles so far today` : "✓ a full session done today";
    case "puzzles": return `${s.done} puzzles done today`;
    case "journal": return `${s.done} cards done today`;
    case "repertoire": return `${s.done} lines drilled today`;
    case "endgames": return `${s.done} tests done today`;
    case "weekly": return "✓ next week's focus is set";
    default: return "";
  }
}
