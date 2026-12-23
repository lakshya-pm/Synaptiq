"use client";

import Link from "next/link";
import useSWR from "swr";
import { campaignStatus } from "@/components/campaign/labels";
import { UploadForm } from "@/components/campaign/upload-form";
import { Chip } from "@/components/ui/chip";
import { Notice } from "@/components/ui/notice";
import { load } from "@/lib/api";
import { count, formatDate } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { Campaign } from "@/lib/types";

export default function CampaignsPage() {
  const { data: me } = useMe();
  const { data: campaigns, error } = useSWR<Campaign[]>("/campaigns", load, { refreshInterval: 5_000 });
  return (
    <div className="mx-auto max-w-3xl space-y-10">
      {me && <UploadForm me={me} />}
      {error && !campaigns && <Notice tone="bad">{error.message}</Notice>}
      {campaigns && campaigns.length > 0 && (
        <section>
          <h2 className="mb-3 font-semibold">Your campaigns</h2>
          <ul className="divide-y rounded-xl border bg-card">
            {campaigns.map((c) => (
              <CampaignRow key={c.id} campaign={c} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function CampaignRow({ campaign: c }: { campaign: Campaign }) {
  const status = campaignStatus(c);
  const facts = [
    count(c.stats.leads, "lead"),
    c.stats.contacted > 0 && `${c.stats.contacted} contacted`,
    c.stats.replied > 0 && `${c.stats.replied} replied`,
    c.stats.interested > 0 && `${c.stats.interested} interested`,
  ].filter(Boolean);
  return (
    <li>
      <Link href={`/campaigns/${c.id}`} className="flex items-center gap-4 px-5 py-4 hover:bg-accent/40">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">{c.name}</p>
          <p className="mt-0.5 truncate text-sm text-muted-foreground">
            {facts.join(", ")} · {formatDate(c.created_at)}
          </p>
        </div>
        {c.stats.needs_you > 0 && <Chip tone="warn">{count(c.stats.needs_you, "reply", "replies")} for you</Chip>}
        <Chip tone={status.tone}>{status.text}</Chip>
      </Link>
    </li>
  );
}
