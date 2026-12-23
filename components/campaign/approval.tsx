"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Choice } from "@/components/ui/choice";
import { Notice } from "@/components/ui/notice";
import { Switch } from "@/components/ui/switch";
import { count } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import { missingForLive } from "@/lib/live";
import type { CampaignDetail } from "@/lib/types";

type Props = {
  campaign: CampaignDetail;
  wantsLive: boolean;
  busy: boolean;
  onApprove: (live: boolean, autoReply: boolean) => void;
};

/** The one decision a person has to make. */
export function Approval({ campaign, wantsLive, busy, onApprove }: Props) {
  const { data: me } = useMe();
  const [live, setLive] = useState(wantsLive && !me?.demo);
  const [autoReply, setAutoReply] = useState(campaign.auto_reply);
  const { ready, skipped } = campaign.stats;
  const emails = campaign.plan?.length ?? 0;
  const days = Math.round((campaign.plan ?? []).reduce((sum, p) => sum + p.wait_hours, 0) / 24);

  const missing = me ? missingForLive(me) : [];
  const blocked = live && missing.length > 0;

  return (
    <Card className="border-primary/40 shadow-sm">
      <h2 className="text-lg font-semibold">
        {ready ? `Ready to write to ${count(ready, "person", "people")}` : "Nobody is left to write to"}
      </h2>
      <p className="mt-1 text-sm leading-relaxed text-muted-foreground">
        Each gets up to {count(emails, "email")}
        {days > 0 && ` over ${count(days, "day")}`}, and the emails stop as soon as they reply.
        {skipped > 0 && ` I left out ${count(skipped, "person", "people")}. You can put them back below.`} Open anyone in the
        list to read or change what I wrote.
      </p>

      <fieldset className="mt-5 grid gap-3 sm:grid-cols-2">
        <legend className="sr-only">How to run it</legend>
        <Choice
          name="mode"
          checked={!live}
          onSelect={() => setLive(false)}
          title="Practice run"
          text="Nothing is sent. A day passes in seconds and made-up replies come in, so you see how it goes."
        />
        <Choice
          name="mode"
          checked={live}
          disabled={me?.demo}
          onSelect={() => setLive(true)}
          title="Send for real"
          text={me?.demo ? "Not in the demo. It needs an account of your own." : "From your own mailbox, during your working hours."}
        />
      </fieldset>

      <label className="mt-5 flex items-start gap-3 text-sm">
        <Switch checked={autoReply} onCheckedChange={setAutoReply} className="mt-0.5" />
        <span>
          <span className="font-medium">Answer replies for me when you are sure</span>
          <span className="mt-0.5 block text-muted-foreground">
            Anything I am not sure about, such as prices you never told me, waits for you in the inbox.
          </span>
        </span>
      </label>

      {blocked && (
        <Notice tone="warn" className="mt-5">
          To send for real I still need {missing.join(" and ")}.{" "}
          <Link href="/settings" className="font-medium underline underline-offset-4">
            Open settings
          </Link>
        </Notice>
      )}
      <Button size="lg" className="mt-5 w-full sm:w-auto" disabled={busy || !ready || blocked} onClick={() => onApprove(live, autoReply)}>
        {live ? "Approve and send" : "Start the practice run"}
      </Button>
    </Card>
  );
}
