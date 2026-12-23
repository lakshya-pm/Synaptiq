import type { Metadata } from "next";
import Link from "next/link";
import { AuthForm } from "@/components/auth-form";
import { DemoButton } from "@/components/demo-button";

export const metadata: Metadata = { title: "Sign in" };

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string | string[] }> }) {
  const { next } = await searchParams;
  // Only paths inside this site, so a link cannot send someone elsewhere after signing in
  const target = typeof next === "string" && /^\/[a-z][\w/-]*$/i.test(next) ? next : "/campaigns";
  return (
    <AuthForm
      title="Sign in"
      button="Sign in"
      path="/auth/login"
      next={target}
      fields={[
        { name: "email", label: "Email", type: "email", autoComplete: "email" },
        { name: "password", label: "Password", type: "password", autoComplete: "current-password" },
      ]}
    >
      <p>
        <Link href="/forgot-password" className="underline underline-offset-4">
          Forgot your password?
        </Link>
      </p>
      <p>
        New here?{" "}
        <Link href="/signup" className="font-medium text-primary underline underline-offset-4">
          Create an account
        </Link>{" "}
        or <DemoButton variant="link" className="h-auto p-0 underline has-[>svg]:px-0" label="try the demo" />
      </p>
    </AuthForm>
  );
}
