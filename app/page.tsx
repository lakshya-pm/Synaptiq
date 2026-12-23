import { ArrowUpRight, Ban, Hand, MailX, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { DemoButton } from "@/components/demo-button";
import { Logo } from "@/components/logo";
import { SheetPreview } from "@/components/sheet-preview";
import { Button } from "@/components/ui/button";

const REPO = "https://github.com/lakshya-pm/Synaptiq";

const STEPS = [
  {
    title: "It reads your file",
    text: "Any column order, any headings. Repeats and broken addresses are left out, and it tells you which.",
  },
  {
    title: "It designs the workflow",
    text: "Who gets which email, when, and what happens if they open it. You see it as a map, and changing the map changes what runs.",
  },
  {
    title: "It studies people and writes",
    text: "It looks for news about each company, suggests who to skip, and writes every email from what your file says.",
  },
  {
    title: "You approve, or let it fly",
    text: "Read any email, change it, or say “make them shorter”, then approve once. Or switch on autopilot and skip this step.",
  },
  {
    title: "It sends and follows up",
    text: "From your own mailbox, at a human pace, in your working hours. It stops as soon as someone replies.",
  },
  {
    title: "It answers replies",
    text: "It handles the ones it is sure about, and brings you the ones that need a person.",
  },
];

const LIMITS = [
  { icon: ShieldCheck, text: "It never sends anything before you approve, unless you switch on autopilot yourself." },
  { icon: MailX, text: "It never writes again to someone who asked to stop, even if they are in your next file." },
  { icon: Hand, text: "It never answers with a price, number or link you did not give it. It asks you instead." },
  { icon: Ban, text: "It never sends the same email twice, even if the server restarts halfway." },
];

export default function LandingPage() {
  return (
    <>
      <header className="absolute inset-x-0 top-0 z-10 px-4 sm:px-6">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between">
          <Logo />
          <nav className="flex items-center gap-1" aria-label="Main">
            <Button asChild variant="ghost">
              <Link href="/login">Sign in</Link>
            </Button>
            <Button asChild variant="outline" className="hidden sm:inline-flex">
              <Link href="/signup">Create an account</Link>
            </Button>
          </nav>
        </div>
      </header>
      <main>
        <section className="bg-gradient-to-b from-white via-[#eaf1ff] to-[#c5d9fd] px-4 pt-32 pb-16 sm:px-6 sm:pt-40 sm:pb-24">
          <div className="mx-auto max-w-6xl">
            <h1 className="max-w-3xl text-4xl leading-[1.08] font-semibold tracking-tight sm:text-6xl">
              Upload your leads. The agent does the outreach.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-muted-foreground">
              Give SynaptIQ an Excel file and one sentence about what you sell. It researches, writes, sends, follows up and
              answers replies.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <DemoButton size="lg" className="h-12 px-7 text-base" />
              <p className="text-sm text-muted-foreground">No sign-up. Simulated leads, no real emails.</p>
            </div>
            <SheetPreview />
          </div>
        </section>

        <section className="px-4 py-20 sm:px-6 sm:py-28">
          <div className="mx-auto max-w-6xl">
            <h2 className="max-w-lg text-3xl font-semibold tracking-tight">One file in, a finished campaign out</h2>
            <ol className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
              {STEPS.map((step, i) => (
                <li key={step.title} className="border-t-2 border-primary/20 pt-4">
                  <span className="font-mono text-sm text-primary">{i + 1}</span>
                  <h3 className="mt-1 text-lg font-semibold">{step.title}</h3>
                  <p className="mt-1.5 leading-relaxed text-muted-foreground">{step.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="bg-foreground px-4 py-20 text-white sm:px-6 sm:py-24">
          <div className="mx-auto grid max-w-6xl gap-10 lg:grid-cols-[1fr_1.4fr]">
            <div>
              <h2 className="text-3xl font-semibold tracking-tight">What it will not do</h2>
              <p className="mt-3 max-w-sm leading-relaxed text-white/70">
                It writes in your name, so these rules are enforced by the software, not left to the AI.
              </p>
            </div>
            <ul className="space-y-5">
              {LIMITS.map(({ icon: Icon, text }) => (
                <li key={text} className="flex gap-4 text-lg leading-snug">
                  <Icon className="mt-0.5 size-5 shrink-0 text-[#8fb2ff]" />
                  {text}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="px-4 py-20 text-center sm:py-24">
          <h2 className="text-3xl font-semibold tracking-tight">See a whole campaign in two minutes</h2>
          <p className="mx-auto mt-3 max-w-md text-muted-foreground">
            The demo comes with a sample spreadsheet. Days pass in seconds, and the leads write back.
          </p>
          <DemoButton size="lg" className="mt-7 h-12 px-7 text-base" />
        </section>
      </main>
      <footer className="border-t bg-card px-4 py-8 text-sm text-muted-foreground sm:px-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <Logo className="text-base text-foreground" />
          <a href={REPO} className="inline-flex items-center gap-1 hover:text-foreground">
            Source code on GitHub <ArrowUpRight className="size-3.5" />
          </a>
        </div>
      </footer>
    </>
  );
}
