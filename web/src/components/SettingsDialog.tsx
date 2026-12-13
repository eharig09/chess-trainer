// Settings: the Lichess account, appearance, board colours, coordinates, move animation and sounds. The account is kept
// by the app (data/profile.json); the rest is saved in this browser.
import { Monitor, Moon, Sun, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, connectToken, type Profile } from "../api";
import { setMoveSounds, setSoundOn, setSoundVolume, useSoundPrefs, type Volume } from "../lib/feedback";
import { ANIMATION_MS, BOARD_THEMES, useSettings, type Animation } from "../lib/settings";

export function SettingsDialog({ onClose }: { onClose: () => void }) {
  const [s, set] = useSettings();
  const sound = useSoundPrefs();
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

        <LichessAccount />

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
            <p className="small muted">A chime for right answers that climbs with each one in a row, a low tone for wrong ones.</p>
          </div>
          <div className="seg" role="group" aria-label="Sounds">
            <button aria-pressed={sound.on} onClick={() => setSoundOn(true)}>On</button>
            <button aria-pressed={!sound.on} onClick={() => setSoundOn(false)}>Off</button>
          </div>
        </section>
        {sound.on && (
          <>
            <section className="setting setting-row">
              <div>
                <h3>Move sounds</h3>
                <p className="small muted">A wooden knock as pieces land; captures, checks and castling each sound their own.</p>
              </div>
              <div className="seg" role="group" aria-label="Move sounds">
                <button aria-pressed={sound.moves} onClick={() => setMoveSounds(true)}>On</button>
                <button aria-pressed={!sound.moves} onClick={() => setMoveSounds(false)}>Off</button>
              </div>
            </section>
            <section className="setting setting-row">
              <div><h3>Volume</h3></div>
              <div className="seg" role="group" aria-label="Volume">
                {(["quiet", "medium", "loud"] as Volume[]).map((v) => (
                  <button key={v} aria-pressed={sound.volume === v} onClick={() => setSoundVolume(v)}>
                    {v[0].toUpperCase() + v.slice(1)}
                  </button>
                ))}
              </div>
            </section>
          </>
        )}
      </div>
    </div>
  );
}

const SOURCE: Record<string, string> = {
  app: "saved in the app", ".env": "from the .env file", environment: "from the LICHESS_TOKEN environment variable",
};

/** The Lichess account the games come from, and its token: paste a token, it's checked with Lichess, then kept. */
function LichessAccount() {
  const [p, setP] = useState<Profile | null>(null);
  const [open, setOpen] = useState(false);
  const [tok, setTok] = useState("");
  const [state, setState] = useState<{ busy?: boolean; error?: string; ok?: string }>({});
  useEffect(() => { api.profile().then(setP).catch(() => {}); }, []);
  const save = async () => {
    setState({ busy: true });
    try {
      const r = await connectToken(tok);
      setP(r); setTok(""); setOpen(false); setState({ ok: `Connected: ${r.username}.` });
    } catch (e) {
      setState({ error: (e as Error).message });
    }
  };
  const forget = async () => { setP(await api.forgetToken()); setState({ ok: "Token removed from the app." }); };
  if (!p) return null;
  return (
    <section className="setting">
      <div className="setting-row">
        <div>
          <h3>Lichess account</h3>
          <p className="small muted">
            {p.username ? <>Games from <strong>{p.username}</strong>. </> : "No account yet. "}
            {p.token ? `Token ${SOURCE[p.token]}.` : "No token: the opening explorer, master games and puzzle activity need one."}
          </p>
        </div>
        {!open && <button onClick={() => { setOpen(true); setState({}); }}>{p.token ? "Change token" : "Connect a token"}</button>}
      </div>
      {open && (
        <div className="token-form">
          <p className="small">Create a token on Lichess (the link asks for {p.scopes.join(" and ")}, which the app uses),
            copy it, and paste it here. It's checked with Lichess, then kept on this computer only.</p>
          <a className="small" href={p.token_page} target="_blank" rel="noreferrer">Create a token on Lichess ↗</a>
          <div className="row">
            <input type="password" value={tok} onChange={(e) => setTok(e.target.value)} placeholder="lip_…" aria-label="Lichess token"
              autoComplete="off" spellCheck={false} onKeyDown={(e) => { if (e.key === "Enter" && tok.trim()) save(); }} />
            <button className="primary" disabled={!tok.trim() || state.busy} onClick={save}>{state.busy ? "Checking…" : "Connect"}</button>
            <button className="link small" onClick={() => { setOpen(false); setTok(""); setState({}); }}>Cancel</button>
          </div>
        </div>
      )}
      {state.error && <p className="small bad-ink">{state.error}</p>}
      {state.ok && <p className="small good-ink">{state.ok}</p>}
      {p.token === "app" && !open && <button className="link small" onClick={forget}>Remove the saved token</button>}
    </section>
  );
}
