import { formatTime } from "@/lib/format";
import type { Message } from "@/lib/types";
import { cn } from "@/lib/utils";

function caption(msg: Message, name: string): string {
  if (msg.direction === "in") return name;
  if (msg.status === "failed") return "Not sent";
  if (msg.status === "approved" || msg.status === "sending") return "About to be sent";
  if (msg.status === "draft") return "Suggested answer, waiting for you";
  if (msg.kind === "sequence") return `Email ${msg.step + 1}${msg.open_count ? ", opened" : ""}`;
  return msg.source === "ai" ? "Answered by the agent" : "Your answer";
}

/** One email in a conversation. */
export function MessageBubble({ msg, name, folded }: { msg: Message; name: string; folded?: boolean }) {
  const incoming = msg.direction === "in";
  if (folded) {
    return (
      <details className="ml-6 rounded-lg border bg-card text-sm">
        <summary className="cursor-pointer px-4 py-2.5 text-muted-foreground">
          <span className="ml-1 font-medium text-foreground">{caption(msg, name)}:</span> {msg.subject}
        </summary>
        <p className="border-t p-4 leading-relaxed break-words whitespace-pre-line">{msg.body}</p>
      </details>
    );
  }
  return (
    <article className={cn("rounded-lg border bg-card p-4 text-sm", incoming ? "mr-6 border-good/30 bg-good-soft" : "ml-6")}>
      <header className="mb-2 flex justify-between gap-3 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">{caption(msg, name)}</span>
        <time dateTime={msg.sent_at ?? msg.created_at}>{formatTime(msg.sent_at ?? msg.created_at)}</time>
      </header>
      {!incoming && <p className="mb-1.5 font-medium break-words">{msg.subject}</p>}
      <p className="leading-relaxed break-words whitespace-pre-line">{msg.body}</p>
      {msg.error && <p className="mt-2 text-xs text-destructive">{msg.error}</p>}
    </article>
  );
}
