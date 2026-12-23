"use client";

import { Pencil } from "lucide-react";
import { useState } from "react";
import { StepSheet } from "@/components/campaign/step-sheet";
import { WorkflowMap } from "@/components/campaign/workflow-map";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { CampaignDetail, Step } from "@/lib/types";
import { insert } from "@/lib/workflow";

type Props = { campaign: CampaignDetail; busy: boolean; onPause: () => void; onChange: () => Promise<unknown> };

/** What the agent does for every lead: shown while it happens, and changed right here. */
export function Workflow({ campaign, busy, onPause, onChange }: Props) {
  const [draft, setDraft] = useState<Step[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const saving = useAction();
  const editable = campaign.status === "review" || campaign.status === "paused";
  const changed = editable && draft !== null;
  const steps = (changed && draft) || campaign.workflow;
  if (!steps) return null;
  const step = steps.find((s) => s.id === open);

  const save = () =>
    saving.run(async () => {
      await api(`/campaigns/${campaign.id}/workflow`, { method: "PUT", json: { steps } });
      await onChange();
      setDraft(null);
    });

  const text = {
    preparing: "This is my plan for your file. You can change it when I have finished writing.",
    review: "This is my plan for your file. Open a step to change it, or add one with +. What you see is what runs.",
    running: "Everyone moves through this on their own. Pause to change it.",
    paused: "Open a step to change it, or add one with +. Everyone carries on from where they are.",
    completed: "This is how it went.",
  }[campaign.status];

  return (
    <Card aria-label="Workflow">
      <div className="mb-5 flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <h2 className="font-semibold">Workflow</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">{text} Whoever replies leaves it, and I take care of the answer.</p>
        </div>
        {campaign.status === "running" && (
          <Button variant="outline" size="sm" onClick={onPause} disabled={busy}>
            <Pencil /> Pause and edit
          </Button>
        )}
      </div>
      <WorkflowMap
        steps={steps}
        progress={campaign.progress}
        leads={campaign.leads.length}
        started={!["preparing", "review"].includes(campaign.status)}
        running={campaign.status === "running"}
        selected={open}
        onSelect={setOpen}
        onInsert={
          editable
            ? (link, type) => {
                const added = insert(steps, link, type);
                setDraft(added.steps);
                setOpen(added.id);
              }
            : undefined
        }
      />
      {changed && (
        <div className="sticky bottom-3 z-10 mt-5 flex flex-wrap items-center gap-2 rounded-lg border bg-card p-3 shadow-lg">
          <p className="mr-auto text-sm font-medium">You changed the workflow</p>
          <Button variant="ghost" size="sm" onClick={() => setDraft(null)} disabled={saving.busy}>
            Undo changes
          </Button>
          <Button size="sm" onClick={save} disabled={saving.busy}>
            Save workflow
          </Button>
        </div>
      )}
      {step && (
        <StepSheet
          step={step}
          steps={steps}
          campaign={campaign}
          onChange={editable ? setDraft : undefined}
          onClose={() => setOpen(null)}
        />
      )}
    </Card>
  );
}
