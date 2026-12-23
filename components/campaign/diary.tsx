"use client";

import {
  Ban, CircleAlert, CircleCheck, CirclePause, CirclePlay, FileSpreadsheet, Hand, type LucideIcon, ListChecks, Mail,
  MessageSquare, PenLine, Reply, Search, Sparkles, Workflow,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { CampaignDetail, DiaryEntry } from "@/lib/types";
import { cn } from "@/lib/utils";

const ICONS: Record<string, [LucideIcon, string]> = {
  read: [FileSpreadsheet, "text-primary"],
  cleaned: [ListChecks, "text-primary"],
  planned: [Workflow, "text-primary"],
  changed: [Workflow, "text-primary"],
  researched: [Search, "text-primary"],
  written: [PenLine, "text-primary"],
  skipped: [Ban, "text-warn"],
  ready: [CircleCheck, "text-good"],
  approved: [CircleCheck, "text-good"],
  sent: [Mail, "text-primary"],
  reply: [MessageSquare, "text-good"],
  answered: [Reply, "text-primary"],
  needs_you: [Hand, "text-warn"],
  problem: [CircleAlert, "text-destructive"],
  paused: [CirclePause, "text-warn"],
  resumed: [CirclePlay, "text-good"],
  completed: [CircleCheck, "text-good"],
  asked: [MessageSquare, "text-muted-foreground"],
};

/** Follows the diary by asking only for what is new. */
function useDiary(campaign: CampaignDetail) {
  const seen = useRef<DiaryEntry[]>([]);
  const { data } = useSWR(
    `/campaigns/${campaign.id}/events`,
    async (path: string) => {
      const fresh = await api<DiaryEntry[]>(`${path}?after=${seen.current.at(-1)?.id ?? 0}`);
      const last = seen.current.at(-1)?.id ?? 0;
      const added = fresh.filter((entry) => entry.id > last);
      if (added.length) seen.current = [...seen.current, ...added];
      return seen.current;
    },
    { refreshInterval: campaign.status === "preparing" || campaign.status === "running" ? 1_500 : 10_000, dedupingInterval: 500 },
  );
  return data ?? [];
}

type Props = { campaign: CampaignDetail; onChange: () => Promise<unknown>; onOpenLead: (leadId: number) => void };

export function Diary({ campaign, onChange, onOpenLead }: Props) {
  const entries = useDiary(campaign);
  const list = useRef<HTMLOListElement>(null);
  const following = useRef(true);
  const newest = entries.at(-1)?.id;
  const working = campaign.status === "preparing" || campaign.status === "running";

  // Keep the newest entry in view, unless the reader has scrolled up to look at something
  useEffect(() => {
    const box = list.current;
    if (box && following.current) box.scrollTop = box.scrollHeight;
  }, [newest]);

  return (
    <aside className="flex h-[32rem] flex-col rounded-xl border bg-card lg:sticky lg:top-20 lg:h-[calc(100dvh-7rem)] lg:max-h-[46rem]">
      <h2 className="flex items-center gap-2 border-b px-5 py-3.5 font-semibold">
        <Sparkles className="size-4 text-primary" />
        What I am doing
        {working && (
          <span className="ml-auto flex items-center gap-1.5 text-xs font-medium text-good">
            <span className="size-1.5 animate-pulse rounded-full bg-good" /> Working
          </span>
        )}
      </h2>
      <ol
        ref={list}
        aria-label="Diary"
        className="flex-1 space-y-4 overflow-y-auto px-5 py-4"
        onScroll={({ currentTarget: box }) => {
          following.current = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
        }}
      >
        {entries.map((entry) => {
          const [Icon, color] = ICONS[entry.type] ?? [Sparkles, "text-primary"];
          return (
            <li key={entry.id} className="arrive flex gap-3 text-sm leading-relaxed">
              <Icon className={cn("mt-1 size-4 shrink-0", color)} />
              <div className="min-w-0">
                {entry.lead_id ? (
                  <button
                    className="text-left break-words hover:underline hover:underline-offset-4"
                    onClick={() => onOpenLead(entry.lead_id!)}
                  >
                    {entry.text}
                  </button>
                ) : (
                  <p className="break-words">{entry.text}</p>
                )}
                <time dateTime={entry.at} className="block text-xs text-muted-foreground">
                  {formatTime(entry.at)}
                </time>
              </div>
            </li>
          );
        })}
      </ol>
      {campaign.status === "review" && <Ask campaign={campaign} onChange={onChange} />}
    </aside>
  );
}

/** Ask for changes in plain words before approving. */
function Ask({ campaign, onChange }: { campaign: CampaignDetail; onChange: () => Promise<unknown> }) {
  const [text, setText] = useState("");
  const { busy, run } = useAction();
  const send = () =>
    run(async () => {
      await api(`/campaigns/${campaign.id}/instruct`, { method: "POST", json: { text } });
      setText("");
      await onChange();
    });
  return (
    <form
      className="space-y-2 border-t p-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (text.trim().length > 1 && !busy) void send();
      }}
    >
      <label htmlFor="ask" className="sr-only">
        Ask for a change
      </label>
      <textarea
        id="ask"
        rows={2}
        maxLength={1000}
        value={text}
        disabled={busy}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            event.currentTarget.form?.requestSubmit();
          }
        }}
        placeholder="Ask for a change: “make them shorter”, “leave out students”"
        className="w-full resize-none rounded-md border border-input px-3 py-2 text-base outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25 md:text-sm"
      />
      <Button type="submit" size="sm" className="w-full" disabled={busy || text.trim().length < 2}>
        {busy ? "Thinking…" : "Ask"}
      </Button>
    </form>
  );
}
