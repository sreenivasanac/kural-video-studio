import { Range, SwitchRow } from "@lucid/companion-ui";
import { seconds, times, type Pacing } from "../lib/pace";

/** The same controls for one video, one channel and the defaults. */
export function PacingFields({ value, onChange, onCommit }: {
  value: Pacing;
  onChange: (value: Pacing) => void;
  onCommit?: (value: Pacing) => void;
}) {
  const field = (key: "speech_speed" | "pause_threshold_sec" | "kept_breath_sec" | "silence_speed") => ({
    value: value[key],
    onChange: (next: number) => onChange({ ...value, [key]: next }),
    onCommit: (next: number) => onCommit?.({ ...value, [key]: next }),
  });
  return (
    <div className="pacing-fields">
      <Range label="Speech speed" min={1} max={2} step={0.05} show={times} {...field("speech_speed")} />
      <Range label="Shorten pauses longer than" min={0.15} max={0.5} step={0.05} show={seconds} {...field("pause_threshold_sec")} />
      <Range label="Breath to keep in each pause" min={0.08} max={0.3} step={0.01} show={seconds} {...field("kept_breath_sec")} />
      <Range label="Speed through pauses" min={1.5} max={4} step={0.1} show={times} {...field("silence_speed")} />
      <SwitchRow
        label="Keep music and chanting"
        hint="Played at normal speed, never shortened"
        checked={value.keep_music}
        onChange={(keep_music) => {
          onChange({ ...value, keep_music });
          onCommit?.({ ...value, keep_music });
        }}
      />
    </div>
  );
}
