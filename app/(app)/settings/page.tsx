"use client";

import useSWR from "swr";
import { AccountSettings } from "@/components/settings/account";
import { MailboxSettings } from "@/components/settings/mailbox";
import { ProfileSettings } from "@/components/settings/profile";
import { Notice } from "@/components/ui/notice";
import { load } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import type { Settings } from "@/lib/types";

export default function SettingsPage() {
  const { data: me } = useMe();
  const { data, error, mutate } = useSWR<Settings>("/settings", load, { revalidateOnFocus: false });
  if (!data || !me) {
    return error ? <Notice tone="bad">{error.message}</Notice> : <p className="text-sm text-muted-foreground">Loading…</p>;
  }
  const saved = (next: Settings) => void mutate(next, { revalidate: false });
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <h1 className="text-xl font-semibold tracking-tight">Settings</h1>
      <MailboxSettings settings={data} demo={me.demo} onSaved={saved} />
      <ProfileSettings settings={data} onSaved={saved} />
      {!me.demo && <AccountSettings email={me.email} />}
    </div>
  );
}
