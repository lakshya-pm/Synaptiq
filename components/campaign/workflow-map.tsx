"use client";

import dagre from "@dagrejs/dagre";
import { CircleCheck, Clock, Hand, type LucideIcon, Mail, Plus, Split, Users } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { count } from "@/lib/format";
import type { Progress, Step } from "@/lib/types";
import { cn } from "@/lib/utils";
import { describe, END, type Link, links, reachable, START } from "@/lib/workflow";

type Props = {
  steps: Step[];
  progress: Progress;
  leads: number;
  started: boolean;
  running: boolean;
  selected: string | null;
  onSelect: (id: string) => void;
  /** Only given when the workflow can be changed. */
  onInsert?: (link: Link, type: Step["type"]) => void;
};

const NEW: { type: Step["type"]; name: string; icon: LucideIcon }[] = [
  { type: "email", name: "Email", icon: Mail },
  { type: "wait", name: "Wait", icon: Clock },
  { type: "check", name: "Question", icon: Split },
  { type: "person", name: "Hand to a person", icon: Hand },
];
const SMALLEST = 0.72;

function size(step: Step, started: boolean, narrow: boolean): { width: number; height: number } {
  if (step.type === "wait") return { width: 124, height: 34 };
  if (step.type === "check") return { width: narrow ? 164 : 210, height: step.check === "mentions" ? 72 : 56 };
  return { width: narrow ? 164 : 230, height: started ? 98 : 78 };
}

/** Rounded lines through the points the layout chose, so arrows never run underneath a step. */
function curve(points: { x: number; y: number }[]): string {
  const middle = (a: { x: number; y: number }, b: { x: number; y: number }) => `${(a.x + b.x) / 2} ${(a.y + b.y) / 2}`;
  const [first, ...rest] = points;
  const turns = rest.slice(0, -1).map((p, i) => `Q ${p.x} ${p.y} ${i === rest.length - 2 ? `${rest.at(-1)!.x} ${rest.at(-1)!.y}` : middle(p, rest[i + 1])}`);
  const last = rest.at(-1)!;
  return `M ${first.x} ${first.y} ${turns.length ? `L ${middle(first, rest[0])} ${turns.join(" ")}` : `L ${last.x} ${last.y}`}`;
}

function layout(steps: Step[], started: boolean, narrow: boolean) {
  const graph = new dagre.graphlib.Graph({ multigraph: true });
  graph.setGraph({ rankdir: "TB", nodesep: narrow ? 16 : 32, ranksep: 30, edgesep: 24, marginx: 4, marginy: 4 });
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setNode(START, { width: 124, height: 34 });
  for (const step of steps) graph.setNode(step.id, size(step, started, narrow));
  graph.setNode(END, { width: 124, height: 34 });
  for (const { from, slot, to } of links(steps)) {
    graph.setEdge(from, to, { width: slot === "yes" || slot === "no" ? 64 : 28, height: 24, labelpos: "c" }, slot);
  }
  dagre.layout(graph);
  const box = graph.graph();
  return {
    width: box.width ?? 0,
    height: box.height ?? 0,
    node: (id: string) => {
      const { x, y, width, height } = graph.node(id);
      return { left: x - width / 2, top: y - height / 2, width, height };
    },
    arrows: links(steps).map((link) => {
      const edge = graph.edge({ v: link.from, w: link.to, name: link.slot });
      return { ...link, path: curve(edge.points ?? []), x: edge.x ?? 0, y: edge.y ?? 0 };
    }),
  };
}

/** The workflow as a graph, with everyone's progress on it. */
export function WorkflowMap({ steps, progress, leads, started, running, selected, onSelect, onInsert }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState(0);
  useLayoutEffect(() => {
    const box = frame.current!;
    const measure = () => setRoom(box.clientWidth);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  }, []);

  const narrow = room < 480;
  const map = useMemo(() => layout(steps, started, narrow), [steps, started, narrow]);
  const used = reachable(steps, steps[0].id);
  const zoom = Math.min(1, Math.max(SMALLEST, room / map.width));
  const passed = new Map(progress.links.map((l) => [`${l.from}>${l.to}`, l.count]));
  passed.set(`${START}>${steps[0].id}`, progress.steps[steps[0].id]?.been ?? 0);

  return (
    <div ref={frame} className="overflow-x-auto overflow-y-hidden">
      <div
        className={cn("relative mx-auto", !room && "invisible")}
        style={{ width: map.width * zoom, height: map.height * zoom }}
      >
        <div className="absolute top-0 left-0 origin-top-left" style={{ width: map.width, height: map.height, scale: zoom }}>
          <svg width={map.width} height={map.height} className="absolute inset-0" aria-hidden>
            <defs>
              {["muted", "used"].map((name) => (
                <marker key={name} id={`arrow-${name}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                  <path d="M0 0 8 4 0 8z" className={name === "used" ? "fill-primary" : "fill-input"} />
                </marker>
              ))}
            </defs>
            {map.arrows.map((a) => {
              const people = passed.get(`${a.from}>${a.to}`) ?? 0;
              return (
                <path
                  key={`${a.from}-${a.slot}`}
                  d={a.path}
                  fill="none"
                  strokeWidth={people ? 2 : 1.5}
                  strokeDasharray={a.from !== START && !used.has(a.from) ? "4 4" : undefined}
                  markerEnd={`url(#arrow-${people ? "used" : "muted"})`}
                  className={cn("transition-[stroke] duration-500", people ? "stroke-primary" : "stroke-input")}
                />
              );
            })}
          </svg>
          {running &&
            map.arrows.map((a) => {
              // A new key for every lead that comes along, which starts the movement again
              const people = passed.get(`${a.from}>${a.to}`) ?? 0;
              return people ? (
                <span
                  key={`${a.from}-${a.slot}-${people}`}
                  aria-hidden
                  className="travel absolute top-0 left-0 size-2.5 rounded-full bg-primary"
                  style={{ offsetPath: `path("${a.path}")` }}
                />
              ) : null;
            })}

          <Pill place={map.node(START)} icon={Users}>
            {count(leads, "lead")}
          </Pill>
          {steps.map((step) => (
            <StepBox
              key={step.id}
              step={step}
              place={map.node(step.id)}
              numbers={progress.steps[step.id]}
              started={started}
              narrow={narrow}
              selected={selected === step.id}
              unused={!used.has(step.id)}
              onSelect={() => onSelect(step.id)}
            />
          ))}
          <Pill place={map.node(END)} icon={CircleCheck} strong={Boolean(progress.steps[END]?.been)}>
            Finished{started && ` ${progress.steps[END]?.been ?? 0}`}
          </Pill>

          {map.arrows.map((a) => {
            const label = a.slot === "yes" ? "Yes" : a.slot === "no" ? "No" : "";
            const people = passed.get(`${a.from}>${a.to}`) ?? 0;
            if (!label && !onInsert) return null;
            return (
              <div
                key={`${a.from}-${a.slot}`}
                className="absolute flex -translate-1/2 items-center gap-0.5 rounded-full bg-card text-xs font-medium"
                style={{ left: a.x, top: a.y }}
              >
                {label && (
                  <span className={cn("px-1.5 tabular-nums", people ? "text-primary" : "text-muted-foreground")}>
                    {label}
                    {started && ` ${people}`}
                  </span>
                )}
                {onInsert && <Insert link={a} onInsert={onInsert} />}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

type Place = { left: number; top: number; width: number; height: number };

function Pill({ place, icon: Icon, strong, children }: { place: Place; icon: LucideIcon; strong?: boolean; children: React.ReactNode }) {
  return (
    <div
      className={cn(
        "absolute flex items-center justify-center gap-1.5 rounded-full bg-secondary text-xs font-medium text-muted-foreground tabular-nums",
        strong && "bg-good-soft text-good",
      )}
      style={place}
    >
      <Icon className="size-3.5" /> {children}
    </div>
  );
}

const LOOKS: Record<Step["type"], { name: string; icon: LucideIcon; className: string }> = {
  email: { name: "Email", icon: Mail, className: "bg-card" },
  wait: { name: "", icon: Clock, className: "rounded-full bg-secondary text-muted-foreground" },
  check: { name: "Question", icon: Split, className: "bg-accent border-primary/25" },
  person: { name: "Your turn", icon: Hand, className: "bg-warn-soft border-warn/25" },
};

type StepBoxProps = {
  step: Step;
  place: Place;
  numbers?: Progress["steps"][string];
  started: boolean;
  narrow: boolean;
  selected: boolean;
  unused: boolean;
  onSelect: () => void;
};

function StepBox({ step, place, numbers, started, narrow, selected, unused, onSelect }: StepBoxProps) {
  const { name, icon: Icon, className } = LOOKS[step.type];
  const here = numbers?.here ?? 0;
  return (
    <button
      onClick={onSelect}
      style={place}
      className={cn(
        "absolute rounded-lg border text-left shadow-xs transition-shadow hover:shadow-md",
        className,
        selected && "border-primary ring-2 ring-primary/30",
        unused && "border-dashed opacity-60",
      )}
    >
      {step.type === "wait" ? (
        <span className="flex h-full items-center justify-center gap-1.5 text-xs font-medium">
          <Icon className="size-3.5" /> {describe(step)}
        </span>
      ) : (
        <span className="flex h-full flex-col px-3 py-2">
          <span className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
            <Icon className="size-3.5" /> {name}
            {unused && ", not connected"}
          </span>
          <span className="mt-0.5 line-clamp-2 text-[13px] leading-[17px] font-medium">{describe(step)}</span>
          {started && step.type === "email" && (
            <span className="mt-auto text-xs whitespace-nowrap text-muted-foreground tabular-nums">
              {numbers?.sent ? `${numbers.sent} sent, ${narrow ? "" : `${numbers.opened} opened, `}${numbers.replied} replied` : "None sent yet"}
            </span>
          )}
          {started && step.type === "person" && (
            <span className="mt-auto text-xs text-warn tabular-nums">{count(numbers?.been ?? 0, "person", "people")}</span>
          )}
        </span>
      )}
      {here > 0 && (
        <span className="absolute -top-2 -right-2 flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1.5 text-xs font-semibold text-white tabular-nums">
          {here}
          <span className="sr-only"> here now</span>
        </span>
      )}
    </button>
  );
}

function Insert({ link, onInsert }: { link: Link; onInsert: NonNullable<Props["onInsert"]> }) {
  // Handing over ends a path, so it only fits where the path ends anyway. Waiting or asking there would be pointless.
  const offered = NEW.filter(({ type }) => type === "email" || (type === "person") === (link.to === END));
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        aria-label="Add a step here"
        className="relative flex size-6 items-center justify-center rounded-full border bg-card text-muted-foreground after:absolute after:-inset-1.5 hover:border-primary hover:text-primary"
      >
        <Plus className="size-3.5" />
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content sideOffset={4} className="z-30 min-w-44 rounded-lg border bg-card p-1 shadow-lg">
          {offered.map(({ type, name, icon: Icon }) => (
            <DropdownMenu.Item
              key={type}
              onSelect={() => onInsert(link, type)}
              className="flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-sm outline-none data-highlighted:bg-accent"
            >
              <Icon className="size-4 text-muted-foreground" /> {name}
            </DropdownMenu.Item>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
