"use client";

import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, Field } from "@/components/ui/card";
import { Confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { api } from "@/lib/api";
import { useAction, useMe } from "@/lib/hooks";
import type { Settings } from "@/lib/types";

type Props = { settings: Settings; demo: boolean; onSaved: (settings: Settings) => void };

export function MailboxSettings({ settings, demo, onSaved }: Props) {
  const { mailbox } = settings;
  const { mutate: refreshMe } = useMe();
  const { busy, run } = useAction();
  const [provider, setProvider] = useState("gmail");
  const [changing, setChanging] = useState(false);

  const connect = (form: FormData) =>
    run(async () => {
      const values = Object.fromEntries(form);
      onSaved(
        await api<Settings>("/settings/mailbox", {
          method: "PUT",
          json: { ...values, smtp_port: Number(values.smtp_port ?? 587), imap_port: Number(values.imap_port ?? 993) },
        }),
      );
      setChanging(false);
      toast.success("Your mailbox is connected");
      void refreshMe();
    });
  const disconnect = () =>
    run(async () => {
      onSaved(await api<Settings>("/settings/mailbox", { method: "DELETE" }));
      void refreshMe();
    });

  return (
    <Card>
      <h2 className="font-semibold">Mailbox</h2>
      <p className="mt-1 text-sm text-muted-foreground">I send from your own address and read the replies to my emails there.</p>
      {demo ? (
        <Notice className="mt-4">
          The demo only simulates sending.{" "}
          <Link href="/signup" className="font-medium text-primary underline underline-offset-4">
            Create an account
          </Link>{" "}
          to connect a mailbox.
        </Notice>
      ) : mailbox.connected && !changing ? (
        <div className="mt-4 space-y-4">
          {mailbox.error && <Notice tone="bad">{mailbox.error}</Notice>}
          <p className="text-sm">
            Connected as <span className="font-medium">{mailbox.email}</span>.
            {!mailbox.reads_replies && " Replies are not read, because no IMAP server is set."}
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setChanging(true)}>
              Change
            </Button>
            <Confirm
              trigger={<Button variant="ghost">Disconnect</Button>}
              title="Disconnect your mailbox?"
              text="The stored password is deleted, and campaigns that are running are paused."
              action="Disconnect"
              onConfirm={disconnect}
            />
          </div>
        </div>
      ) : (
        <form
          className="mt-4 space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            void connect(new FormData(event.currentTarget));
          }}
        >
          <Field label="Email service" htmlFor="provider">
            <select
              id="provider"
              name="provider"
              value={provider}
              onChange={(event) => setProvider(event.target.value)}
              className="h-9 w-full rounded-md border border-input bg-card px-2 text-sm"
            >
              <option value="gmail">Gmail or Google Workspace</option>
              <option value="other">Another service (SMTP and IMAP)</option>
            </select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Email address" htmlFor="mail-email">
              <Input id="mail-email" name="email" type="email" required defaultValue={mailbox.email} />
            </Field>
            <Field
              label={provider === "gmail" ? "App password" : "Password"}
              htmlFor="mail-password"
              hint={
                provider === "gmail" ? (
                  <>
                    Not your normal password. Turn on 2-step verification, then{" "}
                    <a
                      href="https://myaccount.google.com/apppasswords"
                      target="_blank"
                      rel="noreferrer"
                      className="text-primary underline underline-offset-2"
                    >
                      create one here
                    </a>
                    .
                  </>
                ) : (
                  "Stored encrypted. Never shown again."
                )
              }
            >
              <Input id="mail-password" name="password" type="password" required autoComplete="off" />
            </Field>
          </div>
          {provider === "other" && (
            <>
              <Field label="User name (optional)" htmlFor="username" hint="Only if it differs from the email address.">
                <Input id="username" name="username" autoComplete="off" />
              </Field>
              <div className="grid grid-cols-[1fr_6rem] gap-4">
                <Field label="SMTP server" htmlFor="smtp_host">
                  <Input id="smtp_host" name="smtp_host" required placeholder="smtp.example.com" />
                </Field>
                <Field label="Port" htmlFor="smtp_port">
                  <Input id="smtp_port" name="smtp_port" type="number" min={1} max={65535} defaultValue={587} required />
                </Field>
                <Field label="IMAP server" htmlFor="imap_host" hint="Leave empty if I should not read replies.">
                  <Input id="imap_host" name="imap_host" placeholder="imap.example.com" />
                </Field>
                <Field label="Port" htmlFor="imap_port">
                  <Input id="imap_port" name="imap_port" type="number" min={1} max={65535} defaultValue={993} required />
                </Field>
              </div>
            </>
          )}
          <div className="flex gap-2">
            <Button type="submit" disabled={busy}>
              {busy ? "Signing in to check…" : "Connect mailbox"}
            </Button>
            {changing && (
              <Button type="button" variant="ghost" onClick={() => setChanging(false)}>
                Cancel
              </Button>
            )}
          </div>
        </form>
      )}
    </Card>
  );
}
