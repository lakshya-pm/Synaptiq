import { cn } from "@/lib/utils";

const TONES = {
  blue: "border-primary/20 bg-accent",
  warn: "border-warn/20 bg-warn-soft text-warn",
  bad: "border-destructive/20 bg-destructive-soft text-destructive",
};

export function Notice({
  tone = "blue",
  className,
  ...props
}: React.ComponentProps<"div"> & { tone?: keyof typeof TONES }) {
  return (
    <div
      role={tone === "bad" ? "alert" : undefined}
      className={cn("rounded-lg border px-4 py-3 text-sm leading-relaxed", TONES[tone], className)}
      {...props}
    />
  );
}
