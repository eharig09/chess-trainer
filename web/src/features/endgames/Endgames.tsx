import { useEffect, useState } from "react";
import { api, type DrillTopic, type EndgameBook, type LibSet, type StudySummary } from "../../api";
import { Drill } from "./Drill";
import { Tutorial } from "./Tutorial";
import { MasteryBar } from "../../components/Mastery";
import { LibrarySession } from "../practice/LibrarySession";
import { LibrarySets, SetCard } from "../practice/SetCards";
import { Quiz } from "./Quiz";
import { StudyPlayer } from "./StudyPlayer";

// URL: #/endgames | #/endgames/book/<id> | #/endgames/study/<id>?mode=train|test
type View = { kind: "shelf" } | { kind: "book"; id: string } | { kind: "study"; id: string; mode: "train" | "test" }
  | { kind: "quiz"; id: string } | { kind: "drill"; id: string; mode: "train" | "test" } | { kind: "puzzles"; id: string }
  | { kind: "learn"; id: string };

function parseHash(): View {
  const [path, query = ""] = window.location.hash.replace(/^#\/endgames\/?/, "").split("?");
  const [kind, id] = path.split("/");
  if (kind === "book" && id) return { kind: "book", id: decodeURIComponent(id) };
  if (kind === "quiz") return { kind: "quiz", id: id || "any" };
  if (kind === "drill" && id) return { kind: "drill", id, mode: new URLSearchParams(query).get("mode") === "train" ? "train" : "test" };
  if (kind === "learn" && id) return { kind: "learn", id };
  if (kind === "puzzles" && id) return { kind: "puzzles", id };
  if (kind === "study" && id)
    return { kind: "study", id: decodeURIComponent(id), mode: new URLSearchParams(query).get("mode") === "test" ? "test" : "train" };
  return { kind: "shelf" };
}

export const goTo = {
  shelf: () => (window.location.hash = "#/endgames"),
  book: (id: string) => (window.location.hash = `#/endgames/book/${encodeURIComponent(id)}`),
  quiz: (family: string) => (window.location.hash = `#/endgames/quiz/${family}`),
  drill: (topic: string) => (window.location.hash = `#/endgames/drill/${topic}`),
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
  const [practice, setPractice] = useState<{ topics: DrillTopic[]; puzzles: LibSet[] } | null>(null);

  useEffect(() => {
    const on = () => setView(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => {
    if (view.kind === "shelf" || view.kind === "book") {
      api.endgameBooks().then(setBooks).catch(() => setError(true));
      api.practiceEndgames().then(setPractice).catch(() => setPractice(null));
    }
  }, [view]);

  if (view.kind === "study") return <StudyPlayer key={`${view.id}-${view.mode}`} studyId={view.id} mode={view.mode} />;
  if (view.kind === "quiz") return <Quiz key={view.id} family={view.id} />;
  if (view.kind === "drill") return <Drill key={`${view.id}-${view.mode}`} topic={view.id} mode={view.mode} />;
  if (view.kind === "learn") return <Tutorial key={view.id} topic={view.id} />;
  if (view.kind === "puzzles") return <LibrarySession key={view.id} theme={view.id} back="#/endgames" backLabel="Endgames" />;

  const all = (books ?? []).flatMap((b) => b.studies);
  const due = all.filter((s) => s.due);
  const dueTopics = practice?.topics.filter((t) => t.status.review_due) ?? [];
  const duePuzzles = practice?.puzzles.filter((x) => x.status.review_due) ?? [];
  const nDue = due.length + dueTopics.length + duePuzzles.length;

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Endgames</h1>
          <p className="muted">
            Work down <strong>the endgame path</strong>: judge each position, then play it out against perfect defence,
            until each topic is mastered. Then sharpen it with <strong>endgame puzzles</strong>, and use the{" "}
            <strong>study books</strong> for the classic positions.
          </p>
        </div>
        {view.kind === "book" && <button className="back-btn" onClick={goTo.shelf}>← All books</button>}
      </header>
      {error && <p className="callout">Couldn't load the books. Is the API server running?</p>}

      {view.kind === "shelf" && books && (
        <>
          {nDue > 0 && (
            <section className="due-box">
              <h2>Due for review ({nDue})</h2>
              {(dueTopics.length > 0 || duePuzzles.length > 0) && (
                <div className="set-grid due-sets">
                  {dueTopics.map((t) => <SetCard key={t.id} title={t.title} about="Endgame path: 3 test positions keep it mastered" s={t.status} href={`#/endgames/drill/${t.id}`} />)}
                  {duePuzzles.map((x) => <SetCard key={x.id} title={x.title} about="Endgame puzzles: 3 puzzles keep it mastered" s={x.status} href={`#/endgames/puzzles/${x.id}`} />)}
                </div>
              )}
              {due.length > 0 && <div className="study-list">{due.map((s) => <StudyRow key={s.id} s={s} />)}</div>}
            </section>
          )}
          {practice && (
            <section className="quiz-box">
              <div className="section-head-row">
                <h2>The endgame path</h2>
                <span className="small muted">Judge each position, then play it out against perfect defence. A topic is mastered
                  at 8 clean out of the last 10.</span>
              </div>
              <div className="set-grid">
                {practice.topics.map((t, i) => <TopicCard key={t.id} t={t} n={i + 1} />)}
              </div>
            </section>
          )}
          {practice && practice.puzzles.some((x) => x.count > 0) && (
            <section className="quiz-box">
              <div className="section-head-row">
                <h2>Endgame puzzles</h2>
                <span className="small muted">From the Lichess puzzle database: find the winning (or saving) line.</span>
              </div>
              <LibrarySets sets={practice.puzzles} hrefFor={(id) => `#/endgames/puzzles/${id}`} />
            </section>
          )}
          <div className="section-head-row"><h2>Study books</h2><span className="small muted">Classic positions with a coach: train, then test.</span></div>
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

/** A topic on the endgame path: what it is, the mastery bar, and Learn / Train / Test. */
function TopicCard({ t, n }: { t: DrillTopic; n: number }) {
  return (
    <div className={`set-card topic-card state-${t.status.state}`}>
      <span className="set-title"><span className="set-no">{n}</span>{t.title}</span>
      <span className="small muted set-about">{t.about}</span>
      <MasteryBar s={t.status} compact />
      <div className="topic-actions">
        <a className={`button small-btn${t.tutorial_done ? "" : " primary"}`} href={`#/endgames/learn/${t.id}`}
          title={`${t.tutorial_steps} short steps`}>{t.tutorial_done ? "✓ Learn" : "Learn"}</a>
        <a className="button small-btn" href={`#/endgames/drill/${t.id}?mode=train`} title="Hints and take-backs; not counted">Train</a>
        <a className={`button small-btn${t.tutorial_done ? " primary" : ""}`} href={`#/endgames/drill/${t.id}`} title="Counts toward mastery">
          {t.status.review_due ? "Review" : "Test"}</a>
      </div>
    </div>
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
