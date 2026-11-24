import { useEffect, useState } from "react";
import type { Meta, Side } from "../../api";
import { Explorer } from "./Explorer";
import { Report } from "./Report";
import { Repertoire } from "./Repertoire";

type Tab = "report" | "explorer" | "repertoire";

// URL: #/openings/report | #/openings/explorer?color=black&path=e2e4,e7e6 | #/openings/repertoire
function parseHash(): { tab: Tab; color: Side; path: string[] } {
  const [route, query = ""] = window.location.hash.replace(/^#\/openings\/?/, "").split("?");
  const q = new URLSearchParams(query);
  const tab = (["report", "explorer", "repertoire"].includes(route) ? route : "report") as Tab;
  const color = q.get("color") === "black" ? "black" : "white";
  const path = (q.get("path") ?? "").split(",").filter(Boolean);
  return { tab, color, path };
}

function writeHash(tab: Tab, color?: Side, path?: string[]) {
  const q = tab === "explorer" ? `?color=${color}&path=${(path ?? []).join(",")}` : "";
  window.location.hash = `#/openings/${tab}${q}`;
}

export function Openings({ meta }: { meta: Meta | null }) {
  const [state, setState] = useState(parseHash);
  useEffect(() => {
    const on = () => setState(parseHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);

  const explore = (color: Side, path: string[]) => {
    writeHash("explorer", color, path);
    window.scrollTo({ top: 0 });
  };

  return (
    <section className="page wide">
      <header className="page-head">
        <div>
          <h1>Openings</h1>
          <p className="muted">What you play, how it goes, and what could work better.</p>
        </div>
        <div className="tabs" role="tablist">
          {(["report", "explorer", "repertoire"] as Tab[]).map((t) => (
            <button key={t} role="tab" aria-selected={state.tab === t}
              onClick={() => writeHash(t, state.color, state.path)}>
              {t === "report" ? "Report" : t === "explorer" ? "Explorer" : "My repertoire"}
            </button>
          ))}
        </div>
      </header>
      {state.tab === "report" && <Report meta={meta} onExplore={explore} />}
      {state.tab === "explorer" && (
        <Explorer color={state.color} path={state.path} onNavigate={(c, p) => writeHash("explorer", c, p)} />
      )}
      {state.tab === "repertoire" && <Repertoire onExplore={explore} />}
    </section>
  );
}
