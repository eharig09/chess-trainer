import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Side, type SquareAttempt, type SquareMode, type SquareStat } from "../../api";
import { Board, FILES, isLight, type Mark } from "../../components/Board";
import { pickSquare, squareWeights } from "./logic";
import { SquareStatsView } from "./SquareStats";

type SideChoice = Side | "both";
type Format = "sprint" | "count";

interface Settings {
  mode: SquareMode;
  side: SideChoice;
  format: Format;
  showCoords: boolean;
  focusWeak: boolean;
}

const SPRINT_SECONDS = 30;
const COUNT_QUESTIONS = 20;
const SETTINGS_KEY = "ct.squares.settings";

const MODES: { id: SquareMode; label: string; help: string }[] = [
  { id: "find", label: "Find the square", help: "A square name appears. Click it on the board." },
  { id: "name", label: "Name the square", help: "A square is highlighted. Type its name (e.g. e4)." },
  { id: "color", label: "Light or dark?", help: "No board. Say whether the named square is light or dark. Press L or D." },
];

interface Question {
  target: string;
  orientation: Side;
  shownAt: number;
}

export function SquareTrainer() {
  const [settings, setSettings] = useState<Settings>(() => {
    const d: Settings = { mode: "find", side: "white", format: "sprint", showCoords: false, focusWeak: true };
    try {
      return { ...d, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}") };
    } catch {
      return d;
    }
  });
  useEffect(() => localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)), [settings]);

  const [phase, setPhase] = useState<"setup" | "playing" | "done">("setup");
  const [tab, setTab] = useState<"train" | "stats">(() => (window.location.hash.endsWith("/stats") ? "stats" : "train"));
  const [q, setQ] = useState<Question | null>(null);
  const [attempts, setAttempts] = useState<SquareAttempt[]>([]);
  const [marks, setMarks] = useState<Record<string, Mark>>({});
  const [typed, setTyped] = useState("");
  const [lastResult, setLastResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [timeLeft, setTimeLeft] = useState(SPRINT_SECONDS);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");

  const weights = useRef<Record<string, number>>({});
  const sessionId = useRef("");
  const markTimer = useRef<number>(0);
  const attemptsRef = useRef<SquareAttempt[]>([]);

  const nextQuestion = useCallback(
    (prev?: string) => {
      const orientation: Side =
        settings.mode === "color" ? "white" : settings.side === "both" ? (Math.random() < 0.5 ? "white" : "black") : settings.side;
      setQ({ target: pickSquare(weights.current, prev), orientation, shownAt: performance.now() });
      setTyped("");
    },
    [settings.mode, settings.side],
  );

  const start = async () => {
    let stats: Record<string, SquareStat> = {};
    try {
      const orient = settings.mode === "color" || settings.side === "both" ? undefined : settings.side;
      stats = (await api.squareStats(settings.mode, orient)).squares;
    } catch {
      /* server offline: train with uniform weights */
    }
    weights.current = squareWeights(stats, settings.focusWeak);
    sessionId.current = crypto.randomUUID();
    attemptsRef.current = [];
    setAttempts([]);
    setMarks({});
    setLastResult(null);
    setTimeLeft(SPRINT_SECONDS);
    setSaveState("idle");
    setPhase("playing");
    nextQuestion();
  };

  const finish = useCallback(async () => {
    setPhase("done");
    setQ(null);
    const list = attemptsRef.current;
    if (!list.length) return;
    setSaveState("saving");
    try {
      await api.saveSquareAttempts(list);
      setSaveState("saved");
    } catch {
      setSaveState("error");
    }
  }, []);

  const answer = useCallback(
    (given: string) => {
      if (!q || phase !== "playing") return;
      const mode = settings.mode;
      const correct =
        mode === "color" ? (given === "light") === isLight(q.target) : given === q.target;
      const a: SquareAttempt = {
        session_id: sessionId.current,
        mode,
        orientation: q.orientation,
        target: q.target,
        answer: given,
        correct,
        ms: Math.round(performance.now() - q.shownAt),
      };
      attemptsRef.current = [...attemptsRef.current, a];
      setAttempts(attemptsRef.current);

      if (mode === "find") {
        setMarks(correct ? { [q.target]: "correct" } : { [given]: "wrong", [q.target]: "hint" });
        window.clearTimeout(markTimer.current);
        markTimer.current = window.setTimeout(() => setMarks({}), 700);
      }
      setLastResult({
        ok: correct,
        text: correct
          ? `${q.target} ✓`
          : mode === "color"
            ? `${q.target} is ${isLight(q.target) ? "light" : "dark"}`
            : mode === "find"
              ? `You clicked ${given}. ${q.target} was the answer (outlined).`
              : `That was ${q.target} (you typed ${given})`,
      });

      if (settings.format === "count" && attemptsRef.current.length >= COUNT_QUESTIONS) {
        finish();
      } else {
        nextQuestion(q.target);
      }
    },
    [q, phase, settings.mode, settings.format, nextQuestion, finish],
  );

  // Sprint countdown
  useEffect(() => {
    if (phase !== "playing" || settings.format !== "sprint") return;
    const startedAt = performance.now();
    const id = window.setInterval(() => {
      const left = Math.max(0, SPRINT_SECONDS - (performance.now() - startedAt) / 1000);
      setTimeLeft(left);
      if (left <= 0) {
        window.clearInterval(id);
        finish();
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [phase, settings.format, finish]);

  // Keyboard: name mode (type "e4") and color mode (L / D)
  useEffect(() => {
    if (phase !== "playing") return;
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if (settings.mode === "color") {
        if (k === "l" || k === "arrowleft") answer("light");
        if (k === "d" || k === "arrowright") answer("dark");
        return;
      }
      if (settings.mode !== "name") return;
      if (k === "backspace" || k === "escape") return setTyped("");
      if (!typed && FILES.includes(k) && k.length === 1) return setTyped(k);
      if (typed && /^[1-8]$/.test(k)) {
        answer(typed + k);
        setTyped("");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [phase, settings.mode, typed, answer]);

  useEffect(() => () => window.clearTimeout(markTimer.current), []);

  const correctCount = attempts.filter((a) => a.correct).length;
  const set = (p: Partial<Settings>) => setSettings({ ...settings, ...p });
  const bottom: Side = q?.orientation ?? (settings.side === "black" ? "black" : "white");

  return (
    <section className="page">
      <header className="page-head">
        <div>
          <h1>Square trainer</h1>
          <p className="muted">Learn the board until you know every square's name and color without thinking.</p>
        </div>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "train"} onClick={() => setTab("train")}>Train</button>
          <button role="tab" aria-selected={tab === "stats"} onClick={() => setTab("stats")} disabled={phase === "playing"}>
            My stats
          </button>
        </div>
      </header>

      {tab === "stats" ? (
        <SquareStatsView />
      ) : (
        <div className="trainer">
          <div className="trainer-board">
            {settings.mode === "color" ? (
              <div className="no-board">
                <span className="muted">No board here. Picture it in your head.</span>
              </div>
            ) : (
              // the band along each edge is the colour of the side sitting there, so the orientation can be
              // seen out of the corner of the eye; when it changes the board spins once (keyed on the side)
              <div key={bottom} className={`side-frame bottom-${bottom}${attempts.length ? " flip" : ""}`}>
                <Board
                  orientation={bottom}
                  showCoords={settings.showCoords}
                  marks={settings.mode === "name" && q ? { [q.target]: "target" } : marks}
                  onSquareClick={phase === "playing" && settings.mode === "find" ? answer : undefined}
                  ariaLabel={settings.mode === "find" ? `Click square ${q?.target ?? ""}, ${bottom} at the bottom` : `${bottom} at the bottom`}
                />
              </div>
            )}
          </div>

          <aside className="trainer-side">
            {phase === "setup" && (
              <>
                <fieldset className="opt">
                  <legend>Drill</legend>
                  {MODES.map((m) => (
                    <label key={m.id} className="radio">
                      <input type="radio" name="mode" checked={settings.mode === m.id} onChange={() => set({ mode: m.id })} />
                      <span>
                        <strong>{m.label}</strong>
                        <small className="muted">{m.help}</small>
                      </span>
                    </label>
                  ))}
                </fieldset>

                {settings.mode !== "color" && (
                  <fieldset className="opt">
                    <legend>Play as</legend>
                    <div className="seg">
                      {(["white", "black", "both"] as SideChoice[]).map((s) => (
                        <button key={s} aria-pressed={settings.side === s} onClick={() => set({ side: s })}>
                          {s === "both" ? "Both (random)" : s[0].toUpperCase() + s.slice(1)}
                        </button>
                      ))}
                    </div>
                  </fieldset>
                )}

                <fieldset className="opt">
                  <legend>Format</legend>
                  <div className="seg">
                    <button aria-pressed={settings.format === "sprint"} onClick={() => set({ format: "sprint" })}>
                      {SPRINT_SECONDS}s sprint
                    </button>
                    <button aria-pressed={settings.format === "count"} onClick={() => set({ format: "count" })}>
                      {COUNT_QUESTIONS} squares
                    </button>
                  </div>
                </fieldset>

                <label className="check">
                  <input type="checkbox" checked={settings.focusWeak} onChange={(e) => set({ focusWeak: e.target.checked })} />
                  <span>Focus on my weak squares</span>
                </label>
                {settings.mode !== "color" && (
                  <label className="check">
                    <input type="checkbox" checked={settings.showCoords} onChange={(e) => set({ showCoords: e.target.checked })} />
                    <span>Show coordinates (easier)</span>
                  </label>
                )}

                <button className="primary big" onClick={start}>Start</button>
              </>
            )}

            {phase === "playing" && q && (
              <>
                <div className="hud">
                  <span>{settings.format === "sprint" ? `${timeLeft.toFixed(1)}s` : `${attempts.length + 1} / ${COUNT_QUESTIONS}`}</span>
                  <span>
                    <strong>{correctCount}</strong> correct
                  </span>
                </div>
                {settings.format === "sprint" && (
                  <div className="timebar" aria-hidden>
                    <div style={{ width: `${(timeLeft / SPRINT_SECONDS) * 100}%` }} />
                  </div>
                )}

                {/* the prompt wears the colour of the side at the bottom, the same as the board's near edge */}
                <div className={`prompt big-prompt${settings.mode === "color" ? "" : ` side-chip on-${q.orientation}`}`} aria-live="polite">
                  {settings.mode === "name" ? (
                    <span className={`typed${typed ? "" : " placeholder"}`}>{(typed || "_") + "_"}</span>
                  ) : (
                    q.target
                  )}
                </div>
                <p className="muted center">
                  {settings.mode === "find" && "Click the square"}
                  {settings.mode === "name" && "Type the file then the rank"}
                  {settings.mode === "color" && "Press L for light or D for dark"}
                </p>

                {settings.mode === "name" && (
                  <div className="keypad">
                    <div className="keyrow">
                      {FILES.split("").map((f) => (
                        <button key={f} aria-pressed={typed === f} onClick={() => setTyped(f)}>{f}</button>
                      ))}
                    </div>
                    <div className="keyrow">
                      {"12345678".split("").map((r) => (
                        <button key={r} disabled={!typed} onClick={() => answer(typed + r)}>{r}</button>
                      ))}
                    </div>
                  </div>
                )}
                {settings.mode === "color" && (
                  <div className="seg wide">
                    <button className="sq-light-btn" onClick={() => answer("light")}>Light (L)</button>
                    <button className="sq-dark-btn" onClick={() => answer("dark")}>Dark (D)</button>
                  </div>
                )}

                <p className={`result ${lastResult ? (lastResult.ok ? "ok" : "bad") : ""}`} aria-live="polite">
                  {lastResult?.text ?? " "}
                </p>
                <button className="link" onClick={finish}>End session</button>
              </>
            )}

            {phase === "done" && (
              <SessionSummary attempts={attempts} saveState={saveState} onAgain={start} onSetup={() => setPhase("setup")} />
            )}
          </aside>
        </div>
      )}
    </section>
  );
}

function SessionSummary({ attempts, saveState, onAgain, onSetup }: {
  attempts: SquareAttempt[];
  saveState: string;
  onAgain: () => void;
  onSetup: () => void;
}) {
  const correct = attempts.filter((a) => a.correct);
  const acc = attempts.length ? Math.round((100 * correct.length) / attempts.length) : 0;
  const avg = correct.length ? correct.reduce((s, a) => s + a.ms, 0) / correct.length / 1000 : 0;
  const missed = [...new Set(attempts.filter((a) => !a.correct).map((a) => a.target))];
  const slowest = [...correct].sort((a, b) => b.ms - a.ms).slice(0, 5);

  return (
    <div className="summary">
      <h2>Session done</h2>
      <div className="tiles">
        <div className="tile"><span className="tile-num">{correct.length}</span><span className="tile-label">correct</span></div>
        <div className="tile"><span className="tile-num">{acc}%</span><span className="tile-label">accuracy</span></div>
        <div className="tile"><span className="tile-num">{avg.toFixed(2)}s</span><span className="tile-label">avg time (correct)</span></div>
      </div>
      {missed.length > 0 && (
        <p><strong>Missed:</strong> {missed.join(", ")}</p>
      )}
      {slowest.length > 0 && (
        <p><strong>Slowest:</strong> {slowest.map((a) => `${a.target} (${(a.ms / 1000).toFixed(1)}s)`).join(", ")}</p>
      )}
      <p className="muted small">
        {saveState === "saving" && "Saving…"}
        {saveState === "saved" && "Saved. These results now shape which squares come up next time."}
        {saveState === "error" && "Couldn't save. Is the API server running on port 8000?"}
      </p>
      <div className="row">
        <button className="primary" onClick={onAgain}>Go again</button>
        <button onClick={onSetup}>Change settings</button>
      </div>
    </div>
  );
}
