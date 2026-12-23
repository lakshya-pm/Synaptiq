export type Me = {
  name: string;
  email: string;
  demo: boolean;
  company_name: string;
  sender_name: string;
  mailbox_connected: boolean;
  mailbox_error: string;
  postal_address: boolean;
  ai: boolean;
  research: boolean;
  outbound: boolean;
  max_leads: number;
};

export type Stats = Record<
  | "leads" | "preparing" | "ready" | "skipped" | "active" | "handed" | "failed" | "contacted" | "sent" | "opened" | "replied"
  | "interested" | "unsubscribed" | "needs_you",
  number
>;

/** One step of the workflow. Which fields count depends on the type. "end" means the path stops there. */
export type Step = {
  id: string;
  type: "email" | "wait" | "check" | "person";
  purpose?: string;
  hours?: number;
  check?: "opened" | "good_fit" | "mentions";
  words?: string[];
  next?: string;
  yes?: string;
  no?: string;
};

export type Progress = {
  steps: Record<string, { been: number; here: number; sent: number; opened: number; replied: number }>;
  links: { from: string; to: string; count: number }[];
};

export type Campaign = {
  id: number;
  name: string;
  status: "preparing" | "review" | "running" | "paused" | "completed";
  pause_reason: string;
  simulated: boolean;
  brief: string;
  workflow: Step[] | null;
  /** The most one person can go through. */
  most: { emails: number; days: number } | null;
  auto_reply: boolean;
  autopilot: "" | "practice" | "live";
  created_at: string;
  stats: Stats;
};

export type Outcome =
  | "" | "interested" | "question" | "not_now" | "not_interested" | "wrong_person" | "unsubscribe" | "other";

export type CampaignLead = {
  id: number;
  lead_id: number;
  name: string;
  email: string;
  company: string;
  title: string;
  status: "preparing" | "ready" | "active" | "skipped" | "completed" | "handed" | "replied" | "stopped" | "failed";
  /** The workflow step they are at, or null before the start. */
  at: string | null;
  emails: number;
  writing: boolean;
  fit: "" | "high" | "medium" | "low";
  fit_reason: string;
  outcome: Outcome;
  note: string;
  next_at: string | null;
};

export type CampaignDetail = Campaign & { leads: CampaignLead[]; progress: Progress };

export type DiaryEntry = { id: number; type: string; text: string; lead_id: number | null; at: string };

export type Lead = {
  id: number;
  email: string;
  name: string;
  company: string;
  title: string;
  phone: string;
  notes: string;
  insight: string;
  insight_url: string;
  status: "active" | "unsubscribed" | "bounced";
};

export type Message = {
  id: number;
  direction: "in" | "out";
  kind: "sequence" | "reply";
  status: "draft" | "approved" | "sending" | "sent" | "failed" | "rejected" | "received";
  source: string;
  subject: string;
  body: string;
  reason: string;
  error: string;
  open_count: number;
  created_at: string;
  sent_at: string | null;
  warnings?: string[];
  /** For emails of the workflow: when it goes out, in words. */
  when?: string;
};

export type LeadWork = {
  id: number;
  status: CampaignLead["status"];
  fit: CampaignLead["fit"];
  fit_reason: string;
  note: string;
  outcome: Outcome;
  lead: Lead;
  messages: Message[];
};

export type Conversation = {
  id: number;
  name: string;
  company: string;
  email: string;
  campaign_id: number;
  campaign: string;
  simulated: boolean;
  outcome: Outcome;
  needs_you: boolean;
  can_answer: boolean;
  at: string;
  messages: Message[];
};

export type Settings = {
  sender_name: string;
  company_name: string;
  offer: string;
  postal_address: string;
  calendar_url: string;
  timezone: string;
  send_start_hour: number;
  send_end_hour: number;
  weekdays_only: boolean;
  daily_send_limit: number;
  track_opens: boolean;
  blocked_domains: string[];
  persona: { assertiveness: number; warmth: number; language: string; style: string };
  mailbox: {
    connected: boolean;
    email: string;
    smtp_host: string;
    reads_replies: boolean;
    checked_at: string | null;
    error: string;
  };
};
