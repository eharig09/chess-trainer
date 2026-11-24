// Working drawings on a board, like other chess programs: they belong to the position on screen, vanish when
// the position changes or on a left click, and are only kept when saved on purpose.
import { useEffect, useState } from "react";
import type { Shape } from "./lines";

export interface Drawings {
  shapes: Shape[];
  setShapes: (s: Shape[]) => void;
  saved: Shape[];
  /** Working drawings differ from what's saved for this position. */
  dirty: boolean;
}

export function useDrawings(saved: Shape[], positionKey: string): Drawings {
  const [shapes, setShapes] = useState<Shape[]>(saved);
  const savedKey = JSON.stringify(saved);
  // a new position (or a save) shows that position's saved drawings, nothing else
  useEffect(() => { setShapes(saved); }, [positionKey, savedKey]); // eslint-disable-line react-hooks/exhaustive-deps
  return { shapes, setShapes, saved, dirty: JSON.stringify(shapes) !== savedKey };
}
