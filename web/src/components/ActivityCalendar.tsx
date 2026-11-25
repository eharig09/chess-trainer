// Study calendar: the last 16 weeks (one column per week, Monday at the top), shaded by how many kinds of
// training you did that day. Hover a day for what it was. A plain list of the days is one click away.
import { useMemo, useState } from "react";
import type { Activity } from "../api";

const WEEKS = 16;
const DAY_MS = 86400000;
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const parse = (s: string) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
const fmt = (d: Date) => d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });

export function ActivityCalendar({ data }: { data: Activity }) {
  const [hover, setHover] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const byDate = useMemo(() => new Map(data.days.map((d) => [d.date, d])), [data]);

  const today = parse(data.today);
  const monday = new Date(today.getTime() - ((today.getDay() + 6) % 7) * DAY_MS);
  const first = new Date(monday.getTime() - (WEEKS - 1) * 7 * DAY_MS);
  const cols = Array.from({ length: WEEKS }, (_, w) =>
    Array.from({ length: 7 }, (_, r) => new Date(first.getTime() + (w * 7 + r) * DAY_MS)));

  const describe = (key: string) => {
    const d = byDate.get(key);
    if (!d) return "No training";
    return Object.entries(d.kinds).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${data.labels[k] ?? k} ${n}`).join(" · ");
  };
  const level = (key: string) => Math.min(4, Object.keys(byDate.get(key)?.kinds ?? {}).length);
  const hovered = hover ? `${fmt(parse(hover))}: ${describe(hover)}` : null;
  const last28 = data.days.filter((d) => parse(d.date).getTime() > today.getTime() - 28 * DAY_MS).length;

  return (
    <div className="activity">
      <div className="cal" role="img" aria-label={`Study calendar: ${data.days.length} study days in the last ${WEEKS} weeks`}>
        <div className="cal-days" aria-hidden>{["", "Mon", "", "Wed", "", "Fri", "", ""].map((d, i) => <span key={i}>{d}</span>)}</div>
        <div className="cal-grid">
          {cols.map((col, w) => {
            const label = col[0].getDate() <= 7 || w === 0 ? col[0].toLocaleDateString(undefined, { month: "short" }) : "";
            return (
              <div key={w} className="cal-col">
                <span className="cal-month" aria-hidden>{label}</span>
                {col.map((d) => {
                  const key = iso(d);
                  if (d > today) return <span key={key} className="cal-cell future" />;
                  return (
                    <span key={key} className={`cal-cell lv${level(key)}${key === data.today ? " today" : ""}`}
                      title={`${fmt(d)}: ${describe(key)}`}
                      onMouseEnter={() => setHover(key)} onMouseLeave={() => setHover(null)} />
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
      <div className="cal-foot">
        <span className="small muted cal-tip">{hovered ?? `${last28} study day${last28 === 1 ? "" : "s"} in the last 4 weeks`}</span>
        <span className="cal-legend small muted" aria-hidden>
          Less <span className="cal-cell lv1" /><span className="cal-cell lv2" /><span className="cal-cell lv3" /><span className="cal-cell lv4" /> More
        </span>
      </div>
      <p className="small muted cal-note">Shade: how many kinds of training that day.{" "}
        <button className="link small" onClick={() => setTable(!table)}>{table ? "Hide the list" : "Show as a list"}</button></p>
      {table && (
        <div className="rc-table">
          <table className="table compact">
            <thead><tr><th>Day</th><th>Training</th></tr></thead>
            <tbody>
              {[...data.days].reverse().map((d) => (
                <tr key={d.date}><td className="date">{fmt(parse(d.date))}</td><td>{describe(d.date)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
