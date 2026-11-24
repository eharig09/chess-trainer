import { useEffect, useMemo, useState } from "react";
import { api, type Side, type SquareMode, type SquareStats } from "../../api";
import { ALL_SQUARES, Board, type HeatCell } from "../../components/Board";
import { rampColor, rampStops } from "./logic";

type Metric = "misses" | "speed";

function useDarkMode() {
  const query = "(prefers-color-scheme: dark)";
  const [dark, setDark] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = (e: MediaQueryListEvent) => setDark(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return dark;
}

export function SquareStatsView() {
  const [mode, setMode] = useState<SquareMode>("find");
  const [orientation, setOrientation] = useState<Side>("white");
  const [metric, setMetric] = useState<Metric>("misses");
  const [data, setData] = useState<SquareStats | null>(null);
  const [error, setError] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const dark = useDarkMode();

  useEffect(() => {
    setError(false);
    api.squareStats(mode, mode === "color" ? undefined : orientation).then(setData).catch(() => setError(true));
  }, [mode, orientation]);

  const { heat, range } = useMemo(() => {
    const sq = data?.squares ?? {};
    const vals: Record<string, number> = {};
    for (const s of ALL_SQUARES) {
      const st = sq[s];
      if (!st) continue;
      if (metric === "misses") vals[s] = 1 - st.correct / st.attempts;
      else if (st.avg_ms) vals[s] = st.avg_ms / 1000;
    }
    const nums = Object.values(vals);
    const lo = metric === "misses" ? 0 : Math.min(...nums);
    const hi = metric === "misses" ? Math.max(0.5, ...nums) : Math.max(...nums);
    const heat: Record<string, HeatCell> = {};
    for (const [s, v] of Object.entries(vals)) {
      const t = hi > lo ? (v - lo) / (hi - lo) : 0;
      const c = rampColor(t, dark);
      heat[s] = { ...c, label: metric === "misses" ? `${Math.round(v * 100)}%` : `${v.toFixed(1)}s` };
    }
    // Squares never drilled: neutral, unlabeled
    for (const s of ALL_SQUARES) if (!heat[s]) heat[s] = { fill: dark ? "#2a2a28" : "#ecebe7", ink: dark ? "#96948b" : "#7a7870" };
    return { heat, range: nums.length ? { lo, hi } : null };
  }, [data, metric, dark]);

  const ranked = useMemo(() => {
    const list = Object.values(data?.squares ?? {}).map((s) => ({
      ...s,
      miss: 1 - s.correct / s.attempts,
    }));
    return metric === "misses"
      ? list.filter((s) => s.miss > 0).sort((a, b) => b.miss - a.miss || b.attempts - a.attempts).slice(0, 8)
      : list.filter((s) => s.avg_ms).sort((a, b) => (b.avg_ms ?? 0) - (a.avg_ms ?? 0)).slice(0, 8);
  }, [data, metric]);

  const hovered = hover ? data?.squares[hover] : null;
  const unit = metric === "misses" ? "%" : "s";
  const fmt = (v: number) => (metric === "misses" ? `${Math.round(v * 100)}${unit}` : `${v.toFixed(1)}${unit}`);

  return (
    <div className="stats">
      <div className="filterbar">
        <div className="field">
          <span>Drill</span>
          <div className="seg">
            {(["find", "name", "color"] as SquareMode[]).map((m) => (
              <button key={m} aria-pressed={mode === m} onClick={() => setMode(m)}>
                {m === "find" ? "Find" : m === "name" ? "Name" : "Light/dark"}
              </button>
            ))}
          </div>
        </div>
        {mode !== "color" && (
          <div className="field">
            <span>Side</span>
            <div className="seg">
              {(["white", "black"] as Side[]).map((o) => (
                <button key={o} aria-pressed={orientation === o} onClick={() => setOrientation(o)}>{o}</button>
              ))}
            </div>
          </div>
        )}
        <div className="field">
          <span>Show</span>
          <div className="seg">
            <button aria-pressed={metric === "misses"} onClick={() => setMetric("misses")}>Miss rate</button>
            <button aria-pressed={metric === "speed"} onClick={() => setMetric("speed")}>Avg time</button>
          </div>
        </div>
      </div>

      {error && <p className="callout">Can't reach the API. Start the server (see README).</p>}

      <div className="stats-grid">
        <div>
          <Board orientation={mode === "color" ? "white" : orientation} showCoords heat={heat} onSquareHover={setHover}
            ariaLabel={`Heatmap of ${metric === "misses" ? "miss rate" : "average answer time"} per square`} />
          <div className="legend" aria-hidden>
            <span>{range ? fmt(range.lo) : "–"}</span>
            <div className="legend-ramp" style={{ background: `linear-gradient(90deg, ${rampStops(dark).join(",")})` }} />
            <span>{range ? fmt(range.hi) : "–"}</span>
            <span className="legend-none">Not drilled yet</span>
          </div>
          <p className="tooltip-line" aria-live="polite">
            {hover
              ? hovered
                ? `${hover}: ${hovered.correct}/${hovered.attempts} correct · ${hovered.avg_ms ? (hovered.avg_ms / 1000).toFixed(2) + "s avg" : "no correct answers yet"}`
                : `${hover}: not drilled yet`
              : `Hover a square for details. ${dark ? "Brighter" : "Darker"} = weaker.`}
          </p>
        </div>

        <div>
          <h3>{metric === "misses" ? "Most-missed squares" : "Slowest squares"}</h3>
          {ranked.length ? (
            <table className="table">
              <thead>
                <tr><th>Square</th><th>Attempts</th><th>Miss rate</th><th>Avg time</th></tr>
              </thead>
              <tbody>
                {ranked.map((s) => (
                  <tr key={s.target}>
                    <td><strong>{s.target}</strong></td>
                    <td>{s.attempts}</td>
                    <td>{Math.round(s.miss * 100)}%</td>
                    <td>{s.avg_ms ? `${(s.avg_ms / 1000).toFixed(2)}s` : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">No data yet. Finish a session to see results here.</p>
          )}

          <h3>Recent sessions</h3>
          {data?.sessions.length ? (
            <table className="table">
              <thead>
                <tr><th>When (UTC)</th><th>Side</th><th>Correct</th><th>Accuracy</th><th>Avg time</th></tr>
              </thead>
              <tbody>
                {data.sessions.slice(0, 10).map((s) => (
                  <tr key={s.session_id}>
                    <td>{s.started.slice(0, 16)}</td>
                    <td>{s.orientation}</td>
                    <td>{s.correct}/{s.attempts}</td>
                    <td>{Math.round((100 * s.correct) / s.attempts)}%</td>
                    <td>{s.avg_ms ? `${(s.avg_ms / 1000).toFixed(2)}s` : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">No sessions yet.</p>
          )}
        </div>
      </div>
    </div>
  );
}
