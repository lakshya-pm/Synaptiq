"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { api, messageOf } from "@/lib/api";

type FieldSpec = {
  name: string;
  label: string;
  type?: string;
  autoComplete?: string;
  hint?: string;
  optional?: boolean;
  minLength?: number;
};
type Props = {
  title: string;
  fields: FieldSpec[];
  button: string;
  /** Where to send the values, for example /auth/login */
  path: string;
  extra?: Record<string, string>;
  /** Also send the browser's time zone. */
  withTimezone?: boolean;
  /** Go here afterwards… */
  next?: string;
  /** …or stay and show this. */
  done?: string;
  children?: React.ReactNode;
};

/** Sign in, sign up, and the two password pages are all this form with different fields. */
export function AuthForm({ title, fields, button, path, extra, withTimezone, next, done, children }: Props) {
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const [state, setState] = useState<{ busy?: boolean; error?: string; done?: boolean }>({});

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    if (withTimezone) values.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    setState({ busy: true });
    try {
      await api(path, { method: "POST", json: { ...values, ...extra } });
      if (next) {
        await mutate(() => true, undefined, { revalidate: false }); // forget the previous person's data
        router.replace(next);
      } else {
        setState({ done: true });
      }
    } catch (error) {
      setState({ error: messageOf(error) });
    }
  }

  return (
    <>
      <h1 className="mb-5 text-xl font-semibold tracking-tight">{title}</h1>
      {state.done ? (
        <Notice>{done}</Notice>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {fields.map(({ name, label, hint, optional, ...input }) => (
            <Field key={name} label={optional ? `${label} (optional)` : label} htmlFor={name} hint={hint}>
              <Input id={name} name={name} required={!optional} maxLength={200} {...input} />
            </Field>
          ))}
          {state.error && <Notice tone="bad">{state.error}</Notice>}
          <Button type="submit" size="lg" className="w-full" disabled={state.busy}>
            {state.busy ? "One moment…" : button}
          </Button>
        </form>
      )}
      {children && <div className="mt-5 space-y-2 text-center text-sm text-muted-foreground">{children}</div>}
    </>
  );
}
