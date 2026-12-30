import type { Engine, ModelInfo, Settings, SettingsChange } from "@lucid/shared-types";
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, messageOf } from "./api";

type Models = {
  models: ModelInfo[];
  settings: Settings | null;
  error: string | null;
  reload: () => Promise<void>;
  /** The model for this video, or the default when none was picked. */
  modelFor: (videoId?: string, usedBefore?: string | null) => string | null;
  /** Pick for one video, or (without a video) as the default. */
  pick: (modelId: string, videoId?: string) => Promise<void>;
  save: (change: SettingsChange) => Promise<void>;
  /** Where the words of the next new video come from. */
  engine: Engine;
  setEngine: (engine: Engine) => void;
};
const Context = createContext<Models | null>(null);

export function ModelsProvider({ children }: { children: ReactNode }) {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [engine, setEngine] = useState<Engine>("auto");

  const reload = useCallback(async () => {
    try {
      const [list, saved] = await Promise.all([
        api<ModelInfo[]>("GET", "/settings/models"),
        api<Settings>("GET", "/settings"),
      ]);
      setModels(list);
      setSettings(saved);
      setError(null);
    } catch (problem) {
      setError(messageOf(problem));
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  const modelFor = useCallback(
    (videoId?: string, usedBefore?: string | null) =>
      (videoId && picked[videoId]) || usedBefore || settings?.default_model || null,
    [picked, settings],
  );
  const save = useCallback(async (change: SettingsChange) => setSettings(await api<Settings>("PATCH", "/settings", change)), []);
  const pick = useCallback(async (modelId: string, videoId?: string) => {
    if (videoId) setPicked((now) => ({ ...now, [videoId]: modelId }));
    else await save({ default_model: modelId });
  }, [save]);

  const value = useMemo(
    () => ({ models, settings, error, reload, modelFor, pick, save, engine, setEngine }),
    [models, settings, error, reload, modelFor, pick, save, engine],
  );
  return <Context value={value}>{children}</Context>;
}

export function useModels() {
  const value = use(Context);
  if (!value) throw new Error("useModels needs ModelsProvider");
  return value;
}
