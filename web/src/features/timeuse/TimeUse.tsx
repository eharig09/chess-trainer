// Time use: where my clock goes, mistakes as the clock runs down, games lost on time, and critical moments I rushed.
import { useEffect, useRef, useState } from "react";
import type { Meta } from "../../api";
import { FilterBar, useFilterKey, useFilters } from "../../filters";
import { shortDate } from "../../lib/format";
import { InlineLoading } from "../../components/Loading";

interface Rate { label: string; n: number; mistake_rate: number | null; blunder_rate: number | null }
interface Report {
  games: number; moves: number; losses: number; lost_on_time: number; lost_on_time_while_ok: number; time_trouble_games: number;
  checkpoints: Record<string, number>; curve: { move: number; left: number; n: number }[];
  by_spent: Rate[]; by_clock: Rate[];
  rushed: { game_id: string; ply: number; move: string; date: string; opponent: string; seconds: number; clock_left: number; loss: number; speed: string }[];
  rushed_total: number;
  on_time_games: { id: string; date: string; opponent: string; color: string; time_control: string; speed: string; win_at_end: number | null }[];
  thresholds: { blunder: number; mistake: number; critical_gap: number; rushed_seconds: number };
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const fmtTc = (tc: string) => { const [b, i] = tc.split("+"); return `${Math.round(+b / 60)}+${i}`; };

export function TimeUse({ meta }: { meta: Meta | null }) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [r, setR] = useState<Report | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    setR(null);
    const q = new URLSearchParams();
    if (filters.dateFrom) q.set("date_from", filters.dateFrom);
    if (filters.dateTo) q.set("date_to", filters.dateTo);
    filters.speeds.forEach((s) => q.append("speed", s));
    filters.timeControls.forEach((t) => q.append("tc", t));
    if (filters.ratedOnly) q.set("rated_only", "true");
    fetch(`/api/timeuse?${q}`).then((x) => x.json()).then(setR).catch(() => setError(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return (
    <section className="page wide timeuse">
      <header className="page-head">
        <div>
          <h1>Time use</h1>
          <p className="muted">Where your clock goes, what happens when it runs low, and the critical moments you rushed. Clock
            times come from your Lichess games; use the speed filter to compare rapid and blitz.</p>
        </div>
      </header>
      <FilterBar meta={meta} />
      {error && <p className="callout">Couldn't load the time report.</p>}
      {!r && !error && <InlineLoading label="Loading…" />}
      {r && r.games === 0 && <p className="muted">No games with clock times match these filters.</p>}
      {r && r.games > 0 && <Body r={r} />}
    </section>
  );
}

function Body({ r }: { r: Report }) {
  const cp = r.checkpoints;
  return (
    <>
      <div className="tiles">
        <div className="tile">
          <span className="tile-label">Lost on time</span>
          <span className="tile-num">{r.lost_on_time}</span>
          <span className="muted small">of {r.losses} losses ({r.losses ? Math.round((100 * r.lost_on_time) / r.losses) : 0}%)</span>
        </div>
        <div className="tile">
          <span className="tile-label">Games in time trouble</span>
          <span className="tile-num">{r.time_trouble_games}</span>
          <span className="muted small">of {r.games}: under a tenth of your time at some point</span>
        </div>
        {[20, 30].filter((m) => cp[m] !== undefined).map((m) => (
          <div className="tile" key={m}>
            <span className="tile-label">Time left at move {m}</span>
            <span className="tile-num">{cp[m]}%</span>
            <span className="muted small">of your starting clock (median)</span>
          </div>
        ))}
      </div>

      <div className="report-grid">
        <div className="report-col">
          <div className="card">
            <h3>Clock left by move</h3>
            <p className="small muted">Median share of your starting time left before each of your moves, over {r.games} games.</p>
            <ClockCurve curve={r.curve} />
          </div>
          <div className="card">
            <h3>Mistakes as the clock runs down</h3>
            <p className="small muted">Share of your moves that lost {r.thresholds.mistake}% or more win chance, by how much of your
              starting time was left. Late, low-clock positions are also harder ones, so read this as "what my moves look like
              then", not proof of cause.</p>
            <Bars rows={r.by_clock} />
          </div>
        </div>
        <div className="report-col">
          <div className="card">
            <h3>Critical moments you rushed ({r.rushed_total})</h3>
            <p className="small muted">Positions with only one good move (the best was {r.thresholds.critical_gap}% better than any
              other), where you moved in under {r.thresholds.rushed_seconds} seconds with time on the clock, and it cost
              {" "}{r.thresholds.mistake}% or more. These are the moments the plan's thinking routine is for. Click a move to see the position.</p>
            {r.rushed.length === 0 ? <p className="muted small">None in these games.</p> : (
              <div className="table-scroll"><table className="table compact">
                <thead><tr><th>Date</th><th>Move</th><th>Opponent</th><th className="num">Took · clock</th><th className="num">Cost</th></tr></thead>
                <tbody>
                  {r.rushed.map((x) => (
                    <tr key={`${x.game_id}-${x.ply}`}>
                      <td className="date">{shortDate(x.date)}</td>
                      <td className="nowrap"><a href={`#/games/${x.game_id}?ply=${x.ply - 1}`} title={`Open the game at this position (${x.speed})`}><strong>{x.move}</strong></a></td>
                      <td className="small">{x.opponent}</td>
                      <td className="num nowrap">{x.seconds} s <span className="muted">· {mmss(x.clock_left)}</span></td>
                      <td className="num bad-ink">−{x.loss}%</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            )}
          </div>
          <div className="card">
            <h3>Games lost on time</h3>
            {r.on_time_games.length === 0 ? <p className="muted small">None in these games.</p> : (
              <>
                <p className="small muted">{r.lost_on_time_while_ok
                  ? `${r.lost_on_time_while_ok} of them you were not worse when the flag fell.` : "In all of them you were already worse when the flag fell."}</p>
                <table className="table compact">
                  <thead><tr><th>Date</th><th>Opponent</th><th>Time</th><th className="num">Your win chance at the end</th></tr></thead>
                  <tbody>
                    {r.on_time_games.map((g) => (
                      <tr key={g.id}>
                        <td className="date"><a href={`#/games/${g.id}`} title="Open the game">{shortDate(g.date)}</a></td>
                        <td className="small">{g.opponent} <span className="muted">({g.color})</span></td>
                        <td className="small nowrap">{fmtTc(g.time_control)} {g.speed}</td>
                        <td className="num">{g.win_at_end === null ? "–" : `${g.win_at_end}%`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
          <details className="card">
            <summary>Mistakes by thinking time</summary>
            <p className="small muted">The longer you think, the higher this goes, because you think longest in hard positions.
              It doesn't mean thinking causes mistakes; it shows where your hard positions are.</p>
            <Bars rows={r.by_spent} />
          </details>
        </div>
      </div>
    </>
  );
}

function Bars({ rows }: { rows: Rate[] }) {
  const max = Math.max(1, ...rows.map((x) => x.mistake_rate ?? 0));
  return (
    <ul className="rate-bars">
      {rows.map((x) => (
        <li key={x.label} className={x.n < 30 ? "few" : ""} title={`${x.n} moves${x.n < 30 ? " (few: treat with care)" : ""}`}>
          <span className="rb-name">{x.label}</span>
          <span className="rb-bar"><span style={{ width: `${(100 * (x.mistake_rate ?? 0)) / max}%` }} /></span>
          <span className="rb-num num">{x.mistake_rate === null ? "–" : `${x.mistake_rate}%`}</span>
          <span className="rb-n num muted">{x.n}</span>
        </li>
      ))}
    </ul>
  );
}

const W = 560, H = 200, PAD = { l: 38, r: 12, t: 10, b: 24 };

function ClockCurve({ curve }: { curve: Report["curve"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const ref = useRef<SVGSVGElement>(null);
  if (curve.length < 2) return <p className="muted small">Not enough games yet.</p>;
  const maxMove = curve[curve.length - 1].move;
  const sx = (m: number) => PAD.l + ((m - 1) / Math.max(1, maxMove - 1)) * (W - PAD.l - PAD.r);
  const sy = (v: number) => PAD.t + (1 - v / 100) * (H - PAD.t - PAD.b);
  const d = curve.map((p, i) => `${i ? "L" : "M"}${sx(p.move).toFixed(1)},${sy(p.left).toFixed(1)}`).join("");
  const hp = hover !== null ? curve[hover] : null;
  return (
    <div className="chart-wrap clock-curve">
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Median share of starting time left by move number"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const b = ref.current!.getBoundingClientRect();
          const x = ((e.clientX - b.left) / b.width) * W;
          let best = 0, bd = Infinity;
          curve.forEach((p, i) => { const dd = Math.abs(sx(p.move) - x); if (dd < bd) { bd = dd; best = i; } });
          setHover(best);
        }}>
        {[0, 25, 50, 75, 100].map((v) => (
          <g key={v}>
            <line className="rc-grid" x1={PAD.l} x2={W - PAD.r} y1={sy(v)} y2={sy(v)} />
            <text className="rc-axis" x={PAD.l - 6} y={sy(v) + 4} textAnchor="end">{v}%</text>
          </g>
        ))}
        {[1, 10, 20, 30, 40, 50, 60].filter((m) => m <= maxMove).map((m) => (
          <text key={m} className="rc-axis" x={sx(m)} y={H - 6} textAnchor="middle">{m === 1 ? "move 1" : m}</text>
        ))}
        <path className="rc-line" d={d} />
        {hp && (
          <g className="rc-hover">
            <line x1={sx(hp.move)} x2={sx(hp.move)} y1={PAD.t} y2={H - PAD.b} />
            <circle cx={sx(hp.move)} cy={sy(hp.left)} r={5} />
          </g>
        )}
      </svg>
      {hp && (
        <div className="rc-tip" style={{ left: `${(sx(hp.move) / W) * 100}%`, top: `${(sy(hp.left) / H) * 100}%` }}>
          Move {hp.move}: <strong>{Math.round(hp.left)}%</strong> left
          <div className="small muted">median of {hp.n} games</div>
        </div>
      )}
    </div>
  );
}
