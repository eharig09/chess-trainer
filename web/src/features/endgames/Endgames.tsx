import { useEffect, useState } from "react";
import { api, type DrillTopic, type EndgameBook, type LibSet, type StudySummary } from "../../api";
import { Drill } from "./Drill";
import { Tutorial } from "./Tutorial";
import { MasteryBar } from "../../components/Mastery";
import { LibrarySession } from "../practice/LibrarySession";
import { LibrarySets, SetCard } from "../practice/SetCards";
import { StudyPlayer } from "./StudyPlayer";

// URL: #/endgames | #/endgames/learn/<topic> | #/endgames/drill/<topic>?mode=train | #/endgames/puzzles/<set|mix>
//      | #/endgames/study/<id>?mode=train|test (classic positions and endings from my games)
// Retired: #/endgames/quiz/<family> (now the path's judging step) and #/endgames/book/<id> (one shelf now).
type View = { kind: "shelf" } | { kind: "study"; id: string; mode: "train" | "test" }
  | { kind: "drill"; id: string; mode: "train" | "test" } | { kind: "puzzles"; id: string }
  | { kind: "learn"; id: string };

const PATH_TOPICS = ["square", "kp", "rookpawn", "race", "qp", "mate_kq", "mate_kr", "qpawns", "lucena", "philidor"];

function parseHash(): View {
  const [path, query = ""] = window.location.hash.replace(/^#\/endgames\/?/, "").split("?");
  const [kind, id] = path.split("/");
  if (kind === "quiz") {             // old quiz links: the same question is the first step of the path topic
    const topic = PATH_TOPICS.includes(id) ? id : "square";
    window.history.replaceState(null, "", `#/endgames/drill/${topic}`);
    return { kind: "drill", id: topic, mode: "test" };
  }
  if (kind === "book") { window.history.replaceState(null, "", "#/endgames"); return { kind: "shelf" }; }
  if (kind === "drill" && id) return { kind: "drill", id, mode: new URLSearchParams(query).get("mode") === "train" ? "train" : "test" };
  if (kind === "learn" && id) return { kind: "learn", id };
  if (kind === "puzzles" && id) return { kind: "puzzles", id };
  if (kind === "study" && id)
    return { kind: "study", id: decodeURIComponent(id), mode: new URLSearchParams(query).get("mode") === "test" ? "test" : "train" };
  return { kind: "shelf" };
}

export const goTo = {
  shelf: () => (window.location.hash = "#/endgames"),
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
  const [allMine, setAllMine] = useState(false);
  useEffect(() => {
    if (view.kind === "shelf") {
      api.endgameBooks().then(setBooks).catch(() => setError(true));
      api.practiceEndgames().then(setPractice).catch(() => setPractice(null));
    }
  }, [view]);

  if (view.kind === "study") return <StudyPlayer key={`${view.id}-${view.mode}`} studyId={view.id} mode={view.mode} />;
  if (view.kind === "drill") return <Drill key={`${view.id}-${view.mode}`} topic={view.id} mode={view.mode} />;
  if (view.kind === "learn") return <Tutorial key={view.id} topic={view.id} />;
  if (view.kind === "puzzles") return <LibrarySession key={view.id} theme={view.id} group="endgame" back="#/endgames" backLabel="Endgames" />;

  const classics = (books ?? []).filter((b) => b.id !== "mine");
  const mine = (books ?? []).find((b) => b.id === "mine")?.studies ?? [];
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
            Work down <strong>the endgame path</strong>: learn each topic, then judge positions and play them out against
            perfect defence until it's mastered. Replay <strong>the endings from your own games</strong>, sharpen it all
            with <strong>endgame puzzles</strong>, and try a few <strong>classic positions</strong>.
          </p>
        </div>
      </header>
      {error && <p className="callout">Couldn't load the endgames. Is the API server running?</p>}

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
          {mine.length > 0 && (
            <section className="quiz-box" id="mine">
              <div className="section-head-row">
                <h2>From your games ({mine.length})</h2>
                <span className="small muted">Endings where the result slipped away: play them again with the coach.
                  New ones arrive after each sync. Also: <a href="#/convert">winning positions you didn't convert</a>.</span>
              </div>
              <div className="study-list">{(allMine ? mine : mine.slice(0, 6)).map((s) => <StudyRow key={s.id} s={s} />)}</div>
              {mine.length > 6 && <button className="link small" onClick={() => setAllMine(!allMine)}>
                {allMine ? "Show fewer" : `Show all ${mine.length}`}</button>}
            </section>
          )}
          {practice && practice.puzzles.some((x) => x.count > 0) && (
            <section className="quiz-box">
              <div className="section-head-row">
                <h2>Endgame puzzles</h2>
                <span className="small muted">From the Lichess puzzle database: find the winning (or saving) line.</span>
                <a className="button small-btn" href="#/endgames/puzzles/mix" title="A random puzzle from any endgame set each time">
                  🎲 Random mix</a>
              </div>
              <LibrarySets sets={practice.puzzles} hrefFor={(id) => `#/endgames/puzzles/${id}`} />
            </section>
          )}
          {classics.length > 0 && (
            <section className="quiz-box" id="classics">
              <div className="section-head-row">
                <h2>Classic positions</h2>
                <span className="small muted">Positions the path doesn't cover, with a coach: train, then test. A passed test
                  comes back for review at growing intervals.</span>
              </div>
              {classics.map((b) => (
                <div key={b.id} className="classic-group">
                  <h3>{b.title}</h3>
                  <div className="study-list">{b.studies.map((s) => <StudyRow key={s.id} s={s} />)}</div>
                </div>
              ))}
            </section>
          )}
        </>
      )}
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
