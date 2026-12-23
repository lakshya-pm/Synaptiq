"use client";

import { TriangleAlert } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";
import { FITS } from "@/components/campaign/labels";
import { MessageBubble } from "@/components/message-bubble";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { Sheet } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { api, load } from "@/lib/api";
import { waitLabel } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { CampaignDetail, CampaignLead, LeadWork, Message } from "@/lib/types";

type Props = { campaign: CampaignDetail; lead: CampaignLead; onClose: () => void; onChange: () => void };

const SOURCES: Record<string, string> = { ai: "Written by AI", template: "From a template", person: "Changed by you" };

export function LeadSheet({ campaign, lead, onClose, onChange }: Props) {
  // The row's own state is part of the key, so the panel reloads when the agent has done something
  const path = `/campaigns/${campaign.id}/leads/${lead.id}`;
  const { data: work, mutate } = useSWR<LeadWork>([path, lead.status, lead.step, lead.outcome], () => load<LeadWork>(path), {
    keepPreviousData: true,
    refreshInterval: campaign.status === "running" ? 3_000 : 0,
  });
  const { busy, run } = useAction();
  const move = (action: "include" | "exclude") =>
    run(async () => {
      await api(`${path}/${action}`, { method: "POST" });
      onChange();
    });
  const canInclude = campaign.status === "review" && lead.status === "skipped";
  const canExclude = lead.status === "ready" || lead.status === "active";

  return (
    <Sheet title={lead.name} description={[lead.title, lead.company, lead.email].filter(Boolean).join(" · ")} onClose={onClose}>
      {(lead.note || (lead.fit && lead.fit_reason) || canInclude || canExclude) && (
        <div className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm">
          <div className="flex-1 space-y-1.5">
            {lead.fit && lead.fit_reason && (
              <p>
                <Chip tone={FITS[lead.fit].tone}>{FITS[lead.fit].text}</Chip> <span className="ml-1">{lead.fit_reason}</span>
              </p>
            )}
            {lead.note && <p className="text-muted-foreground">{lead.note}</p>}
            {!lead.note && !lead.fit_reason && <p className="text-muted-foreground">Part of this campaign.</p>}
          </div>
          {canInclude && (
            <Button size="sm" onClick={() => move("include")} disabled={busy}>
              Include
            </Button>
          )}
          {canExclude && (
            <Button size="sm" variant="outline" onClick={() => move("exclude")} disabled={busy}>
              {lead.status === "active" ? "Stop emails" : "Leave out"}
            </Button>
          )}
        </div>
      )}
      {!work && <p className="py-10 text-center text-sm text-muted-foreground">Loading…</p>}
      {work && (work.lead.insight || work.lead.notes) && (
        <dl className="space-y-3 rounded-lg border bg-card p-4 text-sm">
          {work.lead.insight && (
            <div>
              <dt className="font-medium">What I found</dt>
              <dd className="mt-0.5 text-muted-foreground">
                {work.lead.insight}{" "}
                {/^https?:/.test(work.lead.insight_url) && (
                  <a href={work.lead.insight_url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                    Source
                  </a>
                )}
              </dd>
            </div>
          )}
          {work.lead.notes && (
            <div>
              <dt className="font-medium">From your spreadsheet</dt>
              <dd className="mt-0.5 whitespace-pre-line text-muted-foreground">{work.lead.notes}</dd>
            </div>
          )}
        </dl>
      )}
      {work && work.messages.length === 0 && (
        <p className="py-6 text-center text-sm text-muted-foreground">I have not written to {lead.name} yet.</p>
      )}
      {work?.messages.map((msg) =>
        msg.kind === "sequence" && msg.status !== "sent" ? (
          <Draft
            key={msg.id}
            msg={msg}
            when={waitLabel(campaign.plan?.[msg.step]?.wait_hours ?? 0, msg.step === 0)}
            onSaved={() => void mutate()}
          />
        ) : (
          <MessageBubble key={msg.id} msg={msg} name={lead.name} />
        ),
      )}
    </Sheet>
  );
}

/** An email that has not gone out yet. */
function Draft({ msg, when, onSaved }: { msg: Message; when: string; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const { busy, run } = useAction();
  const editable = msg.status === "draft" || msg.status === "approved";

  const save = (form: FormData) =>
    run(async () => {
      await api(`/messages/${msg.id}`, { method: "PUT", json: Object.fromEntries(form) });
      setEditing(false);
      onSaved();
    });

  return (
    <article className="rounded-lg border bg-card">
      <header className="flex items-center gap-2 border-b px-4 py-2.5 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">{when}</span>
        <span className="ml-auto">{msg.status === "rejected" ? "Will not be sent" : SOURCES[msg.source]}</span>
        {editable && !editing && (
          <Button variant="outline" size="xs" onClick={() => setEditing(true)}>
            Edit
          </Button>
        )}
      </header>
      {editing ? (
        <form
          className="space-y-3 p-4"
          onSubmit={(event) => {
            event.preventDefault();
            void save(new FormData(event.currentTarget));
          }}
        >
          <Field label="Subject" htmlFor={`subject-${msg.id}`}>
            <Input id={`subject-${msg.id}`} name="subject" defaultValue={msg.subject} required maxLength={300} />
          </Field>
          <Field label="Email" htmlFor={`body-${msg.id}`}>
            <Textarea id={`body-${msg.id}`} name="body" defaultValue={msg.body} required maxLength={10000} rows={10} />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={busy}>
              Save
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
          </div>
        </form>
      ) : (
        <div className="space-y-2 p-4 text-sm">
          <p className="font-medium">{msg.subject}</p>
          <p className="leading-relaxed whitespace-pre-line">{msg.body}</p>
          {msg.error && <Notice tone="bad">{msg.error}</Notice>}
          {msg.warnings?.map((warning) => (
            <p key={warning} className="flex items-start gap-1.5 text-xs text-warn">
              <TriangleAlert className="mt-0.5 size-3 shrink-0" />
              {warning}
            </p>
          ))}
        </div>
      )}
    </article>
  );
}
