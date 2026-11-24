// Board flip shared by a workspace's board and its controls (F key or the ⇅ button).
import { createContext, useContext } from "react";

export interface Flip { flipped: boolean; toggle: (() => void) | null }
export const FlipContext = createContext<Flip>({ flipped: false, toggle: null });
export const useFlip = () => useContext(FlipContext);
