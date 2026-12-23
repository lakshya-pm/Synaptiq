"use client";

import { Pause, Play, RotateCcw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Approval } from "@/components/campaign/approval";
import { Diary } from "@/components/campaign/diary";
import { campaignStatus } from "@/components/campaign/labels";
import { LeadList } from "@/components/campaign/lead-list";
import { LeadSheet } from "@/components/campaign/lead-sheet";
import { Results } from "@/components/campaign/results";
import { Workflow } from "@/components/campaign/workflow";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { Confirm } from "@/components/ui/confirm";
import { Notice } from "@/components/ui/notice";
import { api, load } from "@/lib/api";
import { count } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { CampaignDetail } from "@/lib/types";

/** While the agent works the page follows along. A real campaign takes days, so that one is checked less often. */
const pace = (c: CampaignDetail) =>
  c.status === "preparing" || c.stats.preparing > 0 || (c.status === "running" && c.simulated) ? 1_500 : 10_000;

export default function CampaignPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const path = `/campaigns/${id}`;
  const [refreshInterval, setRefreshInterval] = useState(1_500);
  const { data: campaign, error, mutate } = useSWR<CampaignDetail>(path, load, {
    refreshInterval,
    onSuccess: (latest) => setRefreshInterval(pace(latest)),
  });
  const { mutate: mutateAny } = useSWRConfig();
  const { busy, run } = useAction();
  const [open, setOpen] = useState<number | null>(null);
  const [wantsLive, setWantsLive] = useState(false);

  if (!campaign) {
    return error ? (
      <Notice tone="bad">
        {error.status === 404 ? "This campaign does not exist any more." : error.message}{" "}
        <Link href="/campaigns" className="font-medium underline underline-offset-4">
          All campaigns
        </Link>
      </Notice>
    ) : (
      <p className="py-20 text-center text-sm text-muted-foreground">Loading…</p>
    );
  }

  /** Everything on this page, and the list of campaigns, may have changed. */
  const refresh = () => mutateAny((key) => typeof key === "string" && key.startsWith("/campaigns"));
  const act = (action: string, json?: unknown) =>
    run(async () => {
      await api(`${path}/${action}`, { method: "POST", json });
      await refresh();
    });
  const startOver = (live: boolean) => {
    setWantsLive(live);
    void act("reset");
  };
  const remove = () =>
    run(async () => {
      await api(path, { method: "DELETE" });
      router.replace("/campaigns");
      await mutateAny("/campaigns");
    });

  const status = campaignStatus(campaign);
  const lead = campaign.leads.find((x) => x.id === open);
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <h1 className="min-w-0 text-2xl font-semibold tracking-tight break-words">{campaign.name}</h1>
        <Chip tone={status.tone}>{status.text}</Chip>
        <div className="ml-auto flex gap-2">
          {campaign.status === "running" && (
            <Button variant="outline" onClick={() => act("pause")} disabled={busy}>
              <Pause /> Pause
            </Button>
          )}
          {campaign.status === "paused" && (
            <Button onClick={() => act("resume")} disabled={busy || campaign.stats.preparing > 0}>
              <Play /> Resume
            </Button>
          )}
          {campaign.simulated && ["running", "paused"].includes(campaign.status) && (
            <Button variant="outline" onClick={() => startOver(false)} disabled={busy}>
              <RotateCcw /> Start over
            </Button>
          )}
          <Confirm
            trigger={
              <Button variant="ghost" size="icon" aria-label="Delete campaign" disabled={busy}>
                <Trash2 />
              </Button>
            }
            title="Delete this campaign?"
            text="Its emails, replies and diary are deleted for good. The leads stay in your list."
            action="Delete campaign"
            onConfirm={remove}
          />
        </div>
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-6">
          {campaign.status === "paused" && campaign.pause_reason && (
            <Notice tone="bad">I stopped because of a problem: {campaign.pause_reason}</Notice>
          )}
          {campaign.status === "paused" && campaign.stats.preparing > 0 && (
            <Notice>
              I am writing new emails for {count(campaign.stats.preparing, "lead")}. You can read them below and resume when
              I am done.
            </Notice>
          )}
          {campaign.status === "preparing" && <Preparing campaign={campaign} busy={busy} onAskFirst={() => act("ask-first")} />}
          {campaign.status === "review" && (
            <Approval
              key={String(wantsLive)}
              campaign={campaign}
              wantsLive={wantsLive}
              busy={busy}
              onApprove={(live, autoReply) => act("approve", { live, auto_reply: autoReply })}
            />
          )}
          {["running", "paused", "completed"].includes(campaign.status) && (
            <Results campaign={campaign} busy={busy} onAgain={startOver} />
          )}
          <Workflow campaign={campaign} busy={busy} onPause={() => act("pause")} onChange={refresh} />
          <LeadList campaign={campaign} onOpen={setOpen} />
        </div>
        <Diary campaign={campaign} onChange={refresh} onOpenLead={(leadId) => {
          const row = campaign.leads.find((x) => x.lead_id === leadId);
          if (row) setOpen(row.id);
        }} />
      </div>
      {lead && (
        <LeadSheet campaign={campaign} lead={lead} onClose={() => setOpen(null)} onChange={() => void mutate()} />
      )}
    </>
  );
}

type PreparingProps = { campaign: CampaignDetail; busy: boolean; onAskFirst: () => void };

function Preparing({ campaign, busy, onAskFirst }: PreparingProps) {
  const { leads, preparing } = campaign.stats;
  const done = leads - preparing;
  return (
    <Card aria-live="polite">
      <h2 className="font-semibold">
        {campaign.workflow ? `Working on lead ${Math.min(done + 1, leads)} of ${leads}` : "Designing the workflow"}
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        I look at who each person is, decide whether they fit, and write their emails. You can leave this page.{" "}
        {!campaign.autopilot && "Nothing is sent without your approval."}
      </p>
      <div
        role="progressbar"
        aria-label={`${count(done, "lead")} done of ${leads}`}
        aria-valuenow={done}
        aria-valuemax={leads}
        className="mt-4 h-2 overflow-hidden rounded-full bg-secondary"
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] duration-700"
          style={{ width: `${Math.max(3, (done / leads) * 100)}%` }}
        />
      </div>
      {campaign.autopilot && (
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t pt-4 text-sm">
          <p>
            <span className="font-medium">Autopilot is on.</span>{" "}
            {campaign.autopilot === "live" ? "I start sending as soon as this is done." : "The practice run starts right after this."}
          </p>
          <Button variant="outline" size="sm" onClick={onAskFirst} disabled={busy}>
            Ask me first instead
          </Button>
        </div>
      )}
    </Card>
  );
}
