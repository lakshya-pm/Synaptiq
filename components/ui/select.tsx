import { cn } from "@/lib/utils";

export function Select({ className, ...props }: React.ComponentProps<"select">) {
  return <select className={cn("h-9 w-full rounded-md border border-input bg-card px-2 text-sm", className)} {...props} />;
}
