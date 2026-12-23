import type { Me } from "@/lib/types";

/** What still has to be set up before real emails can be sent. */
export function missingForLive(me: Me): string[] {
  const checks: [boolean, string][] = [
    [me.outbound, "sending to be switched on for this server"],
    [me.mailbox_connected, "your mailbox"],
    [me.postal_address, "your business's postal address, which every sales email must show"],
  ];
  return checks.filter(([done]) => !done).map(([, what]) => what);
}
