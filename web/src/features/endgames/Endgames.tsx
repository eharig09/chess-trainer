import { useEffect, useState } from "react";
import { api, type EndgameBook, type QuizFamily, type StudySummary } from "../../api";
import { Quiz } from "./Quiz";
import { StudyPlayer } from "./StudyPlayer";

// URL: #/endgames | #/endgames/book/<id> | #/endgames/study/<id>?mode=train|test
type View = { kind: "shelf" } | { kind: "book"; id: string } | { kind: "study"; id: string; mode: "train" | "test" }
  | { kind: "quiz"; id: string };

function parseHash(): View {
  const [path, query = ""] = window.location.hash.replace(/^#\/endgames\/?/, "").split("?");
  const [kind, id] = path.split("/");
  if (kind === "book" && id) return { kind: "book", id: decodeURIComponent(id) };
  if (kind === "quiz") return { kind: "quiz", id: id || "any" };
  if (kind === "study" && id)
    return { kind: "study", id: decodeURIComponent(id), mode: new URLSearchParams(query).get("mode") === "test" ? "test" : "train" };
  return { kind: "shelf" };
}

export const goTo = {
  shelf: () => (window.location.hash = "#/endgames"),
  book: (id: string) => (window.location.hash = `#/endgames/book/${encodeURIComponent(id)}`),
  quiz: (family: string) => (window.location.hash = `#/endgames/quiz/${family}`),
  study: (id: string, mode: "train" | "test") =>
    (window.location.hash = `#/endgames/study/${encodeURIComponent(id)}?mode=${mode}`),
};

export function goalText(s: { goal: string; color: string }, maxMoves?: number) {
  const side = s.color === "white" ? "White" : "Black";
  if (s.goal === "mate") return `${side} to play and mate${maxMoves ? ` within ${maxMoves} moves` : ""}`;
  if (s.goal === "convert") return `${side} to play and convert the advantage`;
  return `${side} to play and ${s.goal}`;
}

function statusOf(s: StudySummary): { label: string; cls: string } {
  if (s.mastered) return { label: "✓ Mastered", cls: "good" };
  if (s.due) return { label: "Due for a test", cls: "due" };
  if ((s.progress.test_passes ?? 0) > 0) return { label: `Passed · next test ${s.progress.due}`, cls: "" };
  if ((s.progress.train_wins ?? 0) > 0) return { label: `Trained · test ${s.progress.due ?? "soon"}`, cls: "" };
  if ((s.progress.train_attempts ?? 0) + (s.progress.test_attempts ?? 0) > 0) return { label: "Started", cls: "" };
  return { label: "New", cls: "muted" };
}

export function Endgames() {
  const [view, setView] = useState<View>(parseHash);
  const [books, setBooks] = useState<EndgameBook[] | null>(null);
  const [error, setError] = useState(false);
  const [families, setFamilies] = useState<QuizFamily[]>([]);

  useEffect(() => {
    const on = () => setView(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => {
    if (view.kind !== "study" && view.kind !== "quiz") {
      api.endgameBooks().then(setBooks).catch(() => setError(true));
      api.quizFamilies().then(setFamilies).catch(() => setFamilies([]));
    }
  }, [view]);

  if (view.kind === "study") return <StudyPlayer key={`${view.id}-${view.mode}`} studyId={view.id} mode={view.mode} />;
  if (view.kind === "quiz") return <Quiz key={view.id} family={view.id} />;

  const all = (books ?? []).flatMap((b) => b.studies);
  const due = all.filter((s) => s.due);

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Endgames</h1>
          <p className="muted">
            Study books with a coach: <strong>Train</strong> with hints and move-by-move feedback, then{" "}
            <strong>Test</strong> yourself without help. Passed tests come back at growing intervals.
          </p>
        </div>
        {view.kind === "book" && <button className="back-btn" onClick={goTo.shelf}>← All books</button>}
      </header>
      {error && <p className="callout">Couldn't load the books. Is the API server running?</p>}

      {view.kind === "shelf" && books && (
        <>
          {due.length > 0 && (
            <section className="due-box">
              <h2>Due for review ({due.length})</h2>
              <div className="study-list">{due.map((s) => <StudyRow key={s.id} s={s} />)}</div>
            </section>
          )}
          <section className="quiz-box">
            <div className="row spread">
              <h2>Can it be done? <span className="muted small">random positions, checked with the tablebase</span></h2>
              <button className="primary" onClick={() => goTo.quiz("any")}>Mixed quiz</button>
            </div>
            <div className="mode-grid">
              {families.map((f) => (
                <button key={f.id} className="card mode quiz-card" onClick={() => goTo.quiz(f.id)}>
                  <strong>{f.title}</strong>
                  <span className="small muted">{f.question}</span>
                  <span className="small">{f.n ? `${f.ok}/${f.n} right` : "Not tried yet"}</span>
                </button>
              ))}
            </div>
          </section>
          <div className="shelf">
            {books.map((b) => {
              const mastered = b.studies.filter((s) => s.mastered).length;
              const started = b.studies.filter((s) => (s.progress.train_attempts ?? 0) + (s.progress.test_attempts ?? 0) > 0).length;
              return (
                <button key={b.id} className="book-card" onClick={() => goTo.book(b.id)}>
                  <span className="book-title">{b.title}</span>
                  <span className="small muted">{b.description}</span>
                  <span className="book-meta">
                    <span>{b.studies.length} studies</span>
                    <span>{mastered} mastered · {started} started</span>
                  </span>
                  <span className="progress" aria-hidden>
                    <span style={{ width: `${b.studies.length ? (100 * mastered) / b.studies.length : 0}%` }} />
                  </span>
                </button>
              );
            })}
          </div>
        </>
      )}

      {view.kind === "book" && books && (() => {
        const b = books.find((x) => x.id === view.id);
        if (!b) return <p className="muted">Book not found.</p>;
        return (
          <section>
            <h2>{b.title}</h2>
            <p className="muted">{b.description}</p>
            {b.studies.length ? (
              <div className="study-list">{b.studies.map((s) => <StudyRow key={s.id} s={s} />)}</div>
            ) : (
              <p className="muted">No studies yet.</p>
            )}
          </section>
        );
      })()}
    </section>
  );
}

function StudyRow({ s }: { s: StudySummary }) {
  const st = statusOf(s);
  return (
    <article className="study-row">
      <div className="study-main">
        <div className="study-title">
          <strong>{s.title}</strong>
          <span className="stars" title={`Difficulty ${s.difficulty} of 3`}>{"★".repeat(s.difficulty)}{"☆".repeat(3 - s.difficulty)}</span>
        </div>
        <span className="small">{goalText(s)}</span>
        <span className="small muted">{s.summary}</span>
      </div>
      <span className={`badge ${st.cls}`}>{st.label}</span>
      <div className="row">
        <button onClick={() => goTo.study(s.id, "train")}>Train</button>
        <button className="primary" onClick={() => goTo.study(s.id, "test")}>Test</button>
      </div>
    </article>
  );
}
