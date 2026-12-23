import { cn } from "@/lib/utils";

export function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea
      className={cn(
        "field-sizing-content min-h-20 w-full rounded-md border border-input bg-card px-3 py-2 text-base outline-none",
        "placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25",
        "disabled:opacity-50 md:text-sm",
        className,
      )}
      {...props}
    />
  );
}
