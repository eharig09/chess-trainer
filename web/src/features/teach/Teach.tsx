// Teaching toolkit (section 6 of my plan).
// URL: #/teach | #/teach/lesson/<id> | #/teach/lesson/<id>/present | #/teach/game/<key>
import { useCallback, useEffect, useState } from "react";
import { shortDate } from "../../lib/format";
import { LessonEditor } from "./LessonEditor";
import { MiniGame } from "./MiniGames";
import { Present } from "./Present";
import { go, teachApi, type TeachOverview } from "./teachApi";
import { PageLoading } from "../../components/Loading";

type View = { kind: "home" } | { kind: "edit"; id: number } | { kind: "present"; id: number } | { kind: "game"; key: string };

function parse(): View {
  const parts = window.location.hash.replace(/^#\/teach\/?/, "").split("?")[0].split("/").filter(Boolean);
  if (parts[0] === "lesson" && parts[1]) return parts[2] === "present" ? { kind: "present", id: +parts[1] } : { kind: "edit", id: +parts[1] };
  if (parts[0] === "game" && parts[1]) return { kind: "game", key: parts[1] };
  return { kind: "home" };
}

export function Teach() {
  const [view, setView] = useState<View>(parse);
  useEffect(() => {
    const on = () => { setView(parse()); window.scrollTo({ top: 0 }); };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  if (view.kind === "edit") return <LessonEditor key={view.id} id={view.id} />;
  if (view.kind === "present") return <Present key={view.id} id={view.id} />;
  if (view.kind === "game") return <MiniGame key={view.key} game={view.key} />;
  return <Home />;
}

function Home() {
  const [ov, setOv] = useState<TeachOverview | null>(null);
  const [concept, setConcept] = useState("undefended");
  const [format, setFormat] = useState<"ten" | "full">("ten");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => { teachApi.overview().then(setOv).catch(() => setError("Couldn't load the teaching toolkit.")); }, []);
  useEffect(load, [load]);

  if (error) return <section className="page"><p className="callout">{error}</p></section>;
  if (!ov) return <PageLoading label="Loading…" />;

  const build = async (withConcept: boolean) => {
    setBusy(true);
    try {
      const r = await teachApi.create(format, withConcept ? concept : null);
      go.edit(r.id);
    } catch (e) {
      setError(String(e));
      setBusy(false);
    }
  };
  const c = ov.concepts[concept];

  return (
    <section className="page wide teach">
      <header className="page-head">
        <div>
          <h1>Teaching</h1>
          <p className="muted">Section 6 of your plan: prepare a ten-minute lesson each week, teach through questions, and
            let students practise with mini-games. Lessons you build or teach count toward the plan.</p>
        </div>
      </header>

      <div className="teach-grid">
        <div className="card feature">
          <h2>Build a lesson</h2>
          <p className="small muted">Pick a concept: a draft is filled with positions from your own games and studies,
            following the plan's lesson structure. Then edit anything.</p>
          <div className="chips concept-chips" role="group" aria-label="Concept">
            {Object.entries(ov.concepts).map(([k, v]) => (
              <button key={k} className="chip" aria-pressed={concept === k} onClick={() => setConcept(k)}>{v.title}</button>
            ))}
          </div>
          <p className="hint small">{c.idea}</p>
          <div className="row spread">
            <div className="seg" role="group" aria-label="Length">
              <button aria-pressed={format === "ten"} onClick={() => setFormat("ten")}>10 minutes</button>
              <button aria-pressed={format === "full"} onClick={() => setFormat("full")}>45 minutes</button>
            </div>
            <div className="row">
              <button onClick={() => build(false)} disabled={busy}>Blank lesson</button>
              <button className="primary" onClick={() => build(true)} disabled={busy}>{busy ? "Building…" : "Build a draft"}</button>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: "0.6rem" }}>
            {format === "ten"
              ? "Ten minutes: example · guided question · student explanation · short exercise · playful application · recap."
              : "45 minutes: warm-up puzzle 5 · one concept 10 · guided exercises 10 · game or simplified position 15 · recap 5."}
          </p>
        </div>

        <div className="card">
          <h2>Coaching questions</h2>
          <p className="small muted">From your plan: make the student explain what they see.</p>
          <ul className="plain">{ov.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </div>
      </div>

      <h2>My lessons</h2>
      {ov.lessons.length === 0 ? (
        <p className="muted">No lessons yet. Start with a ten-minute lesson on undefended pieces: it's the one your plan asks for in the first week.</p>
      ) : (
        <div className="lesson-list">
          {ov.lessons.map((l) => (
            <article key={l.id} className="lesson-row">
              <div className="lesson-main">
                <a href={`#/teach/lesson/${l.id}`} className="lesson-title">{l.title}</a>
                <span className="small muted">
                  {ov.formats[l.format]?.title} · {l.n_items} position{l.n_items === 1 ? "" : "s"}
                  {l.concept && ov.concepts[l.concept] ? ` · ${ov.concepts[l.concept].title}` : ""}
                  {" · "}{l.times ? `taught ${l.times}× (last ${shortDate(l.last_practiced)})` : `not taught yet · made ${shortDate(l.created_at)}`}
                </span>
              </div>
              <div className="row">
                <button onClick={() => go.edit(l.id)}>Edit</button>
                <button className="primary" onClick={() => go.present(l.id)} disabled={!l.n_items}>Teach ▶</button>
                <button className="ghost" title="Make a copy to adapt" onClick={async () => { const r = await teachApi.copy(l.id); go.edit(r.id); }}>Copy</button>
                <button className="ghost" title="Delete this lesson"
                  onClick={async () => { if (window.confirm(`Delete "${l.title}"?`)) { await teachApi.remove(l.id); load(); } }}>Delete</button>
              </div>
            </article>
          ))}
        </div>
      )}

      <h2 style={{ marginTop: "1.6rem" }}>Mini-games</h2>
      <p className="small muted">The plan's mini-games for children and teens. Play them yourself to prepare, or with a student on this screen.</p>
      <div className="mode-grid">
        {Object.entries(ov.minigames).map(([k, g]) => (
          <article key={k} className="card mode">
            <h3>{g.title}{g.plays > 0 && <span className="badge">{g.plays}×</span>}</h3>
            <p className="small">{g.text}</p>
            <button onClick={() => go.game(k)}>Play</button>
          </article>
        ))}
      </div>
    </section>
  );
}
