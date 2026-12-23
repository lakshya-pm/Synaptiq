"use client";

import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Sheet } from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { useMe } from "@/lib/hooks";
import type { CampaignDetail, Step } from "@/lib/types";
import { choices, describe, END, exits, relink, remove } from "@/lib/workflow";

type Props = {
  step: Step;
  steps: Step[];
  campaign: CampaignDetail;
  /** Only given when the workflow can be changed. */
  onChange?: (steps: Step[]) => void;
  onClose: () => void;
};

const TITLES = { email: "Email", wait: "Wait", check: "Question", person: "Hand to a person" };
const QUESTIONS: [NonNullable<Step["check"]>, string][] = [
  ["opened", "Did they open the last email?"],
  ["good_fit", "Are they a very good fit?"],
  ["mentions", "Do their details mention certain words?"],
];
const HINTS: Record<NonNullable<Step["check"]>, string> = {
  opened: "Some mail programs hide this, so treat “no” as “probably not”. If open tracking is off in your settings, the answer is always no.",
  good_fit: "I decide this when I look at each person. The verdict is shown in the list of leads.",
  mentions: "I look at their job title, their company and the other columns of your file.",
};
const WAYS = { next: "What comes next", yes: "If yes", no: "If no", start: "" };

/** One step of the workflow. Changes go to the unsaved workflow on the page straight away. */
export function StepSheet({ step, steps, campaign, onChange, onClose }: Props) {
  const { data: me } = useMe();
  const set = (values: Partial<Step>) => onChange?.(steps.map((s) => (s.id === step.id ? { ...s, ...values } : s)));
  const take = (slot?: "yes" | "no") => {
    onChange?.(remove(steps, step.id, slot));
    onClose();
  };
  const here = campaign.leads.filter((lead) => lead.status === "active" && lead.at === step.id);
  const locked = !onChange;
  const ways = exits(step);
  // Without this step there would be nothing left
  const needed = steps[0].id === step.id && ways.every((way) => way.to === END);

  return (
    <Sheet title={TITLES[step.type]} description={describe(step)} onClose={onClose}>
      {here.length > 0 && (
        <p className="rounded-lg border bg-card p-4 text-sm">
          <span className="font-medium">Here now: </span>
          {here.slice(0, 12).map((lead) => lead.name).join(", ")}
          {here.length > 12 && ` and ${here.length - 12} more`}
        </p>
      )}
      <fieldset disabled={locked} className="space-y-5 rounded-lg border bg-card p-4">
        {(step.type === "email" || step.type === "person") && (
          <Field
            label={step.type === "email" ? "What should this email do?" : "What should happen now?"}
            htmlFor="purpose"
            hint={
              step.type === "email"
                ? me && !me.ai
                  ? "No AI is connected to this server, so the text comes from a template. You can edit it for each person in the list of leads."
                  : "I write it for each person from this. You can read every email in the list of leads."
                : "I stop writing to them and tell you that it is your turn."
            }
          >
            <Textarea
              id="purpose"
              rows={3}
              maxLength={300}
              value={step.purpose ?? ""}
              onChange={(event) => set({ purpose: event.target.value })}
            />
          </Field>
        )}
        {step.type === "wait" && (
          <Field label="Days" htmlFor="days">
            <Input
              id="days"
              type="number"
              min={1}
              max={60}
              className="w-28"
              value={(step.hours ?? 24) / 24}
              onChange={(event) => set({ hours: Math.min(60, Math.max(1, Math.round(event.target.valueAsNumber || 1))) * 24 })}
            />
          </Field>
        )}
        {step.type === "check" && (
          <>
            <Field label="What should I ask?" htmlFor="check" hint={HINTS[step.check ?? "good_fit"]}>
              <Select id="check" value={step.check} onChange={(event) => set({ check: event.target.value as Step["check"] })}>
                {QUESTIONS.map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </Select>
            </Field>
            {step.check === "mentions" && (
              <Field label="Words, separated by commas" htmlFor="words">
                <Input
                  id="words"
                  key={step.id}
                  placeholder="founder, owner, CEO"
                  defaultValue={step.words?.join(", ")}
                  onChange={(event) => set({ words: event.target.value.split(",").map((w) => w.trim()).filter(Boolean) })}
                />
              </Field>
            )}
          </>
        )}
        {ways.map((way) => (
          <Field key={way.slot} label={WAYS[way.slot]} htmlFor={way.slot}>
            <Select id={way.slot} value={way.to} onChange={(event) => onChange?.(relink(steps, way, event.target.value))}>
              {choices(steps, step.id).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.type === "email" ? `Email: ${describe(s)}` : describe(s)}
                </option>
              ))}
              <option value={END}>Finish</option>
            </Select>
          </Field>
        ))}
      </fieldset>
      {locked ? (
        <p className="text-sm text-muted-foreground">
          {campaign.status === "running" ? "Pause the campaign to change this step." : "This cannot be changed right now."}
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={onClose}>Done</Button>
          {!needed &&
            (step.type === "check" ? (
              <>
                <Button variant="ghost" onClick={() => take("yes")}>
                  <Trash2 /> Remove, keep “yes”
                </Button>
                <Button variant="ghost" onClick={() => take("no")}>
                  <Trash2 /> Remove, keep “no”
                </Button>
              </>
            ) : (
              <Button variant="ghost" onClick={() => take()}>
                <Trash2 /> Remove step
              </Button>
            ))}
        </div>
      )}
    </Sheet>
  );
}
