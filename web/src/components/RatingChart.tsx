// Rating after each game over time: one series on one axis, the plan's target as a labelled band, a hover
// crosshair with the game's details, and a table view of the same numbers.
import { useEffect, useMemo, useRef, useState } from "react";
import { shortDate } from "../lib/format";

export interface RatingPoint { id: string; date: string; rating: number; diff: number | null; result: string; opponent: string }

const W = 820, H = 260, PAD = { l: 44, r: 16, t: 14, b: 26 };
const GAP_DAYS = 120;                  // longer breaks in play aren't joined by a line
const day = (iso: string) => Date.parse(`${iso}T12:00:00Z`) / 86400000;

type Range = "3m" | "1y" | "all" | "plan";

export function RatingChart({ points, target, planStart, label }: {
  points: RatingPoint[]; target?: [number, number]; planStart?: string; label: string;
}) {
  const [range, setRange] = useState<Range>("1y");
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const svgRef = useRef<SVGSVGElement>(null);
  const games = points.some((p) => p.opponent);       // game ratings (vs a day-by-day puzzle rating)

  const shown = useMemo(() => {
    if (!points.length) return [];
    const last = day(points[points.length - 1].date);
    const from = range === "3m" ? last - 92 : range === "1y" ? last - 366 : range === "plan" && planStart ? day(planStart) : -Infinity;
    const list = points.filter((p) => day(p.date) >= from);
    return list.length >= 2 ? list : points.slice(-Math.max(2, list.length));
  }, [points, range, planStart]);
  useEffect(() => setHover(null), [range, points]);

  if (!points.length) return <p className="muted">{/puzzle/i.test(label) ? "No puzzle rating history yet: it needs your Lichess token." : "No rated games at this speed yet."}</p>;

  const x0 = day(shown[0].date), x1 = Math.max(day(shown[shown.length - 1].date), x0 + 1);
  const vals = shown.map((p) => p.rating);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (target) { lo = Math.min(lo, target[0]); hi = Math.max(hi, target[1]); }
  const step = hi - lo > 400 ? 100 : 50;
  lo = Math.floor((lo - 20) / step) * step;
  hi = Math.ceil((hi + 20) / step) * step;
  const sx = (d: number) => PAD.l + ((d - x0) / (x1 - x0)) * (W - PAD.l - PAD.r);
  const sy = (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * (H - PAD.t - PAD.b);

  // line segments, broken at long gaps
  const segs: string[] = [];
  const lone: RatingPoint[] = [];       // a game with no neighbour within the gap: drawn as a dot
  let cur = "";
  shown.forEach((p, i) => {
    const pt = `${sx(day(p.date)).toFixed(1)},${sy(p.rating).toFixed(1)}`;
    const gap = i > 0 && day(p.date) - day(shown[i - 1].date) > GAP_DAYS;
    const gapNext = i === shown.length - 1 || day(shown[i + 1].date) - day(p.date) > GAP_DAYS;
    if ((i === 0 || gap) && gapNext) lone.push(p);
    if (!cur || gap) {
      if (cur) segs.push(cur);
      cur = `M${pt}`;
    } else cur += `L${pt}`;
  });
  if (cur) segs.push(cur);

  const grid: number[] = [];
  for (let v = lo; v <= hi; v += step) grid.push(v);
  const spanDays = x1 - x0;
  const ticks: { d: number; text: string }[] = [];
  const start = new Date(shown[0].date), end = new Date(shown[shown.length - 1].date);
  if (spanDays > 800) {
    for (let y = start.getFullYear() + 1; y <= end.getFullYear(); y++) ticks.push({ d: day(`${y}-01-01`), text: String(y) });
  } else {
    const m = new Date(start.getFullYear(), start.getMonth() + 1, 1);
    const every = spanDays > 200 ? 2 : 1;
    for (let k = 0; m <= end; k++, m.setMonth(m.getMonth() + 1)) {
      if (k % every) continue;
      const iso = `${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}-01`;
      ticks.push({ d: day(iso), text: m.toLocaleDateString("en-US", { month: "short", ...(m.getMonth() === 0 ? { year: "2-digit" } : {}) }) });
    }
  }

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = svgRef.current!.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * W;
    let best = 0, bd = Infinity;
    shown.forEach((p, i) => { const d = Math.abs(sx(day(p.date)) - x); if (d < bd) { bd = d; best = i; } });
    setHover(best);
  };
  const hp = hover !== null ? shown[hover] : null;
  const first = shown[0].rating, lastR = shown[shown.length - 1].rating;
  const change = lastR - first;
  const best = Math.max(...vals);

  return (
    <div className="rating-chart">
      <div className="row spread">
        <div>
          <strong>{label} rating</strong>
          <span className="small muted"> · now <strong className="num">{lastR}</strong>
            {" · "}<span className={change >= 0 ? "good-ink" : "bad-ink"}>{change >= 0 ? "+" : ""}{change}</span> over this range
            {" · "}best {best}{target ? ` · target ${target[0]}–${target[1]}` : ""}</span>
        </div>
        <div className="seg compact" role="group" aria-label="Time range">
          {([["3m", "3 months"], ["1y", "1 year"], ["all", "All"], ...(planStart ? [["plan", "Since plan"]] : [])] as [Range, string][]).map(([k, t]) => (
            <button key={k} aria-pressed={range === k} onClick={() => setRange(k)}>{t}</button>
          ))}
        </div>
      </div>
      <div className="chart-wrap">
        <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} role="img" onMouseMove={onMove} onMouseLeave={() => setHover(null)}
          aria-label={`${label} rating from ${shown[0].rating} to ${lastR} between ${shown[0].date} and ${shown[shown.length - 1].date}`}>
          {target && (
            <g className="rc-target">
              <rect x={PAD.l} width={W - PAD.l - PAD.r} y={sy(target[1])} height={sy(target[0]) - sy(target[1])} />
              <text x={W - PAD.r - 6} y={sy(target[1]) + 13} textAnchor="end">Target {target[0]}–{target[1]}</text>
            </g>
          )}
          {grid.map((v) => (
            <g key={v}>
              <line className="rc-grid" x1={PAD.l} x2={W - PAD.r} y1={sy(v)} y2={sy(v)} />
              <text className="rc-axis" x={PAD.l - 8} y={sy(v) + 4} textAnchor="end">{v}</text>
            </g>
          ))}
          {ticks.filter((t) => t.d >= x0 && t.d <= x1).map((t) => (
            <text key={t.d} className="rc-axis" x={sx(t.d)} y={H - 6} textAnchor="middle">{t.text}</text>
          ))}
          {planStart && day(planStart) >= x0 && day(planStart) <= x1 && (
            <g className="rc-mark">
              <line x1={sx(day(planStart))} x2={sx(day(planStart))} y1={PAD.t} y2={H - PAD.b} />
              <text x={sx(day(planStart)) - 4} y={PAD.t + 10} textAnchor="end">Plan start</text>
            </g>
          )}
          {segs.map((d, i) => <path key={i} className="rc-line" d={d} />)}
          {(shown.length < 40 ? shown : lone).map((p) => <circle key={p.id} className="rc-dot" cx={sx(day(p.date))} cy={sy(p.rating)} r={2.5} />)}
          {hp && (
            <g className="rc-hover">
              <line x1={sx(day(hp.date))} x2={sx(day(hp.date))} y1={PAD.t} y2={H - PAD.b} />
              <circle cx={sx(day(hp.date))} cy={sy(hp.rating)} r={5} />
            </g>
          )}
        </svg>
        {hp && (
          <div className="rc-tip" style={{ left: `${(sx(day(hp.date)) / W) * 100}%`, top: `${(sy(hp.rating) / H) * 100}%` }}>
            <strong className="num">{hp.rating}</strong>
            {hp.diff !== null && <span className={hp.diff >= 0 ? "good-ink" : "bad-ink"}> {hp.diff >= 0 ? "+" : ""}{hp.diff}</span>}
            <span className="small muted"> · {shortDate(hp.date)}</span>
            {hp.opponent && <div className="small">{hp.result} vs {hp.opponent}</div>}
          </div>
        )}
      </div>
      <button className="link small" onClick={() => setTable(!table)}>{table ? "Hide" : "Show"} the numbers</button>
      {table && (
        <div className="rc-table">
          <table className="table compact">
            <thead><tr><th>Date</th><th className="num">Rating</th><th className="num">Change</th>{games && <><th>Result</th><th>Opponent</th></>}</tr></thead>
            <tbody>
              {[...shown].reverse().map((p) => (
                <tr key={p.id}><td className="date">{shortDate(p.date)}</td><td className="num">{p.rating}</td>
                  <td className="num">{p.diff === null ? "–" : (p.diff > 0 ? `+${p.diff}` : p.diff)}</td>
                  {games && <><td>{p.result}</td><td>{p.opponent}</td></>}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
