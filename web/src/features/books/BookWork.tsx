// Book work: study away from the app, logged by hand so it counts for the day and the week (analysis/books.py says what
// each kind counts for). On Today it's a step with the form behind a button and today's entries; on the Plan page (`full`) it
// also lists the last two weeks and my books.
import { useCallback, useEffect, useState } from "react";
import { api, type BookEntry, type BookEntryIn, type BookLog } from "../../api";

const QUICK = [15, 30, 45, 60];
const time = (m: number) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`);
const dayLabel = (iso: string, today: string) =>
  iso === today ? "Today" : new Date(iso + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });

export function BookWork({ onChanged, full = false, openSignal = 0 }: { onChanged: () => void; full?: boolean; openSignal?: number }) {
  const [log, setLog] = useState<BookLog | null>(null);
  const [editing, setEditing] = useState<BookEntry | "new" | null>(null);
  const [removed, setRemoved] = useState<BookEntry | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api.books().then(setLog).catch(() => setError("Couldn't load your book work.")), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (openSignal) setEditing("new"); }, [openSignal]);

  const changed = async () => { await load(); onChanged(); };
  const remove = async (e: BookEntry) => {
    try {
      await api.removeBookEntry(e.id);
      setRemoved(e); setError(null);
      await changed();
    } catch { setError("Couldn't remove it."); }
  };
  const undo = async () => {
    if (!removed) return;
    const { id: _id, ...e } = removed;
    try {
      await api.saveBookEntry(e);
      setRemoved(null);
      await changed();
    } catch (x) { setError((x as Error).message); }
  };

  if (!log) return error ? <p className="small bad-ink">{error}</p> : null;
  const shown = full ? log.entries : log.entries.filter((e) => e.day === log.today);
  const label = (k: string) => log.kinds.find((x) => x.key === k);
  return (
    <div className="book-work">
      {full && (
        <p className="small muted">
          {log.minutes_week ? `${time(log.minutes_week)} this week.` : "Nothing logged this week yet."} Work from a chess book
          counts for your streak and for the target it belongs to, so don't press “+ Log” for it as well.
        </p>
      )}
      {shown.length > 0 && (
        <ul className="book-entries">
          {shown.map((e) => (
            <li key={e.id}>
              {full && <span className="small muted book-day">{dayLabel(e.day, log.today)}</span>}
              <span className="book-what">
                <strong>{e.book}</strong> <span className="small muted">
                  {label(e.kind)?.label ?? e.kind} · {time(e.minutes)}
                  {e.amount ? ` · ${e.amount} ${e.amount === 1 ? label(e.kind)?.unit?.replace(/s$/, "") : label(e.kind)?.unit}` : ""}
                  {e.note ? ` · ${e.note}` : ""}</span>
              </span>
              <span className="book-acts">
                <button className="link small" onClick={() => { setRemoved(null); setEditing(e); }} aria-label={`Edit ${e.book}`}>Edit</button>
                <button className="link small" onClick={() => remove(e)} aria-label={`Remove ${e.book}`}>Remove</button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {removed && <p className="small">Removed {removed.book}. <button className="link small" onClick={undo}>Undo</button></p>}
      {error && <p className="small bad-ink">{error}</p>}
      {editing ? (
        <BookForm key={editing === "new" ? "new" : editing.id} log={log} entry={editing === "new" ? null : editing}
          onCancel={() => setEditing(null)}
          onSaved={async () => { setEditing(null); setRemoved(null); setError(null); await changed(); }} />
      ) : (
        <div><button className={full ? "primary" : "small-btn"} onClick={() => setEditing("new")}>+ Log book work</button></div>
      )}
      {full && log.books.length > 0 && (
        <details className="book-list">
          <summary>My books</summary>
          <table className="table compact">
            <thead><tr><th>Book</th><th>Where you got to</th><th>Last</th><th className="num">Days</th><th className="num">Time</th></tr></thead>
            <tbody>
              {log.books.map((b) => (
                <tr key={b.title}>
                  <td>{b.title}</td><td className="small">{b.last_note ?? "–"}</td><td className="small">{dayLabel(b.last_day, log.today)}</td>
                  <td className="num">{b.days}</td><td className="num">{time(b.minutes)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  );
}

function BookForm({ log, entry, onSaved, onCancel }: {
  log: BookLog; entry: BookEntry | null; onSaved: () => void; onCancel: () => void;
}) {
  const last = log.books[0];                         // a new entry starts from the book I used last
  const [book, setBook] = useState(entry?.book ?? last?.title ?? "");
  const [kind, setKind] = useState(entry?.kind ?? last?.kind ?? "tactics");
  const [minutes, setMinutes] = useState(String(entry?.minutes ?? 30));
  const [amount, setAmount] = useState(entry?.amount ? String(entry.amount) : "");
  const [note, setNote] = useState(entry?.note ?? "");
  const [day, setDay] = useState(entry?.day ?? log.today);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const known = (t: string) => log.books.find((b) => b.title.toLowerCase() === t.trim().toLowerCase());
  const pickBook = (t: string) => {
    setBook(t);
    const b = known(t);
    if (b) setKind(b.kind);                          // a book usually means the same kind of work
  };
  const k = log.kinds.find((x) => x.key === kind);
  const at = known(book);
  const save = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setBusy(true); setError(null);
    const e: BookEntryIn = { book, kind, minutes: Number(minutes), amount: k?.unit && amount ? Number(amount) : null, note: note || null, day };
    try {
      await api.saveBookEntry(e, entry?.id);
      onSaved();
    } catch (x) {
      setError((x as Error).message);
      setBusy(false);
    }
  };
  return (
    <form className="book-form" onSubmit={save}>
      <div className="form-grid">
        <label className="field">
          <span>Book</span>
          <input list="book-titles" value={book} onChange={(e) => pickBook(e.target.value)} placeholder="Title" required maxLength={120}
            autoFocus={!book} onFocus={(e) => e.target.select()} />
        </label>
        <datalist id="book-titles">{log.books.map((b) => <option key={b.title} value={b.title} />)}</datalist>
        <label className="field">
          <span>What you worked on</span>
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {log.kinds.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Day</span>
          <input type="date" value={day} min={entry && entry.day < log.earliest ? entry.day : log.earliest} max={log.today} required
            onChange={(e) => setDay(e.target.value)} />
        </label>
        <label className="field">
          <span>Minutes</span>
          <input type="number" inputMode="numeric" min={1} max={600} value={minutes} required onChange={(e) => setMinutes(e.target.value)} />
        </label>
        {k?.unit && (
          <label className="field">
            <span>{k.unit} done (optional)</span>
            <input type="number" inputMode="numeric" min={0} max={500} value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span>Where you got to (optional)</span>
          <input type="text" value={note} maxLength={300} onChange={(e) => setNote(e.target.value)}
            placeholder={at?.last_note ? `last time: ${at.last_note}` : "chapter, page or exercise"} />
        </label>
      </div>
      <div className="chips-row" role="group" aria-label="Minutes">
        {QUICK.map((m) => (
          <button key={m} type="button" className="chip" aria-pressed={minutes === String(m)} onClick={() => setMinutes(String(m))}>{m} min</button>
        ))}
      </div>
      {k && <p className="small muted">{k.counts}</p>}
      {error && <p className="small bad-ink">{error}</p>}
      <div className="row">
        <button type="submit" className="primary" disabled={busy}>{entry ? "Save" : "Log it"}</button>
        <button type="button" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  );
}
