import { Tabs } from "@base-ui/react/tabs";
import { Captions, Copy, Gem, List, MessagesSquare, Share2, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Ask } from "./Ask";
import { CommentsPane, InsightsPane, SummaryPane, TranscriptPane } from "./panes";
import { tabText } from "./copy";
import type { CompanionProps, Tab } from "./types";
import { Popover, Tip } from "./ui";

const TAB_INFO: Record<Tab, { label: string; full: string; icon: typeof Gem }> = {
  insights: { label: "Insights", full: "Key insights", icon: Gem },
  summary: { label: "Summary", full: "Timestamped summary", icon: List },
  comments: { label: "Comments", full: "Top comments", icon: MessagesSquare },
  transcript: { label: "Transcript", full: "Full transcript", icon: Captions },
};

export function Companion(props: CompanionProps) {
  const { view, onView, notify, share } = props;
  const [tuning, setTuning] = useState(false);
  const text = tabText(props);

  async function copy() {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      notify("Copied");
    } catch {
      notify("Your browser blocked copying. Select the text instead.");
    }
  }

  async function shareLink() {
    try {
      if (navigator.share) await navigator.share(share);
      else {
        await navigator.clipboard.writeText(share.url);
        notify("Link copied");
      }
    } catch (error) {
      if ((error as Error).name !== "AbortError") notify("Your browser blocked sharing.");
    }
  }

  return (
    <section className="comp" aria-label="Video companion">
      <Tabs.Root
        className="comp-body"
        value={view.tab}
        onValueChange={(tab) => onView({ tab: tab as Tab })}
      >
        <div className="comp-bar">
          <Tabs.List className="comp-tabs" activateOnFocus aria-label="Video companion">
            {(Object.keys(TAB_INFO) as Tab[]).map((tab) => {
              const { label, full, icon: Icon } = TAB_INFO[tab];
              return (
                <Tip key={tab} text={full}>
                  <Tabs.Tab value={tab} className="comp-tab">
                    <Icon size={18} strokeWidth={1.75} aria-hidden />
                    {label}
                  </Tabs.Tab>
                </Tip>
              );
            })}
          </Tabs.List>
          <div className="comp-acts">
            <Tip text="Copy this tab">
              <button type="button" className="icbtn" aria-label="Copy this tab" disabled={!text} onClick={copy}>
                <Copy size={18} strokeWidth={1.75} aria-hidden />
              </button>
            </Tip>
            <Tip text="Share">
              <button type="button" className="icbtn" aria-label="Share" onClick={shareLink}>
                <Share2 size={18} strokeWidth={1.75} aria-hidden />
              </button>
            </Tip>
            <Popover
              title="Tune the insights"
              open={tuning}
              onOpenChange={setTuning}
              trigger={
                <button type="button" className="icbtn" aria-label="Tune the insights" title="Tune the insights">
                  <SlidersHorizontal size={18} strokeWidth={1.75} aria-hidden />
                </button>
              }
            >
              {props.tune(() => setTuning(false))}
            </Popover>
          </div>
        </div>
        <Tabs.Panel value="insights" className="pane"><InsightsPane {...props} /></Tabs.Panel>
        <Tabs.Panel value="summary" className="pane"><SummaryPane {...props} /></Tabs.Panel>
        <Tabs.Panel value="comments" className="pane"><CommentsPane {...props} /></Tabs.Panel>
        <Tabs.Panel value="transcript" className="pane"><TranscriptPane {...props} /></Tabs.Panel>
      </Tabs.Root>
      {props.ask && <Ask ask={props.ask} onSeek={props.onSeek} lang={props.nativeLang} />}
    </section>
  );
}
