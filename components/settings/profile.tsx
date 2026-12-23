"use client";

import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, Field } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api";
import { useAction, useMe } from "@/lib/hooks";
import type { Settings } from "@/lib/types";

const LEVELS = {
  assertiveness: [
    [15, "Gentle"],
    [40, "Balanced"],
    [80, "Direct"],
  ],
  warmth: [
    [20, "Formal"],
    [60, "Friendly"],
    [90, "Very warm"],
  ],
} as const;

const nearest = (levels: readonly (readonly [number, string])[], value: number) =>
  levels.reduce((best, level) => (Math.abs(level[0] - value) < Math.abs(best[0] - value) ? level : best))[0];

const selectStyle = "h-9 w-full rounded-md border border-input bg-card px-2 text-sm";

function zones(current: string): string[] {
  const all = Intl.supportedValuesOf("timeZone");
  return all.includes(current) ? all : [current, ...all];
}

export function ProfileSettings({ settings: s, onSaved }: { settings: Settings; onSaved: (settings: Settings) => void }) {
  const { mutate: refreshMe } = useMe();
  const { busy, run } = useAction();

  const save = (form: FormData) =>
    run(async () => {
      const text = (name: string) => String(form.get(name) ?? "").trim();
      const number = (name: string) => Number(form.get(name));
      const json = {
        sender_name: text("sender_name"),
        company_name: text("company_name"),
        offer: text("offer"),
        postal_address: text("postal_address"),
        calendar_url: text("calendar_url"),
        timezone: text("timezone"),
        send_start_hour: number("send_start_hour"),
        send_end_hour: number("send_end_hour"),
        weekdays_only: form.has("weekdays_only"),
        daily_send_limit: number("daily_send_limit"),
        track_opens: form.has("track_opens"),
        blocked_domains: text("blocked_domains").split(/[\s,;]+/).filter(Boolean),
        persona: {
          assertiveness: number("assertiveness"),
          warmth: number("warmth"),
          language: text("language"),
          style: text("style"),
        },
      };
      onSaved(await api<Settings>("/settings", { method: "PUT", json }));
      toast.success("Settings saved");
      void refreshMe();
    });

  return (
    <form
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault();
        void save(new FormData(event.currentTarget));
      }}
    >
      <Card className="space-y-4">
        <h2 className="font-semibold">You and your business</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Your name" htmlFor="sender_name">
            <Input id="sender_name" name="sender_name" defaultValue={s.sender_name} maxLength={120} required />
          </Field>
          <Field label="Company" htmlFor="company_name">
            <Input id="company_name" name="company_name" defaultValue={s.company_name} maxLength={120} required />
          </Field>
        </div>
        <Field
          label="What I should know about your offer"
          htmlFor="offer"
          hint="Prices, how it works, common questions. I only answer replies with what is written here or in the campaign."
        >
          <Textarea id="offer" name="offer" defaultValue={s.offer} maxLength={3000} rows={4} />
        </Field>
        <Field label="Link to book a call" htmlFor="calendar_url" hint="I share it when someone is interested.">
          <Input id="calendar_url" name="calendar_url" defaultValue={s.calendar_url} maxLength={300} placeholder="https://cal.com/you" />
        </Field>
        <Field
          label="Postal address"
          htmlFor="postal_address"
          hint="Shown at the bottom of every sales email, next to the unsubscribe link. Many countries require it."
        >
          <Input id="postal_address" name="postal_address" defaultValue={s.postal_address} maxLength={300} />
        </Field>
      </Card>

      <Card className="space-y-4">
        <h2 className="font-semibold">When I may send</h2>
        <Field label="Time zone" htmlFor="timezone">
          <select id="timezone" name="timezone" defaultValue={s.timezone} className={selectStyle}>
            {zones(s.timezone).map((zone) => (
              <option key={zone}>{zone}</option>
            ))}
          </select>
        </Field>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="From" htmlFor="send_start_hour">
            <Hours id="send_start_hour" first={0} value={s.send_start_hour} />
          </Field>
          <Field label="Until" htmlFor="send_end_hour">
            <Hours id="send_end_hour" first={1} value={s.send_end_hour} />
          </Field>
          <Field label="Emails per day" htmlFor="daily_send_limit">
            <Input id="daily_send_limit" name="daily_send_limit" type="number" min={1} max={300} defaultValue={s.daily_send_limit} required />
          </Field>
        </div>
        <p className="text-xs leading-relaxed text-muted-foreground">
          New addresses that suddenly send a lot end up in spam. Start low, and raise the number over a few weeks.
        </p>
        <Check name="weekdays_only" label="Monday to Friday only" checked={s.weekdays_only} />
        <Check name="track_opens" label="Count opens with an invisible picture" checked={s.track_opens} />
        <Field label="Never write to these companies" htmlFor="blocked_domains" hint="Web domains, separated by commas or new lines.">
          <Textarea id="blocked_domains" name="blocked_domains" defaultValue={s.blocked_domains.join(", ")} placeholder="competitor.com, client.in" className="min-h-16" />
        </Field>
      </Card>

      <Card className="space-y-4">
        <h2 className="font-semibold">How I write</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          {(["assertiveness", "warmth"] as const).map((name) => (
            <Field key={name} label={name === "warmth" ? "Tone" : "Approach"} htmlFor={name}>
              <select id={name} name={name} defaultValue={nearest(LEVELS[name], s.persona[name])} className={selectStyle}>
                {LEVELS[name].map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
          ))}
          <Field label="Language" htmlFor="language">
            <Input id="language" name="language" defaultValue={s.persona.language} maxLength={40} required />
          </Field>
        </div>
        <Field label="Anything else about your style (optional)" htmlFor="style">
          <Textarea id="style" name="style" defaultValue={s.persona.style} maxLength={1000} placeholder="Short sentences. British spelling. Never use exclamation marks." />
        </Field>
      </Card>
      <Button type="submit" size="lg" disabled={busy}>
        {busy ? "Saving…" : "Save settings"}
      </Button>
    </form>
  );
}

function Hours({ id, first, value }: { id: string; first: number; value: number }) {
  return (
    <select id={id} name={id} defaultValue={value} className={selectStyle}>
      {Array.from({ length: 24 }, (_, i) => i + first).map((hour) => (
        <option key={hour} value={hour}>
          {String(hour).padStart(2, "0")}:00
        </option>
      ))}
    </select>
  );
}

function Check({ name, label, checked }: { name: string; label: string; checked: boolean }) {
  return (
    <label className="flex items-center gap-2.5 text-sm">
      <input type="checkbox" name={name} defaultChecked={checked} className="size-4 accent-primary" />
      {label}
    </label>
  );
}
