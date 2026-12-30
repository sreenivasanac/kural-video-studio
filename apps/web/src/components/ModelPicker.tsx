import { Popover, Select } from "@lucid/companion-ui";
import type { Engine, ModelInfo } from "@lucid/shared-types";
import { Check, ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link, useMatch } from "react-router-dom";
import { messageOf } from "../lib/api";
import { useModels } from "../lib/models";
import { useToast } from "../lib/toast";

export const ENGINES: { value: Engine; label: string }[] = [
  { value: "auto", label: "Automatic" },
  { value: "captions", label: "YouTube captions" },
  { value: "gemini", label: "Gemini" },
  { value: "sarvam", label: "Sarvam, for Indian languages" },
];

const price = ({ price: p, kind }: ModelInfo) => {
  if (p) return `$${p[0]} in and $${p[1]} out per million tokens`;
  return kind === "local" ? "Runs on your computer" : "Uses your own subscription";
};

export function ModelPicker() {
  const videoId = useMatch("/app/v/:id")?.params.id;
  const { models, modelFor, pick, engine, setEngine, error } = useModels();
  const [open, setOpen] = useState(false);
  const notify = useToast();
  const current = modelFor(videoId);
  const writers = models.filter((model) => model.kind !== "voice");
  const name = writers.find((model) => model.id === current)?.label ?? current?.split(":").slice(1).join(":") ?? "Choose a model";

  async function choose(model: ModelInfo) {
    setOpen(false);
    try {
      await pick(model.id, videoId);
      notify(videoId ? `${model.label} will write the next parts of this video` : `${model.label} is now your default`);
    } catch (problem) {
      notify(messageOf(problem));
    }
  }

  return (
    <Popover
      title={videoId ? "Model for this video" : "Default model"}
      wide
      open={open}
      onOpenChange={setOpen}
      trigger={
        <button type="button" className="btn model-btn">
          <span className="vh">Model: </span>
          <span className="model-name">{name}</span>
          <ChevronDown size={15} aria-hidden />
        </button>
      }
    >
      {error && <p className="bad">{error}</p>}
      <div role="group" aria-label="Model" className="opts">
        {writers.map((model) => (
          <button
            key={model.id}
            type="button"
            aria-pressed={model.id === current}
            className="opt"
            disabled={!model.available}
            onClick={() => choose(model)}
          >
            <span>
              <b>{model.label}</b>
              <span>{model.available ? price(model) : model.reason}</span>
            </span>
            {model.id === current && <Check size={18} aria-hidden />}
          </button>
        ))}
      </div>
      <div className="pop-foot">
        <span className="lbl">Get the words of new videos from</span>
        <Select label="Get the words of new videos from" value={engine} options={ENGINES} onChange={setEngine} />
        <Link className="lnk" to="/app/settings" onClick={() => setOpen(false)}>Keys and models in Settings</Link>
      </div>
    </Popover>
  );
}
