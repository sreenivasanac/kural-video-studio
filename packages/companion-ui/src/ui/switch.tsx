import { Switch as Base } from "@base-ui/react/switch";
import { useId, type ReactNode } from "react";

/** The whole row is the control, so it is easy to hit on a phone. */
export function SwitchRow({ label, hint, checked, onChange, disabled }: {
  label: ReactNode;
  hint?: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
}) {
  const id = useId();
  return (
    <label className="switch-row">
      <span>
        <span id={id}>{label}</span>
        {hint && <small id={`${id}-hint`}>{hint}</small>}
      </span>
      <Base.Root
        className="switch"
        checked={checked}
        onCheckedChange={onChange}
        disabled={disabled}
        aria-labelledby={id}
        aria-describedby={hint ? `${id}-hint` : undefined}
      >
        <Base.Thumb className="switch-thumb" />
      </Base.Root>
    </label>
  );
}
