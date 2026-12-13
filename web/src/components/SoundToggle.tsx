import { Volume2, VolumeX } from "lucide-react";
import { useSoundSetting } from "../lib/feedback";

/** Speaker button: turns training sounds on or off (remembered). */
export function SoundToggle() {
  const [on, set] = useSoundSetting();
  return (
    <button className="icon-btn" onClick={() => set(!on)} aria-pressed={on}
      title={on ? "Sounds on: click to mute" : "Sounds off: click for move sounds and chimes on right and wrong answers"}
      aria-label={on ? "Mute sounds" : "Turn sounds on"}>
      {on ? <Volume2 size={18} /> : <VolumeX size={18} />}
    </button>
  );
}
