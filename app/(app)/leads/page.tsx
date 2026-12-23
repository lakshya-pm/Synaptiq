"use client";

import { Download, Trash2 } from "lucide-react";
import { useDeferredValue, useState } from "react";
import useSWR from "swr";
import { MessageBubble } from "@/components/message-bubble";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Confirm } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { Select } from "@/components/ui/select";
import { Sheet } from "@/components/ui/sheet";
import { api, load } from "@/lib/api";
import { count } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Lead, Message } from "@/lib/types";

const PER_PAGE = 50;

export default function LeadsPage() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const query = new URLSearchParams({ search: useDeferredValue(search), status, page: String(page), per_page: String(PER_PAGE) });
  const { data, error, mutate } = useSWR<{ total: number; items: Lead[] }>(`/leads?${query}`, load, { keepPreviousData: true });
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PER_PAGE));

  return (
    <>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-xl font-semibold tracking-tight">
          Leads {data && <span className="font-normal text-muted-foreground">{data.total}</span>}
        </h1>
        <Input
          type="search"
          aria-label="Search leads"
          placeholder="Name, company or email"
          className="w-full sm:w-64"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
        <Select
          aria-label="Status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setPage(1);
          }}
          className="w-auto"
        >
          <option value="">Everyone</option>
          <option value="active">Can be emailed</option>
          <option value="unsubscribed">Unsubscribed</option>
          <option value="bounced">Bounced</option>
        </Select>
        <Button asChild variant="outline">
          <a href="/api/leads/export" download>
            <Download /> Download CSV
          </a>
        </Button>
      </div>
      {error && <Notice tone="bad">{error.message}</Notice>}
      {data && data.items.length === 0 && (
        <p className="py-16 text-center text-sm text-muted-foreground">
          {search || status ? "Nobody matches that." : "Everyone from the files you upload is kept here, once each."}
        </p>
      )}
      {data && data.items.length > 0 && (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card">
          {data.items.map((lead) => (
            <li key={lead.id}>
              <button onClick={() => setOpen(lead.id)} className="grid w-full gap-x-4 px-5 py-3 text-left text-sm hover:bg-accent/40 sm:grid-cols-[1fr_1fr_1.2fr_7rem] sm:items-center">
                <span className="truncate font-medium">{lead.name}</span>
                <span className="truncate text-muted-foreground">{[lead.title, lead.company].filter(Boolean).join(", ")}</span>
                <span className="truncate text-muted-foreground">{lead.email}</span>
                <span className="empty:hidden sm:text-right">
                  {lead.status !== "active" && <Chip tone="warn">{lead.status === "bounced" ? "Bounced" : "Unsubscribed"}</Chip>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {pages > 1 && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          Page {page} of {pages}
          <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}
      {open !== null && <LeadPanel id={open} onClose={() => setOpen(null)} onChange={() => void mutate()} />}
    </>
  );
}

function LeadPanel({ id, onClose, onChange }: { id: number; onClose: () => void; onChange: () => void }) {
  const { data: lead, error, mutate } = useSWR<Lead & { messages: Message[] }>(`/leads/${id}`, load);
  const { busy, run } = useAction();
  const block = () =>
    run(async () => {
      await api(`/leads/${id}/unsubscribe`, { method: "POST" });
      await mutate();
      onChange();
    });
  const remove = () =>
    run(async () => {
      await api("/leads/delete", { method: "POST", json: { ids: [id] } });
      onChange();
      onClose();
    });
  return (
    <Sheet
      title={lead?.name ?? "Lead"}
      description={lead && [lead.title, lead.company, lead.email, lead.phone].filter(Boolean).join(" · ")}
      onClose={onClose}
    >
      {error && <Notice tone="bad">{error.message}</Notice>}
      {lead && (
        <>
          <div className="flex flex-wrap gap-2">
            {lead.status === "active" ? (
              <Button size="sm" variant="outline" onClick={block} disabled={busy}>
                Never email this person
              </Button>
            ) : (
              <Notice tone="warn" className="w-full">
                {lead.status === "bounced" ? "This address does not work, so it is not emailed." : "This person is never emailed again."}
              </Notice>
            )}
            <Confirm
              trigger={
                <Button size="sm" variant="ghost" className="text-destructive" disabled={busy}>
                  <Trash2 /> Delete
                </Button>
              }
              title={`Delete ${lead.name}?`}
              text="All emails with this person are deleted for good. If they unsubscribed, that is remembered."
              action="Delete lead"
              onConfirm={remove}
            />
          </div>
          {lead.notes && <p className="rounded-lg border bg-card p-4 text-sm whitespace-pre-line text-muted-foreground">{lead.notes}</p>}
          <h3 className="text-sm font-medium">{lead.messages.length ? count(lead.messages.length, "email") : "No emails yet"}</h3>
          {lead.messages.map((msg) => (
            <MessageBubble key={msg.id} msg={msg} name={lead.name} />
          ))}
        </>
      )}
    </Sheet>
  );
}
