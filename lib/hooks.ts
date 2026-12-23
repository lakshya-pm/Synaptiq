"use client";

import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";
import { load, messageOf } from "@/lib/api";
import type { Me } from "@/lib/types";

export const useMe = () => useSWR<Me>("/auth/me", load, { shouldRetryOnError: false });

/** Run something the user asked for: one at a time, and say so if it fails. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  async function run<T>(job: () => Promise<T>): Promise<T | undefined> {
    setBusy(true);
    try {
      return await job();
    } catch (error) {
      toast.error(messageOf(error));
    } finally {
      setBusy(false);
    }
  }
  return { busy, run };
}
