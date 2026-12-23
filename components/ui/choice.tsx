import { cn } from "@/lib/utils";

type Props = {
  name: string;
  checked: boolean;
  disabled?: boolean;
  onSelect: () => void;
  title: string;
  text: string;
};

/** A radio button with an explanation. */
export function Choice({ name, checked, disabled, onSelect, title, text }: Props) {
  return (
    <label
      className={cn(
        "flex cursor-pointer gap-3 rounded-lg border p-4 text-sm has-focus-visible:ring-2 has-focus-visible:ring-primary",
        checked && "border-primary bg-accent/60",
        disabled && "cursor-not-allowed opacity-60",
      )}
    >
      <input
        type="radio"
        name={name}
        checked={checked}
        disabled={disabled}
        onChange={onSelect}
        className="mt-0.5 size-4 shrink-0 self-start accent-primary"
      />
      <span>
        <span className="font-medium">{title}</span>
        <span className="mt-0.5 block text-muted-foreground">{text}</span>
      </span>
    </label>
  );
}
