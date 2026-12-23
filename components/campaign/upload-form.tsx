"use client";

import { FileSpreadsheet, Upload, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, Field } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { Textarea } from "@/components/ui/textarea";
import { api, messageOf } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import type { Campaign, Me } from "@/lib/types";
import { cn } from "@/lib/utils";

const SAMPLE = {
  file: "sample-leads.xlsx",
  brief:
    "We make Brightdesk, a shared inbox that helps support teams answer customers twice as fast. " +
    "We want to talk to heads of support and founders at growing online businesses, and offer a 15 minute call. " +
    "Three emails, a few days apart.",
};

export function UploadForm({ me }: { me: Me }) {
  const router = useRouter();
  const { mutate } = useMe();
  const picker = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [brief, setBrief] = useState("");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const needsNames = !me.company_name || !me.sender_name;

  async function useSample() {
    setError("");
    try {
      const response = await fetch(`/${SAMPLE.file}`);
      if (!response.ok) throw new Error("The sample file could not be loaded. Please try again.");
      setFile(new File([await response.blob()], SAMPLE.file));
      setBrief(SAMPLE.brief);
    } catch (problem) {
      setError(messageOf(problem));
    }
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return setError("Add a spreadsheet first.");
    const form = new FormData(event.currentTarget);
    form.set("file", file);
    setBusy(true);
    setError("");
    try {
      const campaign = await api<Campaign>("/campaigns", { method: "POST", form });
      void mutate();
      router.push(`/campaigns/${campaign.id}`);
    } catch (problem) {
      setError(messageOf(problem));
      setBusy(false);
    }
  }

  return (
    <section>
      <h1 className="text-3xl font-semibold tracking-tight">Who should I write to?</h1>
      <p className="mt-2 max-w-xl text-muted-foreground">
        Give me a spreadsheet of leads and say what you offer. I will do the rest, and ask you once before anything is
        sent.
      </p>
      <Card className="mt-6">
        <form onSubmit={submit} className="space-y-5">
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setOver(false);
              setFile(event.dataTransfer.files[0] ?? null);
            }}
            className={cn(
              "rounded-lg border-2 border-dashed border-input px-4 py-8 text-center transition-colors",
              over && "border-primary bg-accent",
              file && "border-solid border-primary/30 bg-accent/50 py-5",
            )}
          >
            <input
              ref={picker}
              type="file"
              accept=".xlsx,.csv"
              aria-label="Spreadsheet of leads"
              className="sr-only"
              tabIndex={-1}
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                event.target.value = "";
              }}
            />
            {file ? (
              <div className="flex items-center gap-3 text-left">
                <FileSpreadsheet className="size-6 shrink-0 text-primary" />
                <span className="min-w-0 flex-1 truncate font-medium">{file.name}</span>
                <Button type="button" variant="ghost" size="icon-sm" onClick={() => setFile(null)} aria-label="Remove file">
                  <X />
                </Button>
              </div>
            ) : (
              <>
                <Upload className="mx-auto mb-3 size-6 text-primary" />
                <p className="font-medium">Drop your Excel or CSV file here</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  It needs a column with email addresses. Any other columns help me write. Up to {me.max_leads} leads.
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2">
                  <Button type="button" variant="outline" onClick={() => picker.current?.click()}>
                    Choose a file
                  </Button>
                  <Button type="button" variant="ghost" onClick={useSample} className="text-primary">
                    Use a sample file
                  </Button>
                </div>
              </>
            )}
          </div>
          <Field
            label="What do you offer, and what do you want from them?"
            htmlFor="brief"
            hint="Write it as you would tell a colleague. You can also say how many emails and how far apart."
          >
            <Textarea
              id="brief"
              name="brief"
              required
              minLength={10}
              maxLength={3000}
              rows={4}
              className="min-h-24"
              value={brief}
              onChange={(event) => setBrief(event.target.value)}
              placeholder="We help clinics fill cancelled appointments automatically. I want a short call with whoever runs the front desk."
            />
          </Field>
          {needsNames && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Your name" htmlFor="sender_name">
                <Input id="sender_name" name="sender_name" required maxLength={120} defaultValue={me.sender_name} />
              </Field>
              <Field label="Your company" htmlFor="company_name">
                <Input id="company_name" name="company_name" required maxLength={120} defaultValue={me.company_name} />
              </Field>
            </div>
          )}
          {error && <Notice tone="bad">{error}</Notice>}
          <Button type="submit" size="lg" disabled={busy} className="w-full sm:w-auto">
            {busy ? "Reading your file…" : "Start working"}
          </Button>
        </form>
      </Card>
    </section>
  );
}
