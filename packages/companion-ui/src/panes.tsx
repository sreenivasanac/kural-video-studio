import type { Insights, Lang, Script } from "@lucid/shared-types";
import { Search, ThumbsUp } from "lucide-react";
import { useId, useMemo, type ReactNode } from "react";
import { shown } from "./copy";
import { clock, matches, Rich, Text, Time } from "./text";
import type { CompanionProps, Depth, Format, Loadable } from "./types";
import { Select, type Option } from "./ui";

const STYLES = [
  { value: "insightful", label: "Insightful" },
  { value: "actionable", label: "Actionable" },
  { value: "study", label: "Study" },
] as const satisfies Option<string>[];
const FORMATS: Option<Format>[] = [
  { value: "list", label: "List" },
  { value: "prose", label: "Prose" },
  { value: "qa", label: "Q&A" },
];
const DEPTHS: Option<Depth>[] = [
  { value: "detailed", label: "Detailed" },
  { value: "concise", label: "Concise" },
];
const SCRIPTS: Option<Script>[] = [
  { value: "codemix", label: "Codemix" },
  { value: "native", label: "Native" },
  { value: "translit", label: "Translit" },
  { value: "english", label: "English" },
];
const NATIVE_HINT: Record<Lang, string> = {
  ta: "Everything in Tamil script.",
  hi: "Everything in Hindi, in Devanagari.",
  sa: "English as spoken, with Sanskrit in Devanagari.",
};
const SCRIPT_HINT: Record<Exclude<Script, "native">, string> = {
  codemix: "As spoken, with the languages mixed.",
  translit: "Indian-language words in Latin letters.",
  english: "Everything in English.",
};

/** Shared loading and message states, so every tab fails the same way. */
function Pane<T>({ from, children }: { from: Loadable<T>; children: (data: T) => ReactNode }) {
  if (from.state === "ready") return children(from.data);
  if (from.state === "message") {
    return (
      <div className="pane-msg" role="status">
        <p>{from.message}</p>
        {from.action}
      </div>
    );
  }
  return (
    <div className="skeleton" role="status">
      <p className={from.label ? "quiet" : "vh"}>{from.label ?? "Loading"}</p>
      {[92, 78, 85, 40, 88, 70, 64].map((width, i) => (
        <span key={i} style={{ width: `${width}%` }} />
      ))}
    </div>
  );
}

export function InsightsPane({ view, onView, insights, nativeLang, onSeek }: CompanionProps) {
  return (
    <>
      <h2 className="vh">Key insights</h2>
      <div className="selects">
        <Select label="Style" value={view.style} options={STYLES} onChange={(style) => onView({ style })} />
        <Select label="Format" value={view.format} options={FORMATS} onChange={(format) => onView({ format })} />
        <Select label="Length" value={view.depth} options={DEPTHS} onChange={(depth) => onView({ depth })} />
      </div>
      <Pane from={insights}>
        {(data) => <InsightList insights={shown(data, view.depth)} format={view.format} lang={nativeLang} onSeek={onSeek} />}
      </Pane>
    </>
  );
}

function InsightList({ insights, format, lang, onSeek }: {
  insights: Insights;
  format: Format;
  lang: Lang | null;
  onSeek: CompanionProps["onSeek"];
}) {
  return insights.groups.map((group, g) => {
    const points = group.points.map((point, i) => {
      const text = (
        <>
          <Rich spans={point.spans} lang={lang} /> <Time sec={point.start} onSeek={onSeek} />
        </>
      );
      if (format === "list") return <li key={i}>{text}</li>;
      if (format === "prose") return <span key={i}>{text} </span>;
      return (
        <div key={i}>
          <dt><Text lang={lang}>{point.question}</Text></dt>
          <dd>{text}</dd>
        </div>
      );
    });
    return (
      <section key={g}>
        <h3><Text lang={lang}>{group.heading}</Text></h3>
        {format === "list" && <ul className="pts">{points}</ul>}
        {format === "prose" && <p className="prose">{points}</p>}
        {format === "qa" && <dl className="qa">{points}</dl>}
      </section>
    );
  });
}

export function SummaryPane({ summary, nativeLang, onSeek }: CompanionProps) {
  return (
    <>
      <h2>Timestamped summary</h2>
      <Pane from={summary}>
        {(data) => (
          <>
            <p className="lead"><Text lang={nativeLang}>{data.tldr}</Text></p>
            <ol className="rows">
              {data.summary.map((row, i) => {
                const inside = (
                  <>
                    <span className={onSeek ? "t" : "t t-plain"}>{clock(row.start)}</span>
                    <span><Text lang={nativeLang}>{row.text}</Text></span>
                  </>
                );
                return (
                  <li key={i}>
                    {onSeek ? (
                      <button type="button" className="row" onClick={() => onSeek(row.start)}>{inside}</button>
                    ) : (
                      <div className="row">{inside}</div>
                    )}
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </Pane>
    </>
  );
}

const likes = new Intl.NumberFormat("en", { notation: "compact" });

export function CommentsPane({ comments, nativeLang }: CompanionProps) {
  return (
    <>
      <h2>Top comments</h2>
      <Pane from={comments}>
        {(data) => (
          <>
            {data.tldr && (
              <p className="lead"><span className="tldr">TLDR</span> <Text lang={nativeLang}>{data.tldr}</Text></p>
            )}
            <ul className="cmts">
              {data.comments.map((comment, i) => (
                <li key={i} className="cmt">
                  <span className="av" aria-hidden>
                    {comment.author.replace(/^@/, "").charAt(0).toUpperCase()}
                    {comment.avatar && (
                      <img src={comment.avatar} alt="" loading="lazy" onError={(e) => (e.currentTarget.hidden = true)} />
                    )}
                  </span>
                  <div>
                    <b>{comment.author}</b>
                    {comment.likes > 0 && (
                      <small className="num">
                        <ThumbsUp size={14} strokeWidth={1.75} aria-hidden />
                        <span className="vh">Likes: </span>
                        {likes.format(comment.likes)}
                      </small>
                    )}
                    <p><Text lang={nativeLang}>{comment.text}</Text></p>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </Pane>
    </>
  );
}

export function TranscriptPane({ view, onView, transcript, nativeLang, onSeek, currentSec }: CompanionProps) {
  const id = useId();
  return (
    <>
      <h2>Transcript</h2>
      {nativeLang && (
        <>
          <div className="seg" role="group" aria-label="Script">
            {SCRIPTS.map(({ value, label }) => (
              <button
                key={value}
                type="button"
                aria-pressed={view.script === value}
                onClick={() => onView({ script: value })}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="quiet hint">
            {view.script === "native" ? NATIVE_HINT[nativeLang] : SCRIPT_HINT[view.script]}
          </p>
        </>
      )}
      <div className="find">
        <Search size={16} strokeWidth={1.75} aria-hidden />
        <label className="vh" htmlFor={id}>Search the transcript</label>
        <input
          id={id}
          className="inp"
          type="search"
          placeholder="Search the transcript"
          autoComplete="off"
          value={view.find}
          onChange={(event) => onView({ find: event.target.value })}
        />
      </div>
      <Pane from={transcript}>
        {(data) => (
          <Lines {...data} find={view.find} lang={nativeLang} onSeek={onSeek} currentSec={currentSec} />
        )}
      </Pane>
    </>
  );
}

function Lines({ segments, lines, note, find, lang, onSeek, currentSec }: {
  segments: { start: number; end: number }[];
  lines: string[];
  note?: string;
  find: string;
  lang: Lang | null;
  onSeek: CompanionProps["onSeek"];
  currentSec: number;
}) {
  // Only the line boundaries matter here, not every player tick.
  const current = segments.findLastIndex((segment) => segment.start <= currentSec + 0.5);
  const rows = useMemo(() => lines.map((line, i) => ({ line, i })), [lines]);
  const visible = find.trim() ? rows.filter(({ line }) => matches(line, find).length) : rows;
  return (
    <>
      {note && <p className="quiet hint">{note}</p>}
      <p className="vh" role="status">
        {find.trim() ? `${visible.length} matching ${visible.length === 1 ? "paragraph" : "paragraphs"}` : ""}
      </p>
      {visible.length === 0 && (
        <p className="quiet">Nothing here says “{find.trim()}”. Try another word or script.</p>
      )}
      <div className="trs">
        {visible.map(({ line, i }) => (
          <p key={i} className="tr" aria-current={i === current && currentSec > 0 ? "true" : undefined}>
            <Time sec={segments[i]?.start ?? 0} onSeek={onSeek} />
            <Text lang={lang} find={find}>{line}</Text>
          </p>
        ))}
      </div>
    </>
  );
}
