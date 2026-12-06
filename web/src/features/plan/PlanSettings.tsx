// Plan settings: when the 16 weeks start, the goals, and the repertoire names the plan shows.
// Display settings (theme, board colours, sounds) are in the sidebar's Settings dialog.
import { useEffect, useMemo, useState } from "react";
import { api, type PlanOverview } from "../../api";

type Rep = PlanOverview["settings"]["repertoire"];

const WHITE_CHOICES = ["1.e4", "1.d4", "1.c4", "1.Nf3"];
const VS_E4 = ["Caro-Kann (1...c6)", "1...e5", "Sicilian (1...c5)", "French (1...e6)", "Scandinavian (1...d5)"];
const VS_D4 = ["Slav (1...c6)", "Queen's Gambit Declined (1...d5 2.c4 e6)", "King's Indian (1...Nf6, ...g6)", "Nimzo/Queen's Indian (1...Nf6, ...e6)"];

const addDays = (iso: string, n: number) => {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d;
};
const fmt = (d: Date) => d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: "numeric" });

// the tab remounts with the saved values after a save: remember it briefly so it can say so
let savedAt = 0;

export function PlanSettings({ ov, onSaved }: { ov: PlanOverview; onSaved: () => void }) {
  const s = ov.settings;
  const [start, setStart] = useState(s.start_date);
  const [account, setAccount] = useState<string | null>(null);
  useEffect(() => { api.profile().then((p) => setAccount(p.username)).catch(() => {}); }, []);
  const [lo, setLo] = useState(String(s.target_rapid[0]));
  const [hi, setHi] = useState(String(s.target_rapid[1]));
  const [puzzle, setPuzzle] = useState(String(s.puzzle_rating_start));
  const [rep, setRep] = useState<Rep>(s.repertoire);
  // weekly targets per phase: what's in use now (0 = off); the plan's numbers are shown beside them
  const phases = Object.keys(ov.phase_targets).sort();
  const keys = Object.keys(ov.target_labels).filter((k) => phases.some((ph) => k in ov.phase_targets[ph].default) || k in (s.target_overrides ? Object.assign({}, ...Object.values(s.target_overrides)) : {}));
  const initialTargets = () => Object.fromEntries(phases.map((ph) => [ph,
    Object.fromEntries(keys.map((k) => [k, String(ov.phase_targets[ph].current[k] ?? 0)]))])) as Record<string, Record<string, string>>;
  const [targets, setTargets] = useState(initialTargets);
  const overrides = useMemo(() => {
    const out: Record<string, Record<string, number>> = {};
    for (const ph of phases) for (const k of keys) {
      const v = Number(targets[ph][k]);
      if (v !== (ov.phase_targets[ph].default[k] ?? 0)) (out[ph] ??= {})[k] = v;
    }
    return out;
  }, [targets]); // eslint-disable-line react-hooks/exhaustive-deps
  const [state, setState] = useState<{ kind: "idle" | "saving" | "saved" | "error"; msg?: string }>(
    () => ({ kind: Date.now() - savedAt < 4000 ? "saved" : "idle" }));

  const changes = useMemo(() => {
    const out: { key: string; value: unknown }[] = [];
    if (start !== s.start_date) out.push({ key: "start_date", value: start });
    if (Number(lo) !== s.target_rapid[0] || Number(hi) !== s.target_rapid[1]) out.push({ key: "target_rapid", value: [Number(lo), Number(hi)] });
    if (Number(puzzle) !== s.puzzle_rating_start) out.push({ key: "puzzle_rating_start", value: Number(puzzle) });
    const r = (x: string | null) => (x ?? "").trim() || null;
    if (r(rep.white) !== r(s.repertoire.white) || r(rep.black_vs_e4) !== r(s.repertoire.black_vs_e4) || r(rep.black_vs_d4) !== r(s.repertoire.black_vs_d4))
      out.push({ key: "repertoire", value: rep });
    if (JSON.stringify(overrides) !== JSON.stringify(s.target_overrides ?? {})) out.push({ key: "target_overrides", value: overrides });
    return out;
  }, [start, lo, hi, puzzle, rep, s, overrides]);

  const problem =
    !/^\d{4}-\d{2}-\d{2}$/.test(start) ? "Pick a start date."
      : !(Number.isInteger(Number(lo)) && Number.isInteger(Number(hi)) && 400 <= Number(lo) && Number(lo) < Number(hi) && Number(hi) <= 3200)
        ? "The rapid target needs a low and a higher rating (400–3200)."
        : !(Number.isInteger(Number(puzzle)) && Number(puzzle) >= 400 && Number(puzzle) <= 3500) ? "The puzzle rating should be 400–3500."
          : phases.some((ph) => keys.some((k) => { const v = Number(targets[ph][k]); return targets[ph][k] === "" || !Number.isInteger(v) || v < 0 || v > 14; }))
            ? "Weekly targets are whole numbers from 0 to 14." : null;

  const save = async () => {
    if (problem || !changes.length) return;
    setState({ kind: "saving" });
    try {
      for (const c of changes) {
        const r = await fetch("/api/plan/settings", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c),
        });
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Couldn't save ${c.key}`);
      }
      setState({ kind: "saved" });
      savedAt = Date.now();
      onSaved();
    } catch (e) {
      setState({ kind: "error", msg: String((e as Error).message ?? e) });
    }
  };
  const reset = () => {
    setStart(s.start_date); setLo(String(s.target_rapid[0])); setHi(String(s.target_rapid[1]));
    setPuzzle(String(s.puzzle_rating_start)); setRep(s.repertoire); setTargets(initialTargets()); setState({ kind: "idle" });
  };

  // weeks run Monday to Sunday, so the plan ends on the Sunday of its 16th week
  const end = /^\d{4}-\d{2}-\d{2}$/.test(start)
    ? addDays(start, 16 * 7 - 1 - (new Date(start + "T12:00:00").getDay() + 6) % 7) : null;
  const startMoved = start !== s.start_date;
  const base = s.baseline ?? {};

  return (
    <div className="plan-narrow plan-settings">
      <div className="card">
        <h2>Dates</h2>
        <div className="form-grid">
          <label className="field">
            <span>Plan start</span>
            <input type="date" value={start} onChange={(e) => { setStart(e.target.value); setState({ kind: "idle" }); }} />
          </label>
          <div className="field">
            <span>Ends</span>
            <div className="field-value">{end ? fmt(end) : "–"} <span className="muted small">(16 weeks)</span></div>
          </div>
        </div>
        {startMoved && (
          <p className="note">Moving the start re-numbers the weeks: this week's targets, the tracker and the review sheets follow
            the new dates, and the baseline ratings are taken again from just before the new start. Counts you logged by hand
            stay with their week number.</p>
        )}
      </div>

      <div className="card">
        <h2>Goals</h2>
        <div className="form-grid">
          <label className="field">
            <span>Rapid target, from</span>
            <input type="number" inputMode="numeric" min={400} max={3200} step={10} value={lo} onChange={(e) => setLo(e.target.value)} />
          </label>
          <label className="field">
            <span>to</span>
            <input type="number" inputMode="numeric" min={400} max={3200} step={10} value={hi} onChange={(e) => setHi(e.target.value)} />
          </label>
          <label className="field">
            <span>Puzzle rating (start)</span>
            <input type="number" inputMode="numeric" min={400} max={3500} value={puzzle} onChange={(e) => setPuzzle(e.target.value)} />
          </label>
        </div>
        <p className="small muted">The target band shows on the rating chart and the plan page. Puzzle ratings aren't in your Lichess
          game data, so the starting one is entered here.</p>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Weekly targets</h2>
          <button className="small-btn" onClick={() => setTargets(Object.fromEntries(phases.map((ph) => [ph,
            Object.fromEntries(keys.map((k) => [k, String(ov.phase_targets[ph].default[k] ?? 0)]))])))}>Use the plan's numbers</button>
        </div>
        <p className="small muted">For a busy week or a lighter phase. 0 turns a target off (for the blitz limit: not tracked). The plan&apos;s number is shown under each box.</p>
        <div className="table-scroll">
          <table className="targets-table">
            <thead>
              <tr><th />{phases.map((ph) => (
                <th key={ph} className={Number(ph) === ov.today.phase ? "now" : ""}>
                  Phase {ph}<span className="small muted">weeks {ov.phases.find((x) => String(x.n) === ph)?.weeks.join("–")}</span>
                </th>))}</tr>
            </thead>
            <tbody>
              {keys.map((k) => (
                <tr key={k}>
                  <th scope="row">{ov.target_labels[k]}</th>
                  {phases.map((ph) => {
                    const def = ov.phase_targets[ph].default[k] ?? 0;
                    const changed = Number(targets[ph][k]) !== def;
                    return (
                      <td key={ph} className={Number(ph) === ov.today.phase ? "now" : ""}>
                        <input type="number" min={0} max={14} inputMode="numeric" className={changed ? "changed" : ""}
                          aria-label={`${ov.target_labels[k]}, phase ${ph}`} value={targets[ph][k]}
                          onChange={(e) => setTargets({ ...targets, [ph]: { ...targets[ph], [k]: e.target.value } })} />
                        <span className="plan-default">{def ? `plan ${def}` : "plan –"}</span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <h2>Repertoire</h2>
        <div className="form-grid rep-grid">
          <label className="field">
            <span>As White</span>
            <input list="rep-white" value={rep.white ?? ""} placeholder="Not chosen yet, e.g. 1.e4"
              onChange={(e) => setRep({ ...rep, white: e.target.value || null })} />
          </label>
          <label className="field">
            <span>As Black against 1.e4</span>
            <input list="rep-e4" value={rep.black_vs_e4 ?? ""} onChange={(e) => setRep({ ...rep, black_vs_e4: e.target.value })} />
          </label>
          <label className="field">
            <span>As Black against 1.d4</span>
            <input list="rep-d4" value={rep.black_vs_d4 ?? ""} onChange={(e) => setRep({ ...rep, black_vs_d4: e.target.value })} />
          </label>
        </div>
        <datalist id="rep-white">{WHITE_CHOICES.map((x) => <option key={x} value={x} />)}</datalist>
        <datalist id="rep-e4">{VS_E4.map((x) => <option key={x} value={x} />)}</datalist>
        <datalist id="rep-d4">{VS_D4.map((x) => <option key={x} value={x} />)}</datalist>
        <p className="small muted">These are the names the plan shows. The moves themselves live in{" "}
          <a href="#/openings/repertoire">My repertoire</a>.</p>
      </div>

      <div className="card">
        <h2>Set by the plan</h2>
        <dl className="facts">
          <div><dt>Serious game</dt><dd>Any rapid or classical game</dd></div>
          <div><dt>Lichess account</dt><dd>{account ?? "not connected"}<span className="muted small"> (change it in Settings)</span></dd></div>
          <div><dt>Baseline ratings</dt><dd>{Object.entries(base).length
            ? Object.entries(base).map(([k, v]) => `${k} ${v.rating}`).join(" · ")
            : "taken at the first sync"}<span className="muted small"> (your rating just before the start)</span></dd></div>
        </dl>
      </div>

      <div className={`save-bar${changes.length ? " dirty" : ""}`} role="region" aria-label="Save plan settings">
        <span className={`small ${problem || state.kind === "error" ? "bad-ink" : state.kind === "saved" ? "good-ink" : "muted"}`}>
          {problem ?? (state.kind === "error" ? state.msg
            : state.kind === "saving" ? "Saving…"
              : state.kind === "saved" && !changes.length ? "✓ Saved"
                : changes.length ? `${changes.length} unsaved change${changes.length === 1 ? "" : "s"}` : "No changes")}
        </span>
        <div className="row">
          <button onClick={reset} disabled={!changes.length || state.kind === "saving"}>Undo changes</button>
          <button className="primary" onClick={save} disabled={!!problem || !changes.length || state.kind === "saving"}>Save</button>
        </div>
      </div>
    </div>
  );
}
