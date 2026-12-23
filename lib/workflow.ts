import type { Step } from "@/lib/types";

export const END = "end";
export const START = "start";
/** Which way out of a step: checks have two, everything else has one. "start" is the way in. */
export type Slot = "next" | "yes" | "no" | typeof START;
export type Link = { from: string; slot: Slot; to: string };

const WAIT_DAYS = 3;

export function exits(step: Step): Link[] {
  if (step.type === "person") return [];
  if (step.type !== "check") return [{ from: step.id, slot: "next", to: step.next ?? END }];
  return [
    { from: step.id, slot: "yes", to: step.yes ?? END },
    { from: step.id, slot: "no", to: step.no ?? END },
  ];
}

export const links = (steps: Step[]): Link[] => [
  { from: START, slot: START, to: steps[0].id },
  ...steps.flatMap(exits),
];

/** Every step that can be reached from this one, including itself. */
export function reachable(steps: Step[], from: string): Set<string> {
  const found = new Set<string>();
  const visit = (id: string) => {
    if (found.has(id)) return;
    found.add(id);
    const step = steps.find((s) => s.id === id);
    if (step) exits(step).forEach((link) => visit(link.to));
  };
  visit(from);
  return found;
}

/** Where a step may lead without going round in a circle. */
export const choices = (steps: Step[], id: string): Step[] => steps.filter((s) => !reachable(steps, s.id).has(id));

export function relink(steps: Step[], { from, slot }: Pick<Link, "from" | "slot">, to: string): Step[] {
  if (slot === START) return [...steps.filter((s) => s.id === to), ...steps.filter((s) => s.id !== to)];
  return steps.map((s) => (s.id === from ? { ...s, [slot]: to } : s));
}

function newId(steps: Step[], word: string): string {
  let number = 1;
  while (steps.some((s) => s.id === `${word}${number}`)) number += 1;
  return `${word}${number}`;
}

/** Put a new step on an arrow. Emails bring the waits they need. Returns the new step's id too. */
export function insert(steps: Step[], link: Link, type: Step["type"]): { steps: Step[]; id: string } {
  const before = steps.find((s) => s.id === link.from)?.type;
  const after = steps.find((s) => s.id === link.to)?.type;
  let result = steps;
  const add = (step: Omit<Step, "id">, word: string) => {
    const id = newId(result, word);
    result = [...result, { ...step, id }];
    return id;
  };
  const wait = (next: string) => add({ type: "wait", hours: WAIT_DAYS * 24, next }, "wait");

  let id: string;
  let first: string;
  if (type === "email") {
    const next = after === "email" || after === "check" ? wait(link.to) : link.to;
    first = id = add({ type, purpose: "Follow up with one new, useful angle", next }, "email");
    if (before === "email") first = wait(id);
  } else if (type === "wait") {
    first = id = wait(link.to);
  } else if (type === "check") {
    first = id = add({ type, check: before === "wait" ? "opened" : "good_fit", words: [], yes: link.to, no: END }, "check");
  } else {
    first = id = add({ type, purpose: "Give them a call" }, "person");
  }
  return { steps: relink(result, link, first), id };
}

/** Take a step out. What led to it now leads to what came after it. */
export function remove(steps: Step[], id: string, keep: Slot = "next"): Step[] {
  const step = steps.find((s) => s.id === id)!;
  const to = exits(step).find((link) => link.slot === keep)?.to ?? END;
  return links(steps)
    .filter((link) => link.to === id)
    .reduce((all, link) => relink(all, link, to), steps)
    .filter((s) => s.id !== id);
}

const days = (hours = 0) => {
  const n = Math.round((hours / 24) * 10) / 10;
  return `${n} ${n === 1 ? "day" : "days"}`;
};

export function describe(step: Step): string {
  switch (step.type) {
    case "email":
      return step.purpose || "Say what this email should do";
    case "wait":
      return `Wait ${days(step.hours)}`;
    case "person":
      return step.purpose || "Take over from here";
    case "check":
      return step.check === "opened"
        ? "Did they open it?"
        : step.check === "good_fit"
          ? "A very good fit?"
          : `Mentions ${step.words?.length ? step.words.join(" or ") : "…"}?`;
  }
}
