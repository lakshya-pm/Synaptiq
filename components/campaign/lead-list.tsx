"use client";

import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { FITS, leadStatus } from "@/components/campaign/labels";
import { Chip } from "@/components/ui/chip";
import type { CampaignDetail, CampaignLead } from "@/lib/types";
import { cn } from "@/lib/utils";

const FILTERS: { name: string; test: (lead: CampaignLead) => boolean }[] = [
  { name: "Everyone", test: () => true },
  { name: "Replied", test: (lead) => lead.outcome !== "" },
  { name: "Left out", test: (lead) => lead.status === "skipped" },
  { name: "Problems", test: (lead) => lead.status === "failed" },
];

export function LeadList({ campaign, onOpen }: { campaign: CampaignDetail; onOpen: (id: number) => void }) {
  const [filter, setFilter] = useState("Everyone");
  const shown = FILTERS.map((f) => ({ ...f, leads: campaign.leads.filter(f.test) })).filter(
    (f) => f.name === "Everyone" || f.leads.length > 0,
  );
  const current = shown.find((f) => f.name === filter) ?? shown[0];
  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        <h2 className="mr-auto font-semibold">Leads</h2>
        {shown.length > 1 &&
          shown.map((f) => (
            <button
              key={f.name}
              aria-pressed={f === current}
              onClick={() => setFilter(f.name)}
              className={cn(
                "rounded-full px-3 py-1 text-xs font-medium text-muted-foreground hover:bg-secondary",
                f === current && "bg-foreground text-white hover:bg-foreground",
              )}
            >
              {f.name} {f.leads.length}
            </button>
          ))}
      </div>
      <ul className="divide-y overflow-hidden rounded-xl border bg-card">
        {current.leads.map((lead) => (
          <Row key={lead.id} lead={lead} emails={campaign.plan?.length ?? 0} onOpen={onOpen} />
        ))}
      </ul>
    </section>
  );
}

function Row({ lead, emails, onOpen }: { lead: CampaignLead; emails: number; onOpen: (id: number) => void }) {
  const status = leadStatus(lead, emails);
  const role = [lead.title, lead.company].filter(Boolean).join(", ") || lead.email;
  // The verdict matters while deciding; afterwards what happened matters more
  const note = lead.status === "skipped" || lead.status === "failed" ? lead.note || lead.fit_reason : lead.fit_reason;
  return (
    <li>
      <button onClick={() => onOpen(lead.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-accent/40 sm:px-5">
        <span className="min-w-0 flex-1">
          <span className={cn("block truncate font-medium", lead.status === "skipped" && "text-muted-foreground")}>{lead.name}</span>
          <span className="block truncate text-sm text-muted-foreground">{role}</span>
          {note && <span className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">{note}</span>}
        </span>
        {lead.fit && lead.fit_reason && (
          <Chip tone={FITS[lead.fit].tone} className="hidden sm:inline-flex">
            {FITS[lead.fit].text}
          </Chip>
        )}
        <Chip tone={status.tone}>{status.text}</Chip>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground" />
      </button>
    </li>
  );
}
