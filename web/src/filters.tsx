// Global game filter (date range + time control). Every report view reads it from context,
// so choosing "blitz since 2020" once applies across openings, tactics and endgames.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { Filters, Meta } from "./api";

const DEFAULT: Filters = { dateFrom: null, dateTo: null, speeds: [], timeControls: [], ratedOnly: false };
const KEY = "ct.filters";

type Ctx = { filters: Filters; setFilters: (f: Filters) => void };
const FilterContext = createContext<Ctx>({ filters: DEFAULT, setFilters: () => {} });

export function FilterProvider({ children }: { children: ReactNode }) {
  const [filters, setFilters] = useState<Filters>(() => {
    try {
      return { ...DEFAULT, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
    } catch {
      return DEFAULT;
    }
  });
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(filters)), [filters]);
  return <FilterContext.Provider value={{ filters, setFilters }}>{children}</FilterContext.Provider>;
}

export const useFilters = () => useContext(FilterContext);

const isoDaysAgo = (days: number) => new Date(Date.now() - days * 864e5).toISOString().slice(0, 10);

const PRESETS: { id: string; label: string; from: () => string | null }[] = [
  { id: "all", label: "All time", from: () => null },
  { id: "2020", label: "Since 2020", from: () => "2020-01-01" },
  { id: "12m", label: "Last 12 months", from: () => isoDaysAgo(365) },
  { id: "90d", label: "Last 90 days", from: () => isoDaysAgo(90) },
];

function toggle(list: string[], v: string) {
  return list.includes(v) ? list.filter((x) => x !== v) : [...list, v];
}

export function FilterBar({ meta }: { meta: Meta | null }) {
  const { filters: f, setFilters } = useFilters();
  const [custom, setCustom] = useState(false);
  const activePreset = custom || f.dateTo ? "custom" : PRESETS.find((p) => p.from() === f.dateFrom)?.id ?? "custom";

  const tcs = (meta?.time_controls ?? []).filter((t) => !f.speeds.length || f.speeds.includes(t.speed));

  return (
    <div className="filterbar" role="group" aria-label="Game filters">
      <label className="field">
        <span>Dates</span>
        <select
          value={activePreset}
          onChange={(e) => {
            const id = e.target.value;
            setCustom(id === "custom");
            if (id !== "custom") setFilters({ ...f, dateFrom: PRESETS.find((p) => p.id === id)!.from(), dateTo: null });
          }}
        >
          {PRESETS.map((p) => (
            <option key={p.id} value={p.id}>{p.label}</option>
          ))}
          <option value="custom">Custom…</option>
        </select>
      </label>
      {activePreset === "custom" && (
        <>
          <label className="field">
            <span>From</span>
            <input type="date" value={f.dateFrom ?? ""} min={meta?.date_min} max={meta?.date_max}
              onChange={(e) => setFilters({ ...f, dateFrom: e.target.value || null })} />
          </label>
          <label className="field">
            <span>To</span>
            <input type="date" value={f.dateTo ?? ""} min={meta?.date_min} max={meta?.date_max}
              onChange={(e) => setFilters({ ...f, dateTo: e.target.value || null })} />
          </label>
        </>
      )}

      <div className="field">
        <span>Speed</span>
        <div className="chips">
          {(meta?.speeds ?? []).map((s) => (
            <button key={s.speed} className="chip" aria-pressed={f.speeds.includes(s.speed)}
              onClick={() => setFilters({ ...f, speeds: toggle(f.speeds, s.speed), timeControls: [] })}>
              {s.speed} <small>{s.n}</small>
            </button>
          ))}
        </div>
      </div>

      <label className="field">
        <span>Time control</span>
        <select
          value={f.timeControls[0] ?? ""}
          onChange={(e) => setFilters({ ...f, timeControls: e.target.value ? [e.target.value] : [] })}
        >
          <option value="">Any</option>
          {tcs.map((t) => (
            <option key={t.time_control} value={t.time_control}>
              {formatTc(t.time_control)} · {t.n} games
            </option>
          ))}
        </select>
      </label>

      <label className="field inline">
        <input type="checkbox" checked={f.ratedOnly} onChange={(e) => setFilters({ ...f, ratedOnly: e.target.checked })} />
        <span>Rated only</span>
      </label>

      {(f.dateFrom || f.dateTo || f.speeds.length || f.timeControls.length || f.ratedOnly) ? (
        <button className="link" onClick={() => { setCustom(false); setFilters(DEFAULT); }}>Reset</button>
      ) : null}
    </div>
  );
}

export function formatTc(tc: string) {
  const [base, inc] = tc.split("+").map(Number);
  if (Number.isNaN(base)) return tc;
  const mins = base / 60;
  return `${Number.isInteger(mins) ? mins : mins.toFixed(1)}+${inc}`;
}

export const useFilterKey = () => {
  const { filters } = useFilters();
  return useMemo(() => JSON.stringify(filters), [filters]);
};
