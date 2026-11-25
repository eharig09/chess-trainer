// Teach a lesson: one step per position (or per section without positions), a timer per section, the answer
// hidden until I reveal it, a free board to show lines, and the plan's recap at the end (one success, one takeaway).
import { useEffect, useState } from "react";
import { AnalysisBoard } from "../../components/AnalysisBoard";
import { go, teachApi, type Lesson, type LessonItem, type Section, type TeachOverview } from "./teachApi";
import { PageLoading } from "../../components/Loading";

interface Step { si: number; section: Section; item: LessonItem | null; n: number; of: number }

const mmss = (s: number) => `${Math.floor(Math.abs(s) / 60)}:${String(Math.floor(Math.abs(s) % 60)).padStart(2, "0")}`;

export function Present({ id }: { id: number }) {
  const [lesson, setLesson] = useState<Lesson | null>(null);
  const [ov, setOv] = useState<TeachOverview | null>(null);
  const [step, setStep] = useState(0);
  const [revealed, setRevealed] = useState(false);
  const [now, setNow] = useState(Date.now());
  const [started] = useState(Date.now());
  const [sectionStart, setSectionStart] = useState<{ si: number; t: number }>({ si: 0, t: Date.now() });

  useEffect(() => {
    teachApi.lesson(id).then(setLesson).catch(() => setLesson(null));
    teachApi.overview().then(setOv).catch(() => {});
  }, [id]);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, []);

  if (!lesson || !ov) return <PageLoading label="Loading the lesson…" board />;

  const steps: Step[] = [];
  lesson.sections.forEach((s, si) => {
    const items = s.items.length ? s.items : [null];
    items.forEach((it, k) => steps.push({ si, section: s, item: it, n: k + 1, of: items.length }));
  });
  const total = steps.length + 1;                    // + the recap/finish step
  const finishing = step >= steps.length;
  const cur = steps[Math.min(step, steps.length - 1)];
  const goStep = (k: number) => {
    const nk = Math.max(0, Math.min(total - 1, k));
    const si = steps[Math.min(nk, steps.length - 1)].si;
    if (si !== sectionStart.si) setSectionStart({ si, t: Date.now() });
    setRevealed(false);
    setStep(nk);
  };
  const elapsed = (now - started) / 1000;
  const left = cur.section.minutes * 60 - (now - sectionStart.t) / 1000;

  const head = (
    <header className="page-head compact present-head">
      <div>
        <a href={`#/teach/lesson/${lesson.id}`} className="back">← Edit lesson</a>
        <h1>{lesson.title}</h1>
      </div>
      <div className="row present-progress" aria-label="Lesson progress">
        {steps.map((s, k) => (
          <button key={k} className={`dot${k === step ? " on" : k < step ? " done" : ""}`} onClick={() => goStep(k)}
            title={`${s.section.title}${s.of > 1 ? ` (${s.n}/${s.of})` : ""}`} aria-label={`Step ${k + 1}: ${s.section.title}`} />
        ))}
        <button className={`dot finish${finishing ? " on" : ""}`} onClick={() => goStep(steps.length)} title="Finish" aria-label="Finish" />
        <span className="small muted num">⏱ {mmss(elapsed)}</span>
      </div>
    </header>
  );

  if (finishing) return (
    <section className="page wide teach">
      {head}
      <Finish lesson={lesson} minutes={Math.round(elapsed / 60)} onBack={() => goStep(steps.length - 1)} />
    </section>
  );

  const panel = (
    <TeachPanel step={cur} index={step} total={total} left={left} revealed={revealed} onReveal={() => setRevealed(true)}
      onPrev={step > 0 ? () => goStep(step - 1) : undefined} onNext={() => goStep(step + 1)} ov={ov} />
  );
  const it = cur.item;
  return (
    <section className="page full teach">
      {head}
      {it && it.type === "position" ? (
        <AnalysisBoard key={`${step}-${revealed ? "a" : "q"}`} id={`lesson-${lesson.id}-${step}`} startFen={it.fen}
          base={revealed ? it.line ?? [] : []} orientation={it.orientation} engine={false}>
          {panel}
        </AnalysisBoard>
      ) : (
        <div className="talk-step">{panel}</div>
      )}
    </section>
  );
}

function TeachPanel({ step, index, total, left, revealed, onReveal, onPrev, onNext, ov }: {
  step: Step; index: number; total: number; left: number; revealed: boolean; onReveal: () => void;
  onPrev?: () => void; onNext: () => void; ov: TeachOverview;
}) {
  const { section, item } = step;
  const g = item?.type === "minigame" ? ov.minigames[item.game] : null;
  return (
    <div className="teach-panel">
      <div className="row spread">
        <span className="eyebrow">{section.title}{step.of > 1 ? ` · ${step.n} of ${step.of}` : ""}</span>
        <span className={`timer-pill${left < 0 ? " over" : ""}`} title="Time left for this part of the lesson">
          {left < 0 ? `+${mmss(left)} over` : `${mmss(left)} left`}
        </span>
      </div>

      {item?.type === "position" && (
        <>
          <p className="teach-prompt">{item.prompt}</p>
          {revealed ? (
            <div className="banner good">
              <strong>Answer</strong>
              <span>{item.answer || "No answer written for this position."}</span>
              {item.line && item.line.length > 0 && <span className="small">The line is in the move list: step through it with →.</span>}
            </div>
          ) : (
            <button onClick={onReveal}>Show the answer</button>
          )}
          {item.source && <span className="small muted">{item.source}</span>}
        </>
      )}

      {g && item?.type === "minigame" && (
        <div className="card">
          <h2>Mini-game: {g.title}</h2>
          <p>{g.text}</p>
          <a className="button primary" href={`#/teach/game/${item.game}`} target="_blank" rel="noreferrer">Open the mini-game ↗</a>
          <p className="small muted">Opens in a new tab, so the lesson stays here.</p>
        </div>
      )}

      {!item && <p className="small muted">{section.purpose}</p>}

      {section.questions.length > 0 && (
        <div className="teach-questions">
          <h3>Ask</h3>
          <ul>{section.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        </div>
      )}
      {section.notes && (
        <details className="teach-notes" open={!item || item.type !== "position"}>
          <summary>Your notes</summary>
          <p>{section.notes}</p>
        </details>
      )}

      <div className="row spread step-nav">
        <button onClick={onPrev} disabled={!onPrev}>◀ Back</button>
        <span className="small muted">{index + 1} / {total}</span>
        <button className="primary" onClick={onNext}>{index + 2 === total ? "Finish ▶" : "Next ▶"}</button>
      </div>
    </div>
  );
}

function Finish({ lesson, minutes, onBack }: { lesson: Lesson; minutes: number; onBack: () => void }) {
  const [student, setStudent] = useState("");
  const [success, setSuccess] = useState("");
  const [takeaway, setTakeaway] = useState("");
  const [saved, setSaved] = useState(false);
  return (
    <div className="card finish-card">
      <h2>Recap</h2>
      <p className="muted">The plan's last step: name one success and one takeaway. Ask the student first, then write them down.</p>
      <label className="field-block"><span>Student (optional)</span>
        <input className="line-input" value={student} onChange={(e) => setStudent(e.target.value)} maxLength={120} placeholder="e.g. Sam, or 'practice on my own'" />
      </label>
      <label className="field-block"><span>One success</span>
        <input className="line-input" value={success} onChange={(e) => setSuccess(e.target.value)} maxLength={500} placeholder="e.g. Found the fork on her own in the second exercise" />
      </label>
      <label className="field-block"><span>One takeaway</span>
        <input className="line-input" value={takeaway} onChange={(e) => setTakeaway(e.target.value)} maxLength={500} placeholder="e.g. Before moving, check which pieces have no defender" />
      </label>
      {saved ? (
        <div className="banner good">
          <strong>✓ Logged: {minutes} min. It counts toward this week's teaching on your plan.</strong>
          <div className="row"><button className="primary" onClick={() => go.edit(lesson.id)}>Back to the lesson</button>
            <button onClick={() => go.home()}>All lessons</button></div>
        </div>
      ) : (
        <div className="row">
          <button onClick={onBack}>◀ Back</button>
          <button className="primary" onClick={async () => { await teachApi.practiced(lesson.id, { student, success, takeaway, minutes }); setSaved(true); }}>
            Log this lesson as taught
          </button>
        </div>
      )}
    </div>
  );
}
