import type { Metadata } from "next";
import { Unsubscribe } from "@/components/unsubscribe";

export const metadata: Metadata = { title: "Unsubscribe", robots: { index: false }, referrer: "no-referrer" };

export default async function UnsubscribePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-xl border bg-card p-6 text-center">
        <Unsubscribe token={token} />
      </div>
    </main>
  );
}
