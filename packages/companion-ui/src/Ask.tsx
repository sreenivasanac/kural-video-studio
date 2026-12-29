import type { Ask as Answer, Lang } from "@lucid/shared-types";
import { ArrowUp, X } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { Text, Time } from "./text";
import { Tip } from "./ui";

/** Split "… because [12:34] …" so each citation becomes a button. Unknown stamps stay as text. */
export function cited(answer: Answer): (string | number)[] {
  const known = new Map(answer.citations.map((citation) => [citation.label, citation.sec]));
  return answer.answer
    .split(/\[((?:\d+:)?\d{1,2}:\d{2})\]/)
    .map((part, i) => (i % 2 ? (known.get(part) ?? `[${part}]`) : part))
    .filter((part) => part !== "");
}

export function Ask({ ask, onSeek, lang }: {
  ask: (question: string) => Promise<Answer>;
  onSeek: ((sec: number) => void) | null;
  lang: Lang | null;
}) {
  const id = useId();
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState<{ question: string; answer?: Answer; error?: string } | null>(null);
  const waiting = asked !== null && !asked.answer && !asked.error;

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (text.length < 2 || waiting) return;
    setAsked({ question: text });
    try {
      const answer = await ask(text);
      setAsked({ question: text, answer });
      setQuestion("");
    } catch (error) {
      setAsked({ question: text, error: (error as Error).message });
    }
  }

  return (
    <div className="ask">
      {asked && (
        <div className="answer" aria-live="polite">
          <div className="answer-head">
            <b>{asked.question}</b>
            <Tip text="Close" side="top">
              <button type="button" className="icbtn" aria-label="Close the answer" onClick={() => setAsked(null)}>
                <X size={16} aria-hidden />
              </button>
            </Tip>
          </div>
          {waiting && <p className="quiet">Reading the transcript…</p>}
          {asked.error && <p className="bad">{asked.error}</p>}
          {asked.answer && (
            <p>
              {cited(asked.answer).map((part, i) =>
                typeof part === "number" ? (
                  <Time key={i} sec={part} onSeek={onSeek} />
                ) : (
                  <Text key={i} lang={lang}>{part}</Text>
                ),
              )}
            </p>
          )}
        </div>
      )}
      <form onSubmit={submit}>
        <label className="vh" htmlFor={id}>Ask about this talk</label>
        <input
          id={id}
          className="inp"
          placeholder="Ask about this talk"
          maxLength={500}
          autoComplete="off"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <Tip text="Ask" side="top">
          <button className="btn btn-icon" aria-label="Ask" disabled={waiting || question.trim().length < 2}>
            <ArrowUp size={18} aria-hidden />
          </button>
        </Tip>
      </form>
    </div>
  );
}
