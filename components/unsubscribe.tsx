"use client";

import useSWR from "swr";
import { Button } from "@/components/ui/button";
import { api, load } from "@/lib/api";
import { useAction } from "@/lib/hooks";

type Info = { email: string; company: string; done: boolean };

/** Asks before unsubscribing, because mail scanners open every link in an email. */
export function Unsubscribe({ token }: { token: string }) {
  const path = `/public/unsubscribe/${encodeURIComponent(token)}`;
  const { data, error, mutate } = useSWR<Info>(path, load, { revalidateOnFocus: false });
  const { busy, run } = useAction();
  if (error) return <p>{error.message}</p>;
  if (!data) return <p className="text-muted-foreground">Loading…</p>;
  const sender = data.company || "this sender";
  if (data.done) {
    return (
      <>
        <h1 className="text-lg font-semibold">You are unsubscribed</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {data.email} will not get any more emails from {sender}.
        </p>
      </>
    );
  }
  const confirm = () =>
    run(async () => {
      await api(path, { method: "POST" });
      await mutate({ ...data, done: true }, { revalidate: false });
    });
  return (
    <>
      <h1 className="text-lg font-semibold">Stop emails from {sender}?</h1>
      <p className="mt-2 text-sm text-muted-foreground">They will no longer write to {data.email}.</p>
      <Button className="mt-5 w-full" size="lg" onClick={confirm} disabled={busy}>
        Unsubscribe
      </Button>
    </>
  );
}
