// The analysis workspace: board, move list and tools on one screen.
//   1280px and wider   board | moves | tools      (three columns, each the full height: the move list never stops short)
//   900–1279px         board | moves over tools
//   narrow screens     everything stacked
// Tools can be a list of tabs: one panel with a tab bar instead of a stack of cards.
// The board is sized from the space left below the page header, so the move list is never below the fold.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { FlipContext } from "../lib/flip";
import type { Lines } from "../lib/useLines";
import { LineControls } from "./MoveTree";

export interface ToolTab { key: string; label: string; content: ReactNode; badge?: string | number | null }

export function Workspace({ board, under, moves, tools, tab, onTab, nav, className = "" }: {
  board: ReactNode;
  /** A line or two under the board (drawing bar, status). */
  under?: ReactNode;
  moves: ReactNode;
  tools?: ReactNode | ToolTab[];
  /** Controlled tab (optional): which tool tab is open. */
  tab?: string;
  onTab?: (key: string) => void;
  /** Step through moves with the mouse wheel over the board. */
  nav?: { prev: (() => void) | null; next: (() => void) | null };
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const [flipped, setFlipped] = useState(false);
  const [ownTab, setOwnTab] = useState<string | null>(null);
  const tabs = Array.isArray(tools) ? (tools as ToolTab[]) : null;
  const activeKey = tabs ? ((tab ?? ownTab) && tabs.some((t) => t.key === (tab ?? ownTab)) ? (tab ?? ownTab)! : tabs[0]?.key) : null;
  const pick = (k: string) => { setOwnTab(k); onTab?.(k); };

  // where the workspace starts decides how much height is left for the board
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const top = Math.round(el.getBoundingClientRect().top + window.scrollY);
    if (el.style.getPropertyValue("--ws-top") !== `${top}px`) el.style.setProperty("--ws-top", `${top}px`);
  });
  useEffect(() => {
    const on = () => {
      const el = ref.current;
      if (el) el.style.setProperty("--ws-top", `${Math.round(el.getBoundingClientRect().top + window.scrollY)}px`);
    };
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);

  // F flips the board
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).closest("input, textarea, select") || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "f" || e.key === "F") setFlipped((f) => !f);
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  // mouse wheel over the board steps through the moves (only when the page itself doesn't scroll)
  const navRef = useRef(nav);
  navRef.current = nav;
  useEffect(() => {
    const el = boardRef.current;
    if (!el) return;
    let last = 0;
    const on = (e: WheelEvent) => {
      const n = navRef.current;
      if (!n || window.innerWidth < 900) return;
      e.preventDefault();
      const now = Date.now();
      if (now - last < 70 || Math.abs(e.deltaY) < 4) return;
      last = now;
      (e.deltaY > 0 ? n.next : n.prev)?.();
    };
    el.addEventListener("wheel", on, { passive: false });
    return () => el.removeEventListener("wheel", on);
  }, []);

  return (
    <FlipContext.Provider value={{ flipped, toggle: () => setFlipped((f) => !f) }}>
      <div ref={ref} className={`ws${tools ? "" : " no-tools"} ${className}`}>
        <div className="ws-board" ref={boardRef}>
          {board}
          {under && <div className="ws-under">{under}</div>}
        </div>
        <div className="ws-side">
          <div className="ws-moves">{moves}</div>
          {tabs ? (
            <div className="ws-tools panel">
              <div className="tool-tabs" role="tablist" aria-label="Tools">
                {tabs.map((t) => (
                  <button key={t.key} role="tab" aria-selected={t.key === activeKey} onClick={() => pick(t.key)}>
                    {t.label}{t.badge ? <span className="tab-badge">{t.badge}</span> : null}
                  </button>
                ))}
              </div>
              <div className="tool-body" role="tabpanel">{tabs.find((t) => t.key === activeKey)?.content}</div>
            </div>
          ) : tools ? <div className="ws-tools">{tools as ReactNode}</div> : null}
        </div>
      </div>
    </FlipContext.Provider>
  );
}

/** The move list panel: an optional heading line, the moves (scrolling), and the navigation bar. */
export function MovesPanel({ lines, onNav, onRemove, allowClear, head, children }: {
  lines: Lines;
  onNav: (p: string[]) => void;
  onRemove?: (p: string[]) => void;
  allowClear?: boolean;
  head?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="moves-panel">
      <div className="mp-head">
        <div className="mp-title">{head}</div>
        <HelpButton />
      </div>
      {children}
      <LineControls lines={lines} onNav={onNav} onRemove={onRemove} allowClear={allowClear} />
    </div>
  );
}

const HELP: [string, string][] = [
  ["← →", "back / forward: ▶ follows the main line, or the variation you are in"],
  ["↓ ↑", "step into a variation / back out to the line it came from"],
  ["Home End", "start / end of the line"],
  ["Wheel", "over the board: step through moves"],
  ["F", "flip the board"],
  ["Drag", "play any move: a new move becomes a variation, every line is kept"],
  ["Right-click", "mark a square; right-drag draws an arrow"],
  ["Shift / Alt", "red / blue drawings (both: yellow)"],
  ["Left-click", "clears your drawings; a second click hides the engine's suggestion arrows until the position changes"],
  ["Esc", "clears drawings and suggestion arrows at once"],
];

export function HelpButton() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !(e.target as HTMLElement).closest(".help-pop, .help-btn")) setOpen(false);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", close); };
  }, [open]);
  return (
    <span className="help-wrap">
      <button className="help-btn" aria-expanded={open} aria-label="Keyboard and mouse shortcuts" title="Shortcuts"
        onClick={() => setOpen(!open)}>?</button>
      {open && (
        <div className="help-pop" role="dialog" aria-label="Shortcuts">
          <dl>
            {HELP.map(([k, v]) => <div key={k}><dt><kbd>{k}</kbd></dt><dd>{v}</dd></div>)}
          </dl>
        </div>
      )}
    </span>
  );
}
