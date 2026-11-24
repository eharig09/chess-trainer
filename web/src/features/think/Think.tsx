import { useEffect, useState } from "react";
import { api, type DrillSummary } from "../../api";
import { Routine } from "./Routine";
import { Worksheet } from "./Worksheet";

type Mode = "routine" | "calc" | null;

const ROUTINE_STEPS: [string, string][] = [
  ["changed", "What did the last move change?"], ["checks", "Every legal check"], ["candidates", "Candidate moves"],
  ["hanging", "Anything hanging?"], ["move", "The move itself"],
];
const CALC_PARTS: [string, string][] = [
  ["candidates", "Candidates"], ["line", "Main line"], ["defence", "Best defence"], ["evaluation", "Evaluation"],
];

const modeFromHash = (): Mode => {
  const sub = window.location.hash.replace(/^#\/think\/?/, "").split(/[/?]/)[0];
  return sub === "routine" || sub === "calc" ? sub : null;
};

export function Think() {
  const [mode, setMode] = useState<Mode>(modeFromHash);
  const [sum, setSum] = useState<DrillSummary | null>(null);
  useEffect(() => {
    const on = () => setMode(modeFromHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => { if (!mode) api.drillSummary().then(setSum).catch(() => setSum(null)); }, [mode]);

  const exit = () => { window.location.hash = "#/think"; };
  if (mode === "routine") return <Routine onExit={exit} />;
  if (mode === "calc") return <Worksheet onExit={exit} />;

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
