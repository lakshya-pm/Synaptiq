"use client";

import { Inbox, LogOut, Send, Settings, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { api, ApiError, load } from "@/lib/api";
import { useAction, useMe } from "@/lib/hooks";
import type { Campaign } from "@/lib/types";
import { cn } from "@/lib/utils";

const PAGES = [
  { href: "/campaigns", label: "Campaigns", icon: Send },
  { href: "/inbox", label: "Inbox", icon: Inbox },
  { href: "/leads", label: "Leads", icon: Users },
  { href: "/settings", label: "Settings", icon: Settings },
];

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { data: me, error, mutate } = useMe();
  const pathname = usePathname();
  const router = useRouter();
  const signedOut = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (signedOut) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [signedOut, pathname, router]);

  if (!me) {
    return (
      <main className="mx-auto max-w-md px-4 py-24 text-center text-sm text-muted-foreground">
        {error && !signedOut ? (
          <Notice tone="bad">
            {error.message}{" "}
            <button className="font-medium underline underline-offset-4" onClick={() => mutate()}>
              Try again
            </button>
          </Notice>
        ) : (
          "Loading…"
        )}
      </main>
    );
  }
  return (
    <div className="min-h-dvh">
      <Header demo={me.demo} />
      {me.mailbox_error && (
        <div className="mx-auto max-w-6xl px-4 pt-4 sm:px-6">
          <Notice tone="bad">
            There is a problem with your mailbox: {me.mailbox_error}{" "}
            <Link href="/settings" className="font-medium underline underline-offset-4">
              Open settings
            </Link>
          </Notice>
        </div>
      )}
      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6 sm:py-8">{children}</main>
    </div>
  );
}

function Header({ demo }: { demo: boolean }) {
  const pathname = usePathname();
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { run } = useAction();
  const { data: campaigns } = useSWR<Campaign[]>("/campaigns", load, { refreshInterval: 15_000 });
  const waiting = campaigns?.reduce((sum, c) => sum + c.stats.needs_you, 0) ?? 0;

  const signOut = () =>
    run(async () => {
      await api("/auth/logout", { method: "POST" });
      router.replace("/");
      await mutate(() => true, undefined, { revalidate: false });
    });

  return (
    <header className="sticky top-0 z-30 border-b bg-card">
      {demo && (
        <p className="bg-foreground px-4 py-1.5 text-center text-xs text-white">
          This is a demo. No real email is sent, and it is deleted after a day.{" "}
          <Link href="/signup" className="font-medium underline underline-offset-2">
            Create an account
          </Link>
        </p>
      )}
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:gap-8 sm:px-6">
        <Logo href="/campaigns" className="text-lg" />
        <nav aria-label="Main" className="flex flex-1 items-center gap-1">
          {PAGES.map(({ href, label, icon: Icon }) => {
            const here = pathname.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={here ? "page" : undefined}
                aria-label={label}
                className={cn(
                  "relative flex items-center gap-2 rounded-md p-2 text-sm font-medium text-muted-foreground hover:bg-secondary sm:px-3",
                  here && "bg-accent text-primary hover:bg-accent",
                )}
              >
                <Icon className="size-4" />
                <span className="hidden md:inline">{label}</span>
                {href === "/inbox" && waiting > 0 && (
                  <span className="rounded-full bg-warn px-1.5 text-xs leading-5 text-white">
                    {waiting}
                    <span className="sr-only"> waiting for you</span>
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
        <Button variant="ghost" size="sm" onClick={signOut} aria-label="Sign out">
          <LogOut />
          <span className="hidden sm:inline">Sign out</span>
        </Button>
      </div>
    </header>
  );
}
