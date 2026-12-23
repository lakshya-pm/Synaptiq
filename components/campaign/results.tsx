import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { count } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { CampaignDetail } from "@/lib/types";

type Props = { campaign: CampaignDetail; busy: boolean; onAgain: (live: boolean) => void };

export function Results({ campaign: c, busy, onAgain }: Props) {
  const { data: me } = useMe();
  const s = c.stats;
  const numbers = [
    { label: "People contacted", value: s.contacted },
    { label: "Emails sent", value: s.sent },
    { label: "Replied", value: s.replied },
    { label: "Interested", value: s.interested },
  ];
  return (
    <Card>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
        {numbers.map(({ label, value }) => (
          <div key={label} className="flex flex-col-reverse">
            <dt className="text-sm text-muted-foreground">{label}</dt>
            <dd className="text-3xl font-semibold tracking-tight tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {s.needs_you > 0 && (
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-warn-soft px-4 py-3 text-sm text-warn">
          <span>{count(s.needs_you, "reply is", "replies are")} waiting for you. I was not sure how to answer.</span>
          <Button asChild size="sm">
            <Link href="/inbox">Open inbox</Link>
          </Button>
        </div>
      )}
      {c.simulated && c.status === "completed" && (
        <div className="mt-5 flex flex-wrap items-center gap-2 border-t pt-5">
          <p className="mr-auto text-sm text-muted-foreground">
            That was a practice run. No real email was sent, and the replies were made up.
          </p>
          <Button variant="outline" onClick={() => onAgain(false)} disabled={busy}>
            Practice again
          </Button>
          {me?.demo ? (
            <Button asChild>
              <Link href="/signup">Create an account</Link>
            </Button>
          ) : (
            <Button onClick={() => onAgain(true)} disabled={busy}>
              Now do it for real
            </Button>
          )}
        </div>
      )}
    </Card>
  );
}
