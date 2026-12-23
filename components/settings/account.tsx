"use client";

import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { useSWRConfig } from "swr";
import { Button } from "@/components/ui/button";
import { Card, Field } from "@/components/ui/card";
import { Confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";

export function AccountSettings({ email }: { email: string }) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { busy, run } = useAction();

  const changePassword = (form: HTMLFormElement) =>
    run(async () => {
      await api("/auth/password", { method: "POST", json: Object.fromEntries(new FormData(form)) });
      form.reset();
      toast.success("Password changed. Other devices are signed out.");
    });
  const remove = () =>
    run(async () => {
      await api("/settings/account", { method: "DELETE" });
      router.replace("/");
      await mutate(() => true, undefined, { revalidate: false });
    });

  return (
    <Card>
      <h2 className="font-semibold">Account</h2>
      <p className="mt-1 text-sm text-muted-foreground">Signed in as {email}</p>
      <form
        className="mt-4 space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void changePassword(event.currentTarget);
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Current password" htmlFor="current">
            <Input id="current" name="current" type="password" autoComplete="current-password" required />
          </Field>
          <Field label="New password" htmlFor="new-password" hint="At least 10 characters.">
            <Input id="new-password" name="password" type="password" autoComplete="new-password" minLength={10} required />
          </Field>
        </div>
        <Button type="submit" variant="outline" disabled={busy}>
          Change password
        </Button>
      </form>
      <div className="mt-6 border-t pt-5">
        <Confirm
          trigger={
            <Button variant="ghost" className="-ml-3 text-destructive" disabled={busy}>
              Delete account
            </Button>
          }
          title="Delete your account?"
          text="Every campaign, lead, email and your mailbox password are deleted for good. Running campaigns stop. This cannot be undone."
          action="Delete everything"
          onConfirm={remove}
        />
      </div>
    </Card>
  );
}
