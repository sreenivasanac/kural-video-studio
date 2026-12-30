import { Slider } from "@base-ui/react/slider";

/** One number on a scale. The value is written out, so nobody has to read it off the track. */
export function Range({ label, hint, value, min, max, step, show, onChange, onCommit }: {
  label: string;
  hint?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  show: (value: number) => string;
  onChange: (value: number) => void;
  /** The person let go: save now, not on every step. */
  onCommit?: (value: number) => void;
}) {
  const one = (next: number | readonly number[]) => (typeof next === "number" ? next : next[0]!);
  return (
    <Slider.Root
      className="range"
      value={value}
      min={min}
      max={max}
      step={step}
      thumbAlignment="edge"
      onValueChange={(next) => onChange(one(next))}
      onValueCommitted={(next) => onCommit?.(one(next))}
    >
      <div className="range-top">
        <Slider.Label className="lbl">{label}</Slider.Label>
        <span className="num">{show(value)}</span>
      </div>
      {hint && <p className="quiet">{hint}</p>}
      <Slider.Control className="range-control">
        <Slider.Track className="range-track">
          <Slider.Indicator className="range-fill" />
          <Slider.Thumb className="range-thumb" getAriaValueText={(_, now) => show(now)} />
        </Slider.Track>
      </Slider.Control>
    </Slider.Root>
  );
}
