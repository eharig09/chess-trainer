import { useEffect, useState } from "react";
import { api, type DrillSummary, type SafetySummary } from "../../api";
import { Routine } from "./Routine";
import { SafetyCheck } from "./SafetyCheck";
import { Scan } from "./Scan";
import { Worksheet } from "./Worksheet";

type Mode = "routine" | "calc" | "safe" | "scan" | null;
const MODES = ["routine", "calc", "safe", "scan"];

const ROUTINE_STEPS: [string, string][] = [
  ["changed", "What did the last move change?"], ["checks", "Every legal check"], ["candidates", "Candidate moves"],
  ["hanging", "Anything hanging?"], ["move", "The move itself"],
];
const CALC_PARTS: [string, string][] = [
  ["candidates", "Candidates"], ["line", "Main line"], ["defence", "Best defence"], ["evaluation", "Evaluation"],
];

const modeFromHash = (): Mode => {
  const sub = window.location.hash.replace(/^#\/think\/?/, "").split(/[/?]/)[0];
  return MODES.includes(sub) ? (sub as Mode) : null;
};

export function Think() {
  const [mode, setMode] = useState<Mode>(modeFromHash);
  const [sum, setSum] = useState<DrillSummary | null>(null);
  const [safe, setSafe] = useState<SafetySummary | null>(null);
  useEffect(() => {
    const on = () => setMode(modeFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => {
    if (mode) return;
    api.drillSummary().then(setSum).catch(() => setSum(null));
    api.safetySummary().then(setSafe).catch(() => setSafe(null));
  }, [mode]);

  const exit = () => { window.location.hash = "#/think"; };
  if (mode === "routine") return <Routine onExit={exit} />;
  if (mode === "calc") return <Worksheet onExit={exit} />;
  if (mode === "safe") return <SafetyCheck onExit={exit} />;
  if (mode === "scan") return <Scan onExit={exit} />;
  const sf = safe?.safety, sc = safe?.scan;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Think &amp; calculate</h1>
          <p className="muted">
            Your plan's in-game thinking routine and calculation sessions, on positions from your own games. The engine
            only grades after you've answered.
          </p>
        </div>
      </header>
      <div className="mode-grid two">
        <div className="card mode feature">
          <h3>Is my move safe?</h3>
          <p className="small">A move you played, drawn on the board. Safe, or not? If not, show the reply that punishes
            it. Half really handed your opponent a tactic ({safe?.pool ?? "…"} such moves in your games); half were sound.</p>
          {sf && sf.n > 0 ? (
            <p className="small muted">Last {sf.n}: {Math.round((100 * sf.ok) / sf.n)}% right · unsafe moves called safe:{" "}
              {sf.missed_blunders}/{sf.n_unsafe} · false alarms: {sf.false_alarms}/{sf.n_safe}
              {sf.wrong_reply ? ` · right instinct, wrong reply: ${sf.wrong_reply}` : ""}.</p>
          ) : <p className="small muted">Ten a day is on your plan.</p>}
          <a className="button primary" href="#/think/safe">Check my moves</a>
        </div>
        <div className="card mode feature">
          <h3>Scan: anything loose?</h3>
          <p className="small">Eight positions, 20 seconds each: mark every piece, yours or theirs, that's loose (one click)
            or already hanging (two). A three-minute warm-up for the "is anything loose?" habit.</p>
          {sc && sc.n > 0 ? (
            <p className="small muted">Last {sc.n}: {Math.round((100 * sc.ok) / sc.n)}% clean · hanging missed: {sc.missed_mine} of
              yours, {sc.missed_theirs} of theirs{sc.loose ? ` · loose missed: ${sc.missed_loose}` : ""}
              {sc.wrong_kind ? ` · wrong mark: ${sc.wrong_kind}` : ""} · marked but defended: {sc.extra}.</p>
          ) : <p className="small muted">One round a day is on your plan.</p>}
          <a className="button primary" href="#/think/scan">Start a scan</a>
        </div>
        <div className="card mode feature">
          <h3>Thinking routine</h3>
          <ol className="procedure static">
            {(sum?.routine_questions ?? []).map((q) => <li key={q.label}><strong>{q.label}:</strong> {q.text}</li>)}
          </ol>
          <p className="small muted">Each question is a task on the board: click what the last move attacks, find every check
            for both sides, pick candidates, spot hanging pieces, then play.</p>
          <a className="button primary" href="#/think/routine">Start the routine</a>
        </div>
        <div className="card mode feature">
          <h3>Calculation worksheet</h3>
          <p className="small">Candidates, your main line typed without moving pieces, the opponent's best defence, and an
            evaluation. The engine grades every part and every move of your line.</p>
          <p className="small muted">A session counts toward this week's "Calculation sessions" after
            {sum ? ` ${sum.rule.minutes} minutes or ${sum.rule.worksheets} worksheets` : " a few worksheets"}.</p>
          <a className="button primary" href="#/think/calc">Start a worksheet</a>
        </div>
      </div>

      {sum && (sum.counts.routine || sum.counts.calc) ? (
        <div className="report-grid" style={{ marginTop: "1rem" }}>
          <div className="card">
            <h2>Routine: average score by question</h2>
            <p className="small muted">Last 40 positions ({sum.counts.routine ?? 0} done in total).</p>
            <ScoreBars rows={ROUTINE_STEPS} data={sum.routine} />
          </div>
          <div className="card">
            <h2>Worksheet: average score by part</h2>
            <p className="small muted">Last 40 worksheets ({sum.counts.calc ?? 0} done in total).</p>
            <ScoreBars rows={CALC_PARTS} data={sum.calc} />
          </div>
        </div>
      ) : null}
      {sum && sum.sessions.length > 0 && (
        <div className="card">
          <h2>Recent sessions</h2>
          <table className="table compact">
            <thead><tr><th>Started</th><th>Kind</th><th className="num">Positions</th><th className="num">Minutes</th><th>Plan</th></tr></thead>
            <tbody>
              {sum.sessions.map((s) => (
                <tr key={s.id}>
                  <td>{s.started_at.slice(0, 16)}</td><td>{s.kind === "calc" ? "worksheet" : "routine"}</td>
                  <td className="num">{s.attempted}</td><td className="num">{Math.round(s.seconds / 60)}</td>
                  <td>{s.kind !== "calc" ? <span className="muted small">–</span> : s.counted
                    ? <span className="badge good">✓ counted</span> : <span className="muted small">too short</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function ScoreBars({ rows, data }: { rows: [string, string][]; data: Record<string, { n: number; avg: number }> }) {
  return (
    <ul className="rate-bars">
      {rows.map(([k, label]) => {
        const d = data[k];
        return (
          <li key={k} className={!d ? "few" : ""} title={d ? `${d.avg}% average over ${d.n}` : "No data yet"}>
            <span className="rb-name">{label}</span>
            <span className="rb-bar"><span style={{ width: `${d?.avg ?? 0}%` }} /></span>
            <span className="rb-num num">{d ? `${d.avg}%` : "–"}</span>
            <span className="rb-n num muted">{d ? `n=${d.n}` : ""}</span>
          </li>
        );
      })}
    </ul>
  );
}
