// The move that led to a training position: named in the side panel, highlighted on the board, and replayable
// (the board shows the position before it for a moment, then plays it again). Step one of the thinking routine
// is "what did the last move change?", so every drill from a game shows it.
import { RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";

/** Board fen and last-move highlight for a position, with a replay of the move that led to it. */
export function useLastMoveReplay(fen: string, prevFen: string | null | undefined, prevUci: string | null | undefined) {
  const [showPrev, setShowPrev] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => { setShowPrev(false); window.clearTimeout(timer.current); }, [fen]);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const replay = () => {
    if (!prevFen) return;
    window.clearTimeout(timer.current);
    setShowPrev(true);
    timer.current = window.setTimeout(() => setShowPrev(false), 700);
  };
  return {
    boardFen: showPrev && prevFen ? prevFen : fen,
    lastMove: showPrev ? null : prevUci ?? null,
    replaying: showPrev,
    replay: prevFen ? replay : undefined,
  };
}

export function LastMove({ san, who, onReplay }: { san: string; who?: string; onReplay?: () => void }) {
  return (
    <div className="last-move">
      <span className="lm-label">Last move{who ? ` · ${who}` : ""}</span>
      <strong className="lm-san">{san}</strong>
      {onReplay && (
        <button className="link small lm-replay" onClick={onReplay} title="Show the position before it, then play it again">
          <RotateCcw size={13} /> Replay it
        </button>
      )}
    </div>
  );
}
