"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";
import { OUTCOMES } from "@/components/campaign/labels";
import { MessageBubble } from "@/components/message-bubble";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Notice } from "@/components/ui/notice";
import { Textarea } from "@/components/ui/textarea";
import { api, load } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Conversation } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function InboxPage() {
  const { data, error, mutate } = useSWR<Conversation[]>("/inbox", load, { refreshInterval: 5_000 });
  const [open, setOpen] = useState<number | null>(null);
  if (!data) return error ? <Notice tone="bad">{error.message}</Notice> : <p className="text-sm text-muted-foreground">Loading…</p>;
  if (!data.length) {
    return (
      <div className="mx-auto max-w-md py-20 text-center">
        <h1 className="text-xl font-semibold">No replies yet</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          When someone answers, the conversation shows up here. The ones I am not sure about come first.
        </p>
        <Button asChild className="mt-6">
          <Link href="/campaigns">Go to campaigns</Link>
        </Button>
      </div>
    );
  }
  const current = data.find((c) => c.id === open);
  const beside = current ?? data[0]; // on a wide screen something is always open
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <section className={cn(current && "hidden lg:block")}>
        <h1 className="mb-3 text-xl font-semibold tracking-tight">Inbox</h1>
        <ul className="divide-y overflow-hidden rounded-xl border bg-card lg:max-h-[calc(100dvh-10rem)] lg:overflow-y-auto">
          {data.map((c) => (
            <li key={c.id}>
              <button
                onClick={() => setOpen(c.id)}
                aria-current={c.id === beside.id}
                className={cn("w-full space-y-1 px-4 py-3 text-left hover:bg-accent/40", c.id === beside.id && "lg:bg-accent")}
              >
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate font-medium">{c.name}</span>
                  <time className="shrink-0 text-xs text-muted-foreground" dateTime={c.at}>
                    {formatTime(c.at)}
                  </time>
                </span>
                <span className="block truncate text-sm text-muted-foreground">
                  {c.messages.findLast((m) => m.direction === "in")?.body}
                </span>
                <span className="flex gap-1.5 pt-0.5">
                  {c.needs_you && <Chip tone="warn">Needs you</Chip>}
                  {c.outcome && <Chip tone={OUTCOMES[c.outcome].tone}>{OUTCOMES[c.outcome].text}</Chip>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      {/* Once someone starts typing, a new reply elsewhere must not swap the conversation under their hands */}
      <div className={cn(!current && "hidden lg:block")} onFocusCapture={() => setOpen(beside.id)}>
        <button onClick={() => setOpen(null)} className="mb-3 flex items-center gap-1.5 text-sm font-medium text-primary lg:hidden">
          <ArrowLeft className="size-4" /> All conversations
        </button>
        <Thread key={beside.id} conversation={beside} onChange={() => mutate()} />
      </div>
    </div>
  );
}

function Thread({ conversation: c, onChange }: { conversation: Conversation; onChange: () => Promise<unknown> }) {
  const draft = c.messages.find((m) => m.kind === "reply" && m.direction === "out" && m.status === "draft");
  return (
    <section className="space-y-4">
      <header>
        <h2 className="text-xl font-semibold tracking-tight">{c.name}</h2>
        <p className="text-sm text-muted-foreground">
          {[c.company, c.email].filter(Boolean).join(" · ")} · from{" "}
          <Link href={`/campaigns/${c.campaign_id}`} className="underline underline-offset-4">
            {c.campaign}
          </Link>
          {c.simulated && " (practice run, made-up replies)"}
        </p>
      </header>
      {c.messages
        .filter((m) => m !== draft)
        .map((m) => (
          <MessageBubble key={m.id} msg={m} name={c.name} folded={m.kind === "sequence" && m.status === "sent"} />
        ))}
      {/* A new draft replaces the text box, so nobody sends an answer to an older message */}
      <Answer key={draft?.id ?? "own"} conversation={c} suggestion={draft?.body ?? ""} reason={draft?.reason ?? ""} onChange={onChange} />
    </section>
  );
}

type AnswerProps = { conversation: Conversation; suggestion: string; reason: string; onChange: () => Promise<unknown> };

function Answer({ conversation: c, suggestion, reason, onChange }: AnswerProps) {
  const [text, setText] = useState(suggestion);
  const { busy, run } = useAction();
  if (!c.can_answer) return <p className="text-sm text-muted-foreground">This person must not be emailed any more.</p>;

  const send = () =>
    run(async () => {
      await api(`/inbox/${c.id}/answer`, { method: "POST", json: { body: text } });
      setText("");
      toast.success(c.simulated ? "Answered in the practice run" : "Your answer is on its way");
      await onChange();
    });
  const dismiss = () =>
    run(async () => {
      await api(`/inbox/${c.id}/dismiss`, { method: "POST" });
      await onChange();
    });
  return (
    <form
      className={cn("space-y-3 rounded-xl border bg-card p-4", c.needs_you && "border-warn/40")}
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      <label htmlFor="answer" className="block text-sm font-medium">
        {c.needs_you ? "I need you on this one" : "Write an answer"}
      </label>
      {reason && <p className="text-sm text-muted-foreground">{reason}</p>}
      <Textarea id="answer" value={text} onChange={(event) => setText(event.target.value)} maxLength={10000} rows={6} required />
      <div className="flex gap-2">
        <Button type="submit" disabled={busy || !text.trim()}>
          Send answer
        </Button>
        {c.needs_you && (
          <Button type="button" variant="ghost" onClick={dismiss} disabled={busy}>
            No answer needed
          </Button>
        )}
      </div>
    </form>
  );
}
