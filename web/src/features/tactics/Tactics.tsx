import { shortDate } from "../../lib/format";
import { useCallback, useEffect, useState } from "react";
import { api, type Meta, type MissRate, type TacticsMode, type TacticsOverview } from "../../api";
import { FilterBar, useFilterKey, useFilters } from "../../filters";
import { Trainer } from "./Trainer";
import { LibrarySession } from "../practice/LibrarySession";
import { LibrarySets } from "../practice/SetCards";
import type { LibSet } from "../../api";
import { InlineLoading } from "../../components/Loading";

type Run = { mode: TacticsMode; motif: string | null };

export function Tactics({ meta }: { meta: Meta | null }) {
  // deep links: #/tactics/report, #/tactics/slow, #/tactics/slow?focus=openings, #/tactics/missed, #/tactics/allowed,
  // #/tactics/due
  const sub = window.location.hash.replace(/^#\/tactics\/?/, "").split(/[/?]/)[0];
  const focus = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("focus");
  const [tab, setTab] = useState<"train" | "report">(sub === "report" ? "report" : "train");
  const [ov, setOv] = useState<TacticsOverview | null>(null);
  const [run, setRun] = useState<Run | null>(
    ["slow", "missed", "allowed", "due"].includes(sub)
      ? { mode: sub as TacticsMode, motif: sub === "slow" && focus === "openings" ? "openings" : null } : null);
  const [error, setError] = useState(false);
  const { filters } = useFilters();
  const fkey = useFilterKey();

  const load = useCallback(() => {
    api.tacticsOverview(filters).then((o) => { setOv(o); setError(false); }).catch(() => setError(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fkey]);
  useEffect(() => { load(); }, [load]);

  const libTheme = sub === "library" ? window.location.hash.split("/")[3]?.split("?")[0] : null;
  const gameId = sub === "game" ? window.location.hash.split("/")[3]?.split("?")[0] : null;
  if (libTheme) return <LibrarySession key={libTheme} theme={libTheme} back="#/tactics" backLabel="Tactics" />;

  if (gameId && ov) {   // the tactics from one reviewed game (a follow-up from the review)
    return <Trainer key={`game-${gameId}`} mode="game" motif={gameId} guessable={ov.guessable}
      steps={ov.slow_puzzle} rule={ov.session_rule} onExit={() => window.history.back()} />;
  }
  if (run && ov) {
    return <Trainer key={`${run.mode}-${run.motif}`} mode={run.mode} motif={run.motif} guessable={ov.guessable}
      steps={ov.slow_puzzle} rule={ov.session_rule} onExit={() => { setRun(null); window.location.hash = "#/tactics"; load(); }} />;
  }

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Tactics</h1>
          <p className="muted">
            Positions from your own games: shots you missed, shots your mistakes gave away, and quiet positions where
            the right answer is that there is no tactic.
          </p>
        </div>
        <div className="seg">
          <button aria-pressed={tab === "train"} onClick={() => setTab("train")}>Train</button>
          <button aria-pressed={tab === "report"} onClick={() => setTab("report")}>What I miss</button>
        </div>
      </header>
      {error && <p className="callout">Couldn't load tactics. Is the API running?</p>}
      {!ov ? <InlineLoading label="Loading…" /> : tab === "train" ? <><Start ov={ov} onStart={setRun} /><Library /></> : <Report ov={ov} meta={meta} onTrain={(m) => setRun({ mode: "motif", motif: m })} />}
    </section>
  );
}

/** The puzzle library by theme, with mastery per theme. */
function Library() {
  const [d, setD] = useState<{ sets: LibSet[]; rating: { rating: number; games: number }; total: number } | null>(null);
  useEffect(() => { api.practiceLibrary("tactics").then(setD).catch(() => setD(null)); }, []);
  if (!d || !d.total) return null;
  const byState = [...d.sets].sort((a, b) => Number(b.status.review_due) - Number(a.status.review_due));
  return (
    <section className="card library-card">
      <div className="card-head">
        <h2>Puzzle library by theme</h2>
        <span className="lib-rating" title="Your library rating: puzzles are picked near it and it moves with every puzzle">
          Library rating {d.rating.rating}{d.rating.games ? <span className="muted small"> · {d.rating.games} puzzles</span> : null}
        </span>
      </div>
      <p className="small muted">{d.total.toLocaleString()} puzzles from the Lichess puzzle database. Practise one theme at a time;
        a theme is mastered at 8 solved out of the last 10, then comes back for short reviews.</p>
      <MixPicker sets={d.sets} />
      <LibrarySets sets={byState} hrefFor={(id) => `#/tactics/library/${id}`} />
    </section>
  );
}

const MIX_KEY = "trainer.puzzleMix";

/** Random puzzles from any theme, or from a mix you pick (remembered for next time). The theme stays hidden until
 *  you've answered, as in a game; each puzzle still counts toward its own theme. */
function MixPicker({ sets }: { sets: LibSet[] }) {
  const [picked, setPicked] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem(MIX_KEY) ?? "[]").filter((x: string) => sets.some((s) => s.id === x)); } catch { return []; }
  });
  const [open, setOpen] = useState(false);
  const save = (next: string[]) => { setPicked(next); localStorage.setItem(MIX_KEY, JSON.stringify(next)); };
  const toggle = (id: string) => save(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]);
  const href = (ids: string[]) => `#/tactics/library/mix${ids.length ? `?themes=${ids.join(",")}` : ""}`;
  return (
    <div className="mix-picker">
      <div className="row wrap">
        <strong>Random puzzles</strong>
        <a className="button primary small-btn" href={href([])} title="Any theme in the library">🎲 Any theme</a>
        {picked.length > 0 && <a className="button small-btn" href={href(picked)}>Mix of {picked.length}: start</a>}
        <button className="link small" onClick={() => setOpen(!open)} aria-expanded={open}>
          {open ? "Done choosing" : picked.length ? "Change the mix" : "Choose a mix of themes"}</button>
      </div>
      {open && (
        <div className="mix-chips" role="group" aria-label="Themes in the mix">
          {sets.filter((s) => s.count > 0).map((s) => (
            <button key={s.id} className={`chip${picked.includes(s.id) ? " on" : ""}`} aria-pressed={picked.includes(s.id)}
              onClick={() => toggle(s.id)}>{s.title}</button>
          ))}
          {picked.length > 0 && <button className="link small" onClick={() => save([])}>Clear</button>}
        </div>
      )}
    </div>
  );
}

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function Start({ ov, onStart }: { ov: TacticsOverview; onStart: (r: Run) => void }) {
  const c = ov.counts;
  const [opDay, setOpDay] = useState<number | null | undefined>(undefined);
  useEffect(() => { api.openingPuzzles().then((r) => setOpDay(r.settings.day)).catch(() => {}); }, []);
  const [motif, setMotif] = useState<string>(ov.motif_options[0]?.key ?? "");
  const d = ov.decisions;
  return (
    <div className="tactics-start">
      <div className="card feature">
        <h2>Slow session</h2>
        <p>
          The plan's slow-puzzle routine on positions from your games that reward slow thinking: combinations of two or
          more moves, and quiet positions where a capture or check tempts you. You aren't told whether a tactic exists:
          decide first, then solve. Puzzles due for review stay in their own mode below.
        </p>
        <ol className="procedure static">
          {ov.slow_puzzle.map((s) => <li key={s}>{s}</li>)}
        </ol>
        <p className="small muted">
          Your slow sittings add up across the day: every {ov.session_rule.minutes} minutes or{" "}
          {ov.session_rule.puzzles} puzzles of them is a session toward this week's tactics target.
        </p>
        <div className="row wrap">
          <button className="primary" onClick={() => onStart({ mode: "slow", motif: null })}>Start slow session</button>
          <button onClick={() => onStart({ mode: "slow", motif: "openings" })}
            title="Library puzzles from games in the openings of your repertoire, and tactics from your own games in them">
            From my openings</button>
        </div>
        <p className="small muted">{opDay === undefined ? null : opDay === null ? "The opening puzzle day is off" : `${DAYS[opDay]}s the day's new puzzles come from your openings`}
          {opDay !== undefined && <>: puzzles Lichess tagged with an opening of your repertoire, some from your opponents' side, plus
          positions from your own games in those openings. Choose the day and the openings in{" "}
          <a href="#/plan?tab=settings">My plan → Settings</a>.</>}</p>
      </div>

      <div className="mode-grid">
        <ModeCard title="Shots I missed" n={c.missed} text="You had a winning tactic and played something else."
          onClick={() => onStart({ mode: "missed", motif: null })} />
        <ModeCard title="Shots I allowed" n={c.allowed} text="Your mistake gave the opponent a tactic. Play their side and find it."
          onClick={() => onStart({ mode: "allowed", motif: null })} />
        <ModeCard title="Due for review" n={c.due} text="Puzzles you got wrong, spaced out: 1, 3, 7, 16, 35, 80 days."
          onClick={() => onStart({ mode: "due", motif: null })} disabled={c.due === 0} />
        <div className="card mode">
          <h3>One motif</h3>
          <select value={motif} onChange={(e) => setMotif(e.target.value)}>
            {ov.motif_options.map((m) => <option key={m.key} value={m.key}>{m.label} ({m.n})</option>)}
          </select>
          <button onClick={() => onStart({ mode: "motif", motif })} disabled={!motif}>Train this motif</button>
        </div>
      </div>

      <div className="card">
        <h2>Progress</h2>
        <p className="small muted">
          {c.seen} of {c.missed + c.allowed + c.quiet} positions tried so far.
          {d.tactic_n > 0 && ` In slow sessions you spotted ${d.tactic_seen} of ${d.tactic_n} tactics and recognised ${d.quiet_seen} of ${d.quiet_n} quiet positions.`}
        </p>
        {ov.days.length > 0 ? (
          // each day's sittings added up: the slow work (which earns plan sessions) beside everything else
          <table className="table compact">
            <thead>
              <tr><th rowSpan={2}>Day</th><th colSpan={3} className="center">Slow sessions</th><th rowSpan={2}>Plan</th><th colSpan={3} className="center">Puzzle practice</th></tr>
              <tr><th className="num">Puzzles</th><th className="num">Right</th><th className="num">Min</th><th className="num">Puzzles</th><th className="num">Right</th><th className="num">Min</th></tr>
            </thead>
            <tbody>
              {ov.days.map(({ day, slow: s, practice: pr }) => (
                <tr key={day}>
                  <td className="date">{shortDate(day)}</td>
                  {s.attempted || s.lichess?.puzzles || s.book?.seconds ? <>
                    <td className="num">
                      {s.attempted}{s.lichess?.puzzles ? <span className="muted"> + {s.lichess.puzzles} Lichess</span> : null}
                      {s.book?.seconds ? <span className="muted"> + {s.book.puzzles || ""} book</span> : null}</td>
                    <td className="num">{s.solved + (s.lichess?.solved ?? 0)}</td>
                    <td className="num">{Math.round((s.seconds + (s.lichess?.seconds ?? 0) + (s.book?.seconds ?? 0)) / 60)}</td></>
                    : <td colSpan={3} className="muted small center">none</td>}
                  <td>{s.credit ? <span className="badge good">✓ {s.credit} session{s.credit === 1 ? "" : "s"}</span>
                    : s.attempted || s.lichess?.puzzles || s.book?.seconds ? <span className="muted small">not yet</span> : null}</td>
                  {pr.attempted ? <><td className="num" title={pr.modes.join(", ")}>{pr.attempted}</td><td className="num">{pr.solved}</td><td className="num">{Math.round(pr.seconds / 60)}</td></>
                    : <td colSpan={3} className="muted small center">none</td>}
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p className="muted small">No sessions yet.</p>}
      </div>
    </div>
  );
}

function ModeCard({ title, n, text, onClick, disabled }: { title: string; n: number; text: string; onClick: () => void; disabled?: boolean }) {
  return (
    <div className="card mode">
      <h3>{title} <span className="muted num">{n}</span></h3>
      <p className="small muted">{text}</p>
      <button onClick={onClick} disabled={disabled || n === 0}>Start</button>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ report
const pct = (x: number | null | undefined) => (x === null || x === undefined ? "–" : `${Math.round(x)}%`);

function RateBars({ rows, labelFn }: { rows: MissRate[]; labelFn?: (r: MissRate) => string }) {
  return (
    <ul className="rate-bars">
      {rows.map((r) => (
        <li key={r.key} className={r.n < 5 ? "few" : ""}
          title={`${r.missed} missed of ${r.n} chances${r.n < 5 ? " (too few to judge)" : ""}`}>
          <span className="rb-name">{labelFn ? labelFn(r) : r.label ?? r.key}</span>
          <span className="rb-bar"><span style={{ width: `${r.rate ?? 0}%` }} /></span>
          <span className="rb-num num">{pct(r.rate)}</span>
          <span className="rb-n num muted">{r.missed}/{r.n}</span>
        </li>
      ))}
    </ul>
  );
}

function Report({ ov, meta, onTrain }: { ov: TacticsOverview; meta: Meta | null; onTrain: (motif: string) => void }) {
  const r = ov.report;
  const motifs = r.by_motif.filter((m) => m.n >= 1);
  const top = motifs.filter((m) => m.n >= 5).sort((a, b) => (b.rate ?? 0) - (a.rate ?? 0))[0];
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
  return (
    <>
      <FilterBar meta={meta} />
      <div className="tiles">
        <div className="tile"><span className="tile-num">{pct(r.mine.rate)}</span>
          <span className="tile-label">of your tactical chances missed ({r.mine.missed} of {r.mine.n})</span></div>
        <div className="tile"><span className="tile-num">{r.allowed.n}</span>
          <span className="tile-label">tactics your mistakes gave away · opponents took {r.allowed.punished}</span></div>
        <div className="tile"><span className="tile-num">{r.false_alarms.count}</span>
          <span className="tile-label">false alarms: a capture or check that didn't work, in {r.false_alarms.n} quiet positions</span></div>
      </div>
      {top && (
        <p className="hint">
          Your weakest motif with enough examples: <strong>{top.label}</strong>, missed {top.missed} of {top.n} times
          ({pct(top.rate)}).{" "}
          {ov.motif_options.some((m) => m.key === top.key) && (
            <button className="link" onClick={() => onTrain(top.key)}>Train {(top.label ?? top.key).toLowerCase()} puzzles →</button>
          )}
        </p>
      )}
      <div className="report-grid">
        <div className="card">
          <h2>Miss rate by motif</h2>
          <p className="small muted">Your own chances in games, by pattern. A position can have several. Faded rows have fewer than 5 examples.</p>
          <RateBars rows={motifs} />
        </div>
        <div className="report-col">
          <div className="card"><h3>By game phase</h3><RateBars rows={r.by_phase} labelFn={(x) => cap(x.key)} /></div>
          <div className="card"><h3>By clock</h3><RateBars rows={r.by_clock} labelFn={(x) => cap(x.key)} /></div>
          <div className="card"><h3>By speed</h3><RateBars rows={r.by_speed} labelFn={(x) => cap(x.key)} /></div>
          <div className="card"><h3>By piece that starts it</h3><RateBars rows={r.by_piece} labelFn={(x) => cap(x.key)} /></div>
          <div className="card"><h3>Mate vs material</h3><RateBars rows={r.by_kind} labelFn={(x) => cap(x.key)} /></div>
        </div>
      </div>
      {ov.training.length > 0 && (
        <div className="card">
          <h2>Training here</h2>
          <RateBars rows={ov.training.map((t) => ({ key: t.key, label: t.label, n: t.n, missed: t.n - t.solved,
            rate: t.n ? (100 * (t.n - t.solved)) / t.n : null }))} />
          <p className="small muted">Share of puzzles failed, by motif, across all your attempts in this app.</p>
        </div>
      )}
    </>
  );
}
