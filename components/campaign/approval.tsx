"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Notice } from "@/components/ui/notice";
import { Switch } from "@/components/ui/switch";
import { count } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { CampaignDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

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

  const missing = me
    ? [
        !me.outbound && "sending to be switched on for this server",
        !me.mailbox_connected && "your mailbox",
        !me.postal_address && "your business's postal address, which every sales email must show",
      ].filter((x) => typeof x === "string")
    : [];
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
          checked={!live}
          onSelect={() => setLive(false)}
          title="Practice run"
          text="Nothing is sent. A day passes in seconds and made-up replies come in, so you see how it goes."
        />
        <Choice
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

type ChoiceProps = { checked: boolean; disabled?: boolean; onSelect: () => void; title: string; text: string };

function Choice({ checked, disabled, onSelect, title, text }: ChoiceProps) {
  return (
    <label
      className={cn(
        "flex cursor-pointer gap-3 rounded-lg border p-4 text-sm has-focus-visible:ring-2 has-focus-visible:ring-primary",
        checked && "border-primary bg-accent/60",
        disabled && "cursor-not-allowed opacity-60",
      )}
    >
      <input type="radio" name="mode" checked={checked} disabled={disabled} onChange={onSelect} className="mt-0.5 accent-primary" />
      <span>
        <span className="font-medium">{title}</span>
        <span className="mt-0.5 block text-muted-foreground">{text}</span>
      </span>
    </label>
  );
}
