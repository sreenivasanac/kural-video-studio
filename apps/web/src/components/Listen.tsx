import { clock } from "@lucid/companion-ui";
import type { ShowcaseVideo } from "@lucid/shared-types";
import { Pause, Play } from "lucide-react";
import { useRef, useState } from "react";

type Clip = { id: string; label: string; src: string; duration_ms: number };

/** Two recordings of the same words. Switching keeps your place, so the difference is easy to hear. */
function Compare({ title, note, clips }: { title: string; note: string; clips: Clip[] }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [current, setCurrent] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [done, setDone] = useState(0); // 0 to 1
  const [failed, setFailed] = useState(false);
  const clip = clips[current]!;

  function choose(next: number) {
    if (next === current) return;
    const player = audio.current!;
    const share = player.duration ? player.currentTime / player.duration : 0;
    const wasPlaying = !player.paused;
    setCurrent(next);
    player.preload = "auto"; // nothing is fetched before the first click
    player.src = clips[next]!.src;
    player.addEventListener("loadedmetadata", () => {
      player.currentTime = share * player.duration;
      if (wasPlaying) void player.play();
    }, { once: true });
  }

  return (
    <div className="listen">
      <h2>{title}</h2>
      <p>{note}</p>
      <div className="listen-row">
        <button
          type="button"
          className="btn btn-icon"
          aria-label={playing ? `Pause ${clip.label}` : `Play ${clip.label}`}
          onClick={() => (playing ? audio.current!.pause() : audio.current!.play().catch(() => setFailed(true)))}
        >
          {playing ? <Pause size={18} aria-hidden /> : <Play size={18} aria-hidden />}
        </button>
        {clips.length > 1 ? (
          <div className="seg" role="group" aria-label={title}>
            {clips.map((item, i) => (
              <button key={item.id} type="button" aria-pressed={i === current} onClick={() => choose(i)}>
                {item.label} <span className="num">{clock(item.duration_ms / 1000)}</span>
              </button>
            ))}
          </div>
        ) : (
          <span>{clip.label} <span className="num quiet">{clock(clip.duration_ms / 1000)}</span></span>
        )}
      </div>
      <div className="listen-bar" aria-hidden><i style={{ transform: `scaleX(${done})` }} /></div>
      {failed && <p className="bad" role="alert">This clip didn't load. Reload the page to try again.</p>}
      <audio
        ref={audio}
        src={clips[0]!.src}
        preload="none"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onError={() => setFailed(true)}
        onTimeUpdate={(event) => {
          const { currentTime, duration } = event.currentTarget;
          setDone(duration ? currentTime / duration : 0);
        }}
      />
    </div>
  );
}

export function Listen({ pace, dub }: Pick<ShowcaseVideo, "pace" | "dub">) {
  if (!pace && !dub) return null;
  return (
    <section className="listens" aria-label="Hear the difference">
      {pace && (
        <Compare
          title="The same words, sooner"
          note={`A real clip from ${clock(pace.start_sec)} to ${clock(pace.end_sec)}. Long pauses are cut and the voice stays the speaker's own.`}
          clips={[
            { id: "original", label: "Original", ...pace.original },
            { id: "paced", label: "Natural faster", ...pace.paced },
          ]}
        />
      )}
      {dub && (
        <Compare
          title="An easier accent"
          note="AI-converted sample. The words are the speaker's; the voice is made by a computer."
          clips={[{ id: "dub", label: "AI-converted sample", ...dub.clip }]}
        />
      )}
    </section>
  );
}
