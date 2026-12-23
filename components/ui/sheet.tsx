"use client";

import { X } from "lucide-react";
import { Dialog } from "radix-ui";

type Props = { title: string; description?: string; onClose: () => void; children: React.ReactNode };

/** A panel over the right side of the page. */
export function Sheet({ title, description, onClose, children }: Props) {
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-foreground/30" />
        <Dialog.Content
          className="slide-in fixed inset-y-0 right-0 z-50 flex w-full max-w-xl flex-col bg-background shadow-2xl outline-none"
          aria-describedby={undefined}
        >
          <header className="flex items-start gap-4 border-b bg-card px-5 py-4">
            <div className="min-w-0 flex-1">
              <Dialog.Title className="truncate text-lg font-semibold">{title}</Dialog.Title>
              {description && <p className="truncate text-sm text-muted-foreground">{description}</p>}
            </div>
            <Dialog.Close className="rounded-md p-1.5 text-muted-foreground hover:bg-secondary" aria-label="Close">
              <X className="size-5" />
            </Dialog.Close>
          </header>
          <div className="flex-1 space-y-4 overflow-y-auto p-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
