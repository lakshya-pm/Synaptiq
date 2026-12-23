import type { Metadata } from "next";
import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

export const metadata: Metadata = { title: "Reset your password" };

export default function ForgotPasswordPage() {
  return (
    <AuthForm
      title="Reset your password"
      button="Email me a link"
      path="/auth/forgot"
      done="If that email has an account, a reset link is on its way. It works for one hour."
      fields={[{ name: "email", label: "Email", type: "email", autoComplete: "email" }]}
    >
      <Link href="/login" className="underline underline-offset-4">
        Back to sign in
      </Link>
    </AuthForm>
  );
}
