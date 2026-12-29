import { Tip } from "@lucid/companion-ui";
import { Moon, Sun } from "lucide-react";
import { setTheme, useTheme } from "../lib/theme";

export function ThemeToggle({ className = "icbtn", side }: { className?: string; side?: "right" | "bottom" }) {
  const theme = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  const label = `Switch to ${next} mode`;
  return (
    <Tip text={label} side={side}>
      <button type="button" className={className} aria-label={label} onClick={() => setTheme(next)}>
        {theme === "dark" ? <Sun size={18} strokeWidth={1.75} aria-hidden /> : <Moon size={18} strokeWidth={1.75} aria-hidden />}
      </button>
    </Tip>
  );
}
