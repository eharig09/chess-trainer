// Settings: appearance, board colours, coordinates, move animation and sounds. Saved in this browser.
import { Monitor, Moon, Sun, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { useSoundSetting } from "../lib/feedback";
import { ANIMATION_MS, BOARD_THEMES, useSettings, type Animation } from "../lib/settings";

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const [s, set] = useSettings();
  const [sound, setSound] = useSoundSetting();
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const on = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", on);
    panel.current?.querySelector<HTMLElement>("button")?.focus();
    return () => window.removeEventListener("keydown", on);
  }, [onClose]);

  return (
    <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="settings-title" ref={panel}>
        <header className="modal-head">
          <h2 id="settings-title">Settings</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close settings"><X size={18} /></button>
        </header>

        <section className="setting">
          <h3>Appearance</h3>
          <div className="seg" role="group" aria-label="Appearance">
            <button aria-pressed={s.theme === "system"} onClick={() => set({ theme: "system" })}><Monitor size={15} /> System</button>
            <button aria-pressed={s.theme === "light"} onClick={() => set({ theme: "light" })}><Sun size={15} /> Light</button>
            <button aria-pressed={s.theme === "dark"} onClick={() => set({ theme: "dark" })}><Moon size={15} /> Dark</button>
          </div>
        </section>

        <section className="setting">
          <h3>Board colours</h3>
          <div className="board-swatches" role="group" aria-label="Board colours">
            {BOARD_THEMES.map((b) => (
              <button key={b.id} className="swatch" aria-pressed={s.board === b.id} onClick={() => set({ board: b.id })}>
                <span className="swatch-board" aria-hidden>
                  <span style={{ background: b.light }} /><span style={{ background: b.dark }} />
                  <span style={{ background: b.dark }} /><span style={{ background: b.light }} />
                </span>
                {b.label}
              </button>
            ))}
          </div>
        </section>

        <section className="setting setting-row">
          <div>
            <h3>Coordinates</h3>
            <p className="small muted">Files and ranks on the board's edge. Turn them off to test yourself.</p>
          </div>
          <div className="seg" role="group" aria-label="Coordinates">
            <button aria-pressed={s.coords} onClick={() => set({ coords: true })}>On</button>
            <button aria-pressed={!s.coords} onClick={() => set({ coords: false })}>Off</button>
          </div>
        </section>

        <section className="setting setting-row">
          <div>
            <h3>Move animation</h3>
            <p className="small muted">How pieces slide when moves are played or replayed.</p>
          </div>
          <div className="seg" role="group" aria-label="Move animation">
            {(Object.keys(ANIMATION_MS) as Animation[]).map((a) => (
              <button key={a} aria-pressed={s.animation === a} onClick={() => set({ animation: a })}>{a[0].toUpperCase() + a.slice(1)}</button>
            ))}
          </div>
        </section>

        <section className="setting setting-row">
          <div>
            <h3>Your plan</h3>
            <p className="small muted">Start date, rating goals and repertoire names.</p>
          </div>
          <a className="button" href="#/plan?tab=settings" onClick={onClose}>Plan settings →</a>
        </section>

        <section className="setting setting-row">
          <div>
            <h3>Sounds</h3>
            <p className="small muted">A short tone on right and wrong answers in drills.</p>
          </div>
          <div className="seg" role="group" aria-label="Sounds">
            <button aria-pressed={sound} onClick={() => setSound(true)}>On</button>
            <button aria-pressed={!sound} onClick={() => setSound(false)}>Off</button>
          </div>
        </section>
      </div>
    </div>
  );
}
