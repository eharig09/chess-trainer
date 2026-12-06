// Play style: how I play compared with my opponents in the same games, and where my style works or costs me.
import { useEffect, useState } from "react";
import type { Meta } from "../../api";
import { FilterBar, useFilterKey, useFilters } from "../../filters";
import { shortDate } from "../../lib/format";
import { InlineLoading } from "../../components/Loading";

interface Metric { key: string; label: string; unit: string; more: string; me: number | null; opp: number | null; n: number; t: number; notable: boolean }
interface Axis { key: string; title: string; blurb: string; verdict: string; lean: number; metrics: Metric[] }
interface Acc { loss: number | null; mistakes: number | null; n: number }
interface Rate { n: number; ok: number; pct: number | null }
interface Report {
  games: number; axes: Axis[]; headlines: string[];
  accuracy: { key: string; label: string; me: Acc; opp: Acc }[];
  conversion: { me: Rate; opp: Rate }; holding: { me: Rate; opp: Rate };
  structures: { key: string; label: string; games: number; score: number | null; loss: number | null }[];
  sacrifices: { game_id: string; ply: number; date: string; opponent: string; result: string; san: string }[];
  sacrifices_total: number;
  thresholds: { critical_gap: number; mistake: number; clearly_better: number };
}

const fmt = (v: number | null, unit: string) =>
  v === null ? "–" : unit.startsWith("%") ? `${Math.round(v)}%` : v < 1 ? v.toFixed(2) : v.toFixed(1);

export function PlayStyle({ meta }: { meta: Meta | null }) {
  const { filters } = useFilters();
  const key = useFilterKey();
  const [r, setR] = useState<Report | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    setR(null); setError(false);
    const q = new URLSearchParams();
    if (filters.dateFrom) q.set("date_from", filters.dateFrom);
    if (filters.dateTo) q.set("date_to", filters.dateTo);
    filters.speeds.forEach((s) => q.append("speed", s));
    filters.timeControls.forEach((t) => q.append("tc", t));
    if (filters.ratedOnly) q.set("rated_only", "true");
    fetch(`/api/style?${q}`).then((x) => { if (!x.ok) throw new Error(); return x.json(); }).then(setR).catch(() => setError(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return (
    <section className="page wide style-page">
      <header className="page-head">
        <div>
          <h1>Play style</h1>
          <p className="muted">How you play compared with your opponents in the same games: players at your level, in the same
            openings and time controls. A difference is marked only when it holds up game after game, not just on average.
            Use the speed filter to look at rapid on its own.</p>
        </div>
      </header>
      <FilterBar meta={meta} />
      {error && <p className="callout">Couldn't load the style report.</p>}
      {!r && !error && <InlineLoading label="Reading your games… (the first time takes a few seconds)" />}
      {r && r.games === 0 && <p className="muted">No games match these filters.</p>}
      {r && r.games > 0 && <Body r={r} />}
    </section>
  );
}

function Body({ r }: { r: Report }) {
  return (
    <>
      <div className="card style-summary">
        <h3>What stands out in {r.games} games</h3>
        {r.headlines.length ? <ul>{r.headlines.map((h) => <li key={h}>{h}</li>)}</ul>
          : <p className="small muted">Nothing stands out yet: your style is close to your opponents' on every measure. More games
            will sharpen the picture.</p>}
      </div>

      <div className="style-axes">
        {r.axes.map((a) => (
          <div className="card style-axis" key={a.key}>
            <div className="row spread">
              <h3>{a.title}</h3>
              <span className={`badge ${a.lean ? "info" : ""}`}>{a.verdict}</span>
            </div>
            <p className="small muted">{a.blurb}</p>
            <ul className="duel">
              {a.metrics.map((m) => <Duel key={m.key} m={m} />)}
            </ul>
          </div>
        ))}
      </div>
      <p className="small muted duel-legend"><span className="sw me" /> you <span className="sw opp" /> your opponents ·
        <strong> ●</strong> a difference that holds up game after game; the rest are within what chance would give.</p>

      <div className="report-grid">
        <div className="report-col">
          <div className="card">
            <h3>Where your style works, and where it costs you</h3>
            <p className="small muted">Win chance lost per move on average, and the share of moves losing {r.thresholds.mistake}% or
              more. Sharp positions are ones with only one good move (the best is {r.thresholds.critical_gap}% better than any other).</p>
            <table className="table compact">
              <thead><tr><th>Position</th><th className="num">You</th><th className="num">Opponents</th><th className="num">Your moves</th></tr></thead>
              <tbody>
                {r.accuracy.map((x) => {
                  const worse = x.me.loss !== null && x.opp.loss !== null && x.me.loss - x.opp.loss >= 0.5;
                  const better = x.me.loss !== null && x.opp.loss !== null && x.opp.loss - x.me.loss >= 0.5;
                  return (
                    <tr key={x.key}>
                      <td>{x.label}</td>
                      <td className={`num ${worse ? "bad-ink" : better ? "good-ink" : ""}`}>−{x.me.loss ?? "–"}% <span className="muted small">({x.me.mistakes ?? "–"}%)</span></td>
                      <td className="num">−{x.opp.loss ?? "–"}% <span className="muted small">({x.opp.mistakes ?? "–"}%)</span></td>
                      <td className="num muted">{x.me.n}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="card">
            <h3>Pawn structure at move 20</h3>
            <p className="small muted">Your score by the kind of position on the board at move 20 (games that got that far).</p>
            <table className="table compact">
              <thead><tr><th>Structure</th><th className="num">Games</th><th className="num">Your score</th><th className="num">Middlegame loss</th></tr></thead>
              <tbody>
                {r.structures.map((s) => (
                  <tr key={s.key} className={s.games < 10 ? "muted" : ""}>
                    <td>{s.label}</td><td className="num">{s.games}</td>
                    <td className="num">{s.score === null ? "–" : `${s.score}%`}</td>
                    <td className="num">{s.loss === null ? "–" : `−${s.loss}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="report-col">
          <div className="tiles">
            <Tile label="Converting a clear edge" r={r.conversion} what={`games won after reaching ${r.thresholds.clearly_better}%+ win chance (from move 15)`} />
            <Tile label="Holding a bad position" r={r.holding} what={`games drawn or won after dropping to ${100 - r.thresholds.clearly_better}% or less`} />
          </div>
          <div className="card">
            <h3>Your sacrifices ({r.sacrifices_total})</h3>
            <p className="small muted">Two points or more given and not won back within two moves, where the engine says the position
              held up: material given for play rather than lost. Click a move to see the position.</p>
            {r.sacrifices.length === 0 ? <p className="muted small">None in these games.</p> : (
              <table className="table compact">
                <thead><tr><th>Date</th><th>Move</th><th>Opponent</th><th>Result</th></tr></thead>
                <tbody>
                  {r.sacrifices.map((s) => (
                    <tr key={`${s.game_id}-${s.ply}`}>
                      <td className="date">{shortDate(s.date)}</td>
                      <td><a href={`#/games/${s.game_id}?ply=${s.ply - 1}`} title="Open the game at this position">
                        <strong>{Math.ceil(s.ply / 2)}{s.ply % 2 ? "." : "..."}{s.san}</strong></a></td>
                      <td className="small">{s.opponent}</td>
                      <td className={`small ${s.result === "win" ? "good-ink" : s.result === "loss" ? "bad-ink" : ""}`}>{s.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <p className="small muted">How your clock affects all this is on the <a href="#/time">Time use</a> page.</p>
        </div>
      </div>
    </>
  );
}

function Duel({ m }: { m: Metric }) {
  const max = Math.max(m.me ?? 0, m.opp ?? 0) || 1;
  return (
    <li title={`${m.n} games · ${m.notable ? "holds up game after game" : "within what chance would give"} (t = ${m.t})`}>
      <span className="duel-label">{m.label}{m.notable && <strong className="duel-dot" aria-label="a real difference"> ●</strong>}
        <span className="muted small"> {m.unit.startsWith("%") ? m.unit.slice(2) : m.unit}</span></span>
      <span className="duel-bars">
        <span className="me" style={{ width: `${(100 * (m.me ?? 0)) / max}%` }} />
        <span className="opp" style={{ width: `${(100 * (m.opp ?? 0)) / max}%` }} />
      </span>
      <span className="duel-nums num"><strong>{fmt(m.me, m.unit)}</strong><span className="muted">{fmt(m.opp, m.unit)}</span></span>
    </li>
  );
}

function Tile({ label, r, what }: { label: string; r: { me: Rate; opp: Rate }; what: string }) {
  return (
    <div className="tile" title={what}>
      <span className="tile-label">{label}</span>
      <span className="tile-num">{r.me.pct === null ? "–" : `${r.me.pct}%`}</span>
      <span className="muted small">you ({r.me.ok} of {r.me.n}) · opponents {r.opp.pct === null ? "–" : `${r.opp.pct}%`}</span>
      <span className="muted small">{what}</span>
    </div>
  );
}
