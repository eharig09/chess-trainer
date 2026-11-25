// Lesson editor: the plan's lesson sections, each with my notes, coaching questions, and positions or a mini-game.
// Saves automatically.
import { Chess } from "chess.js";
import { useCallback, useEffect, useRef, useState } from "react";
import { PieceBoard } from "../../components/PieceBoard";
import { go, teachApi, type Lesson, type LessonItem, type PositionItem, type Section, type TeachOverview } from "./teachApi";
import { PageLoading } from "../../components/Loading";

type SaveState = "saved" | "saving" | "dirty" | "error";

export function LessonEditor({ id }: { id: number }) {
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [ov, setOv] = useState<TeachOverview | null>(null);
  const [save, setSave] = useState<SaveState>("saved");
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const latest = useRef<Lesson | null>(null);

  useEffect(() => {
    teachApi.lesson(id).then(setLesson).catch(() => setError("Lesson not found."));
    teachApi.overview().then(setOv).catch(() => {});
  }, [id]);

  const flush = useCallback(async () => {
    if (!latest.current) return;
    setSave("saving");
    try { await teachApi.save(latest.current); setSave("saved"); } catch { setSave("error"); }
  }, []);
  useEffect(() => () => { if (timer.current) { window.clearTimeout(timer.current); flush(); } }, [flush]);

  const update = (fn: (l: Lesson) => Lesson) => {
    setLesson((cur) => {
      if (!cur) return cur;
      const next = fn(cur);
      latest.current = next;
      return next;
    });
    setSave("dirty");
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { timer.current = null; flush(); }, 700);
  };
  const updSection = (i: number, fn: (s: Section) => Section) =>
    update((l) => ({ ...l, sections: l.sections.map((s, j) => (j === i ? fn(s) : s)) }));

  if (error) return <section className="page"><p className="callout">{error}</p><a href="#/teach" className="back">← Teaching</a></section>;
  if (!lesson || !ov) return <PageLoading label="Loading the lesson…" />;

  const minutes = lesson.sections.reduce((a, s) => a + (s.minutes || 0), 0);
  const nItems = lesson.sections.reduce((a, s) => a + s.items.length, 0);

  return (
    <section className="page wide teach">
      <header className="page-head compact">
        <div style={{ flex: 1, minWidth: 0 }}>
          <a href="#/teach" className="back">← Teaching</a>
          <input className="title-input" value={lesson.title} aria-label="Lesson title" maxLength={200}
            onChange={(e) => update((l) => ({ ...l, title: e.target.value }))} />
          <div className="row wrap lesson-meta">
            <label className="field inline"><span>Concept</span>
              <select value={lesson.concept ?? ""} onChange={(e) => update((l) => ({ ...l, concept: e.target.value || null }))}>
                <option value="">(none)</option>
                {Object.entries(ov.concepts).map(([k, v]) => <option key={k} value={k}>{v.title}</option>)}
              </select>
            </label>
            <input className="line-input audience" value={lesson.audience} maxLength={500}
              placeholder="Who is it for? e.g. 9-year-old, knows how the pieces move"
              onChange={(e) => update((l) => ({ ...l, audience: e.target.value }))} />
            <span className="small muted">{ov.formats[lesson.format]?.title} · {minutes} min · {nItems} position{nItems === 1 ? "" : "s"}</span>
          </div>
        </div>
        <div className="row" style={{ alignItems: "center" }}>
          <span className={`small save-state ${save}`}>
            {save === "saved" ? "✓ Saved" : save === "saving" ? "Saving…" : save === "dirty" ? "Editing…" : "Couldn't save"}
          </span>
          <button className="primary" disabled={!nItems} onClick={async () => { if (timer.current) { window.clearTimeout(timer.current); timer.current = null; await flush(); } go.present(lesson.id); }}>
            Teach this lesson ▶
          </button>
        </div>
      </header>

      {ov.concepts[lesson.concept ?? ""] && <p className="hint small">Idea: {ov.concepts[lesson.concept!].idea}</p>}

      <ol className="sections">
        {lesson.sections.map((s, i) => (
          <SectionCard key={i} index={i} s={s} ov={ov} concept={lesson.concept} onChange={(fn) => updSection(i, fn)} />
        ))}
      </ol>

      {lesson.log && lesson.log.length > 0 && (
        <div className="card">
          <h2>Taught</h2>
          <ul className="plain">
            {lesson.log.filter((x) => x.kind === "practiced").map((x, i) => (
              <li key={i}>{x.ts.slice(0, 10)}{x.detail.student ? ` with ${x.detail.student}` : ""}
                {x.detail.success ? ` · went well: ${x.detail.success}` : ""}{x.detail.takeaway ? ` · takeaway: ${x.detail.takeaway}` : ""}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function SectionCard({ index, s, ov, concept, onChange }: {
  index: number; s: Section; ov: TeachOverview; concept: string | null; onChange: (fn: (s: Section) => Section) => void;
}) {
  const [picking, setPicking] = useState(false);
  const [custom, setCustom] = useState("");
  const move = (i: number, d: number) => onChange((x) => {
    const items = [...x.items];
    const j = i + d;
    if (j < 0 || j >= items.length) return x;
    [items[i], items[j]] = [items[j], items[i]];
    return { ...x, items };
  });
  const toggleQ = (q: string) => onChange((x) => ({ ...x, questions: x.questions.includes(q) ? x.questions.filter((y) => y !== q) : [...x.questions, q] }));

  return (
    <li className="card section-card">
      <div className="section-head">
        <span className="section-no">{index + 1}</span>
        <div>
          <h2>{s.title}</h2>
          <span className="small muted">{s.purpose}</span>
        </div>
        <label className="minutes" title="Minutes for this part">
          <input type="number" min={0} max={60} value={s.minutes}
            onChange={(e) => onChange((x) => ({ ...x, minutes: Math.max(0, Math.min(60, +e.target.value || 0)) }))} /> min
        </label>
      </div>

      <textarea className="lesson-input" rows={2} value={s.notes} placeholder="What you'll say or show in this part"
        onChange={(e) => onChange((x) => ({ ...x, notes: e.target.value }))} />

      <div className="q-row">
        <span className="small muted">Questions to ask:</span>
        {[...ov.questions, ...s.questions.filter((q) => !ov.questions.includes(q))].map((q) => (
          <button key={q} className="chip q-chip" aria-pressed={s.questions.includes(q)} onClick={() => toggleQ(q)}>{q}</button>
        ))}
        <form className="q-add" onSubmit={(e) => { e.preventDefault(); if (custom.trim()) { toggleQ(custom.trim()); setCustom(""); } }}>
          <input className="line-input" value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="Your own question" maxLength={200} />
        </form>
      </div>

      {s.items.length > 0 && (
        <div className="items">
          {s.items.map((it, i) => (
            <ItemCard key={i} id={`${index}-${i}`} it={it} ov={ov}
              onChange={(patch) => onChange((x) => ({ ...x, items: x.items.map((y, j) => (j === i ? { ...y, ...patch } as LessonItem : y)) }))}
              onUp={i > 0 ? () => move(i, -1) : undefined} onDown={i < s.items.length - 1 ? () => move(i, 1) : undefined}
              onRemove={() => onChange((x) => ({ ...x, items: x.items.filter((_, j) => j !== i) }))} />
          ))}
        </div>
      )}

      {picking ? (
        <Picker ov={ov} concept={concept} onClose={() => setPicking(false)}
          onAdd={(it) => onChange((x) => ({ ...x, items: [...x.items, it] }))} />
      ) : (
        <button className="add-btn" onClick={() => setPicking(true)}>+ Add a position or mini-game</button>
      )}
    </li>
  );
}

function ItemCard({ id, it, ov, onChange, onUp, onDown, onRemove }: {
  id: string; it: LessonItem; ov: TeachOverview; onChange: (p: Partial<PositionItem>) => void;
  onUp?: () => void; onDown?: () => void; onRemove: () => void;
}) {
  const tools = (
    <div className="item-tools">
      <button className="ghost" disabled={!onUp} onClick={onUp} title="Move up" aria-label="Move up">↑</button>
      <button className="ghost" disabled={!onDown} onClick={onDown} title="Move down" aria-label="Move down">↓</button>
      <button className="ghost" onClick={onRemove} title="Remove" aria-label="Remove">✕</button>
    </div>
  );
  if (it.type === "minigame") {
    const g = ov.minigames[it.game];
    return (
      <div className="item minigame-item">
        <div className="mg-icon" aria-hidden>♟</div>
        <div className="item-body">
          <strong>Mini-game: {g?.title ?? it.game}</strong>
          <span className="small muted">{g?.text}</span>
          <a className="small" href={`#/teach/game/${it.game}`} target="_blank" rel="noreferrer">Try it ↗</a>
        </div>
        {tools}
      </div>
    );
  }
  return (
    <div className="item">
      <div className="thumb"><PieceBoard id={`thumb-${id}`} fen={it.fen} orientation={it.orientation} showNotation={false} /></div>
      <div className="item-body">
        <label className="field-block"><span>Ask</span>
          <input className="line-input" value={it.prompt} onChange={(e) => onChange({ prompt: e.target.value })} maxLength={400} />
        </label>
        <label className="field-block"><span>Answer (hidden until you reveal it)</span>
          <textarea className="lesson-input" rows={2} value={it.answer} onChange={(e) => onChange({ answer: e.target.value })} />
        </label>
        {it.source && <span className="small muted">{it.source}</span>}
      </div>
      {tools}
    </div>
  );
}

type Tab = "puzzle" | "journal" | "endgame" | "minigame" | "fen";

function Picker({ ov, concept, onAdd, onClose }: {
  ov: TeachOverview; concept: string | null; onAdd: (it: LessonItem) => void; onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("puzzle");
  const [filter, setFilter] = useState<string>(concept ?? "");
  const [list, setList] = useState<PositionItem[] | null>(null);
  const [added, setAdded] = useState<Set<number>>(new Set());
  const [fen, setFen] = useState("");
  const [round, setRound] = useState(0);

  useEffect(() => {
    if (tab === "minigame" || tab === "fen") return;
    setList(null);
    setAdded(new Set());
    teachApi.library(tab, tab === "journal" ? null : filter || null).then(setList).catch(() => setList([]));
  }, [tab, filter, round]);

  let fenOk: Chess | null = null;
  try { fenOk = fen.trim() ? new Chess(fen.trim()) : null; } catch { fenOk = null; }

  return (
    <div className="picker">
      <div className="row spread">
        <div className="tabs" role="tablist">
          {([["puzzle", "My puzzles"], ["journal", "Error journal"], ["endgame", "Endgame studies"], ["minigame", "Mini-game"], ["fen", "Paste a FEN"]] as [Tab, string][]).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
        <button className="ghost" onClick={onClose}>Done</button>
      </div>

      {(tab === "puzzle" || tab === "endgame") && (
        <div className="row" style={{ margin: "0.6rem 0" }}>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Concept">
            <option value="">{tab === "puzzle" ? "Any tactic" : "All studies"}</option>
            {Object.entries(ov.concepts).map(([k, v]) => <option key={k} value={k}>{v.title}</option>)}
          </select>
          {tab === "puzzle" && <button className="small-btn" onClick={() => setRound(round + 1)}>Show others</button>}
        </div>
      )}

      {(tab === "puzzle" || tab === "journal" || tab === "endgame") && (
        list === null ? <p className="muted small">Loading…</p> : list.length === 0 ? (
          <p className="muted small">{tab === "journal" ? "Your error journal is empty: positions you add from game reviews appear here." : "Nothing found for this concept."}</p>
        ) : (
          <div className="pick-grid">
            {list.map((it, i) => (
              <div key={i} className="pick">
                <PieceBoard id={`pick-${tab}-${i}`} fen={it.fen} orientation={it.orientation} showNotation={false} />
                <span className="small">{it.source}</span>
                {it.motifs && it.motifs.length > 0 && <span className="small muted">{it.motifs.slice(0, 3).join(", ")}</span>}
                <button className={added.has(i) ? "small-btn" : "small-btn primary"} disabled={added.has(i)}
                  onClick={() => { onAdd(it); setAdded(new Set([...added, i])); }}>{added.has(i) ? "✓ Added" : "Add"}</button>
              </div>
            ))}
          </div>
        )
      )}

      {tab === "minigame" && (
        <div className="mode-grid" style={{ marginTop: "0.6rem" }}>
          {Object.entries(ov.minigames).map(([k, g]) => (
            <div key={k} className="card mode">
              <h3>{g.title}</h3>
              <p className="small">{g.text}</p>
              <button className="small-btn primary" onClick={() => { onAdd({ type: "minigame", game: k, prompt: g.text, source: "Mini-game" }); onClose(); }}>Add</button>
            </div>
          ))}
        </div>
      )}

      {tab === "fen" && (
        <div className="fen-pick">
          <input className="line-input" value={fen} onChange={(e) => setFen(e.target.value)}
            placeholder="Paste a FEN, e.g. from Lichess (Share & export → FEN)" />
          {fen.trim() && !fenOk && <span className="small bad-ink">That isn't a valid position.</span>}
          {fenOk && (
            <div className="row" style={{ alignItems: "flex-start" }}>
              <div className="thumb"><PieceBoard id="pick-fen" fen={fenOk.fen()} orientation={fenOk.turn() === "w" ? "white" : "black"} showNotation={false} /></div>
              <button className="primary" onClick={() => {
                const side = fenOk!.turn() === "w" ? "white" : "black";
                onAdd({ type: "position", fen: fenOk!.fen(), orientation: side, prompt: `${side === "white" ? "White" : "Black"} to move. What would you play?`, answer: "", source: "Set up by hand" });
                setFen("");
              }}>Add this position</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
