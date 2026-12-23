import type { Metadata } from "next";
import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

export const metadata: Metadata = { title: "Create an account" };

export default function SignUpPage() {
  return (
    <AuthForm
      title="Create an account"
      button="Create account"
      path="/auth/signup"
      next="/campaigns"
      withTimezone
      fields={[
        { name: "name", label: "Your name", autoComplete: "name", hint: "Your emails are signed with this name." },
        { name: "company", label: "Company", autoComplete: "organization" },
        { name: "email", label: "Work email", type: "email", autoComplete: "email" },
        {
          name: "password",
          label: "Password",
          type: "password",
          autoComplete: "new-password",
          minLength: 10,
          hint: "At least 10 characters.",
        },
      ]}
    >
      <p>
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-primary underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </AuthForm>
  );
}
