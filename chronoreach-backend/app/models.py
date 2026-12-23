"""Database tables. Everything a customer owns carries a `workspace_id`."""
import datetime as dt
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class UTCDateTime(TypeDecorator):
    """Timezone-aware datetimes on every database (SQLite drops the offset otherwise)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime")
        return value.astimezone(dt.UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def _fk(target: str, **kw):
    return mapped_column(ForeignKey(target, ondelete=kw.pop("ondelete", "CASCADE")), **kw)


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    is_demo: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)

    # Who the emails are from, and what they offer
    sender_name: Mapped[str] = mapped_column(String(120), default="")
    company_name: Mapped[str] = mapped_column(String(120), default="")
    offer: Mapped[str] = mapped_column(Text, default="")
    postal_address: Mapped[str] = mapped_column(String(300), default="")
    calendar_url: Mapped[str] = mapped_column(String(300), default="")
    persona: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    # Sending rules
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    send_start_hour: Mapped[int] = mapped_column(default=9)
    send_end_hour: Mapped[int] = mapped_column(default=18)
    weekdays_only: Mapped[bool] = mapped_column(default=True)
    daily_send_limit: Mapped[int] = mapped_column(default=50)
    track_opens: Mapped[bool] = mapped_column(default=True)
    blocked_domains: Mapped[list[str]] = mapped_column(JSON, default=list)
    next_send_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)

    # Mailbox
    from_email: Mapped[str] = mapped_column(String(320), default="")
    smtp_host: Mapped[str] = mapped_column(String(255), default="")
    smtp_port: Mapped[int] = mapped_column(default=587)
    smtp_user: Mapped[str] = mapped_column(String(320), default="")
    smtp_pass_enc: Mapped[str] = mapped_column(Text, default="")
    imap_host: Mapped[str] = mapped_column(String(255), default="")
    imap_port: Mapped[int] = mapped_column(default=993)
    imap_uid_validity: Mapped[int | None] = mapped_column()
    imap_last_uid: Mapped[int] = mapped_column(default=0)
    imap_checked_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)
    mailbox_error: Mapped[str] = mapped_column(String(500), default="")

    @property
    def mailbox_connected(self) -> bool:
        return bool(self.smtp_host and self.smtp_pass_enc and self.from_email)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id", index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = _fk("users.id", index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(UTCDateTime)


class ResetToken(Base):
    __tablename__ = "reset_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = _fk("users.id", index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(UTCDateTime)


class Lead(Base):
    __tablename__ = "leads"
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id", index=True)
    email: Mapped[str] = mapped_column(String(320))
    first_name: Mapped[str] = mapped_column(String(120), default="")
    last_name: Mapped[str] = mapped_column(String(120), default="")
    company: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # Something recent about the company, found by web search, with the page it came from
    insight: Mapped[str] = mapped_column(Text, default="")
    insight_url: Mapped[str] = mapped_column(String(1000), default="")
    # active | unsubscribed | bounced
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip() or self.email


class Suppression(Base):
    """Addresses that must never be emailed again. Outlives the lead, so a re-import cannot undo it."""

    __tablename__ = "suppressions"
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id", index=True)
    email: Mapped[str] = mapped_column(String(320))
    reason: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)


class Campaign(Base):
    """One uploaded file and everything the agent does with it."""

    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id", index=True)
    name: Mapped[str] = mapped_column(String(120))
    # preparing | review | running | paused | completed
    status: Mapped[str] = mapped_column(String(16), default="preparing", index=True)
    pause_reason: Mapped[str] = mapped_column(String(500), default="")
    # A simulation never sends email. Waits take seconds and some leads "reply".
    simulated: Mapped[bool] = mapped_column(default=True)
    brief: Mapped[str] = mapped_column(Text, default="")
    # What the customer told the agent to change during review
    guidance: Mapped[str] = mapped_column(Text, default="")
    # The steps every lead goes through, designed by the agent and editable: see services/workflow.py
    workflow: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON(none_as_null=True))
    # Start without waiting for an approval: "" (ask first) | practice | live. Cleared once it has been used.
    autopilot: Mapped[str] = mapped_column(String(8), default="")
    # The agent answers replies by itself when it is sure of the answer
    auto_reply: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)
    completed_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)


class Enrollment(Base):
    """One lead's journey through one campaign. This row is the worker's queue."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("campaign_id", "lead_id"),
        Index("ix_enrollments_due", "status", "run_at"),
        Index("ix_enrollments_to_write", "write_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id", index=True)
    campaign_id: Mapped[int] = _fk("campaigns.id", index=True)
    lead_id: Mapped[int] = _fk("leads.id", index=True)
    # preparing | ready | active | skipped | completed | handed | replied | stopped | failed
    status: Mapped[str] = mapped_column(String(20), default="preparing")
    # The workflow steps they have been through. The last one is where they are now.
    path: Mapped[list[str]] = mapped_column(JSON, default=list)
    # When to write their emails, while there are any to write. Independent of the status, because a change to the
    # workflow can need new emails for someone who is halfway.
    write_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime, default=utcnow)
    fit: Mapped[str] = mapped_column(String(8), default="")  # high | medium | low
    fit_reason: Mapped[str] = mapped_column(String(500), default="")
    outcome: Mapped[str] = mapped_column(String(20), default="")  # what they answered
    note: Mapped[str] = mapped_column(String(500), default="")
    run_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)
    locked_until: Mapped[dt.datetime | None] = mapped_column(UTCDateTime)
    attempts: Mapped[int] = mapped_column(default=0)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_workspace_status", "workspace_id", "status"),
        UniqueConstraint("enrollment_id", "kind", "node"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id")
    campaign_id: Mapped[int] = _fk("campaigns.id", index=True)
    enrollment_id: Mapped[int] = _fk("enrollments.id", index=True)
    lead_id: Mapped[int] = _fk("leads.id", index=True)
    direction: Mapped[str] = mapped_column(String(3), default="out")  # out | in
    kind: Mapped[str] = mapped_column(String(16), default="sequence")  # sequence | reply
    node: Mapped[str | None] = mapped_column(String(40))  # the workflow step this email belongs to
    purpose: Mapped[str] = mapped_column(String(300), default="")  # what that step asked for when it was written
    # out: draft | approved | sending | sent | failed | rejected     in: received
    status: Mapped[str] = mapped_column(String(16), default="draft")
    source: Mapped[str] = mapped_column(String(16), default="")  # ai | template | person
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # Why the agent did what it did, or why it wants a person to look
    reason: Mapped[str] = mapped_column(String(500), default="")
    error: Mapped[str] = mapped_column(String(500), default="")
    intent: Mapped[str] = mapped_column(String(20), default="")
    token: Mapped[str] = mapped_column(String(64), unique=True)
    message_id: Mapped[str | None] = mapped_column(String(300), index=True)
    in_reply_to: Mapped[str | None] = mapped_column(String(300))
    open_count: Mapped[int] = mapped_column(default=0)
    attempts: Mapped[int] = mapped_column(default=0)
    not_before: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)
    # In a simulation: when this lead "answers", and what
    sim_reply_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime, index=True)
    sim_reply: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[dt.datetime | None] = mapped_column(UTCDateTime, index=True)


class Event(Base):
    """The agent's diary: what it did, in words the customer reads live."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_workspace_campaign", "workspace_id", "campaign_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = _fk("workspaces.id")
    campaign_id: Mapped[int | None] = _fk("campaigns.id")
    lead_id: Mapped[int | None] = _fk("leads.id", index=True)
    type: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[dt.datetime] = mapped_column(UTCDateTime, default=utcnow)


class Usage(Base):
    """Daily counters that cap what one customer can spend on shared provider accounts."""

    __tablename__ = "usage"

    workspace_id: Mapped[int] = _fk("workspaces.id", primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    count: Mapped[int] = mapped_column(default=0)
