import type { Metadata } from "next";
import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

// The address holds a secret, so it must not be passed on to other sites
export const metadata: Metadata = { title: "Choose a new password", referrer: "no-referrer" };

export default async function ResetPasswordPage({ searchParams }: { searchParams: Promise<{ token?: string }> }) {
  const { token } = await searchParams;
  return (
    <AuthForm
      title="Choose a new password"
      button="Save password"
      path="/auth/reset"
      extra={{ token: String(token ?? "") }}
      done="Your password is changed. You can sign in with it now."
      fields={[
        {
          name: "password",
          label: "New password",
          type: "password",
          autoComplete: "new-password",
          minLength: 10,
          hint: "At least 10 characters. You will be signed out on every device.",
        },
      ]}
    >
      <Link href="/login" className="underline underline-offset-4">
        Go to sign in
      </Link>
    </AuthForm>
  );
}
