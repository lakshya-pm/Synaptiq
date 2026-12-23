import type { Tone } from "@/components/ui/chip";
import { count } from "@/lib/format";
import type { Campaign, CampaignLead, Outcome } from "@/lib/types";

export function campaignStatus(c: Pick<Campaign, "status" | "simulated" | "stats">): { text: string; tone: Tone } {
  switch (c.status) {
    case "preparing":
      return { text: "Writing", tone: "blue" };
    case "review":
      return { text: "Waiting for your approval", tone: "warn" };
    case "running":
      return { text: c.simulated ? "Practice run" : "Running", tone: "good" };
    case "paused":
      return { text: "Paused", tone: "bad" };
    case "completed":
      return { text: c.simulated ? "Practice run finished" : "Finished", tone: "neutral" };
  }
}

export const OUTCOMES: Record<Exclude<Outcome, "">, { text: string; tone: Tone }> = {
  interested: { text: "Interested", tone: "good" },
  question: { text: "Asked a question", tone: "blue" },
  not_now: { text: "Not now", tone: "warn" },
  not_interested: { text: "Not interested", tone: "neutral" },
  wrong_person: { text: "Wrong person", tone: "neutral" },
  unsubscribe: { text: "Unsubscribed", tone: "neutral" },
  other: { text: "Replied", tone: "blue" },
};

export const FITS: Record<Exclude<CampaignLead["fit"], "">, { text: string; tone: Tone }> = {
  high: { text: "Good fit", tone: "good" },
  medium: { text: "Possible fit", tone: "blue" },
  low: { text: "Poor fit", tone: "warn" },
};

export function leadStatus(lead: CampaignLead): { text: string; tone: Tone } {
  if (lead.outcome) return OUTCOMES[lead.outcome];
  if (lead.writing) return { text: "Writing…", tone: "blue" };
  switch (lead.status) {
    case "preparing":
      return { text: "Writing…", tone: "blue" };
    case "ready":
      return { text: "Ready", tone: "blue" };
    case "skipped":
      return { text: "Left out", tone: "neutral" };
    case "active":
      return lead.emails ? { text: `${count(lead.emails, "email")} sent`, tone: "blue" } : { text: "Up next", tone: "neutral" };
    case "completed":
      return { text: "No reply", tone: "neutral" };
    case "handed":
      return { text: "Your turn", tone: "warn" };
    case "replied":
      return { text: "Replied", tone: "good" };
    case "stopped":
      return { text: "Stopped", tone: "neutral" };
    case "failed":
      return { text: "Problem", tone: "bad" };
  }
}
