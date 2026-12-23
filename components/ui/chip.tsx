import { cn } from "@/lib/utils";

const TONES = {
  neutral: "bg-secondary text-muted-foreground",
  blue: "bg-accent text-primary",
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-destructive-soft text-destructive",
};
export type Tone = keyof typeof TONES;

export function Chip({ tone = "neutral", className, ...props }: React.ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
        className,
      )}
      {...props}
    />
  );
}
