import type { Insights } from "@lucid/shared-types";
import { clock, plain } from "./text";
import type { CompanionProps, Depth, Format } from "./types";

/** Concise keeps the first point of every group. */
export function shown(insights: Insights, depth: Depth): Insights {
  if (depth === "detailed") return insights;
  return { groups: insights.groups.map((group) => ({ ...group, points: group.points.slice(0, 1) })) };
}

function insightsText(insights: Insights, format: Format): string {
  return insights.groups
    .map(({ heading, points }) => {
      const lines = points.map((point) => {
        const text = `${plain(point.spans)} (${clock(point.start)})`;
        if (format === "qa") return `Q: ${point.question}\nA: ${text}`;
        return format === "list" ? `- ${text}` : text;
      });
      return `${heading}\n${lines.join(format === "prose" ? " " : "\n")}`;
    })
    .join("\n\n");
}

/** The current tab as plain text, exactly as filtered on screen. Null when there is nothing to copy. */
export function tabText(props: CompanionProps): string | null {
  const { view, insights, summary, comments, transcript } = props;
  if (view.tab === "insights" && insights.state === "ready") {
    return insightsText(shown(insights.data, view.depth), view.format);
  }
  if (view.tab === "summary" && summary.state === "ready") {
    const rows = summary.data.summary.map((row) => `${clock(row.start)} ${row.text}`);
    return [summary.data.tldr, "", ...rows].join("\n");
  }
  if (view.tab === "comments" && comments.state === "ready") {
    const rows = comments.data.comments.map((c) => `${c.author}: ${c.text}`);
    return [...(comments.data.tldr ? [`TLDR ${comments.data.tldr}`, ""] : []), ...rows].join("\n");
  }
  if (view.tab === "transcript" && transcript.state === "ready") {
    const { segments, lines } = transcript.data;
    return lines.map((line, i) => `${clock(segments[i]?.start ?? 0)} ${line}`).join("\n");
  }
  return null;
}
