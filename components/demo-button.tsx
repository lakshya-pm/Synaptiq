"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSWRConfig } from "swr";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { useAction } from "@/lib/hooks";

type Props = React.ComponentProps<typeof Button> & { label?: string };

/** Opens a throwaway account. Someone who is already signed in goes to their own campaigns instead. */
export function DemoButton({ label = "Try the demo", ...props }: Props) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { busy, run } = useAction();
  const [slow, setSlow] = useState(false);

  // Free hosting puts the backend to sleep. Wake it while the visitor is still reading.
  useEffect(() => {
    fetch("/api/health").catch(() => undefined);
  }, []);
  useEffect(() => {
    if (!busy) return;
    const timer = setTimeout(() => setSlow(true), 4_000);
    return () => clearTimeout(timer);
  }, [busy]);

  const start = () =>
    run(async () => {
      try {
        await api("/auth/me");
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 401) throw error;
        await api("/auth/demo", { method: "POST" });
        await mutate(() => true, undefined, { revalidate: false });
      }
      router.push("/campaigns");
    });
  return (
    <Button type="button" onClick={start} disabled={busy} {...props}>
      {busy ? (slow ? "Waking the server, up to a minute…" : "Opening…") : label}
    </Button>
  );
}
