"""How rows look to the browser."""
from app.models import Lead, Message
from app.services.preflight import check_email


def lead_out(lead: Lead) -> dict:
    fields = ("id", "email", "first_name", "last_name", "name", "company", "title", "phone", "notes", "insight",
              "insight_url", "status", "created_at")
    return {k: getattr(lead, k) for k in fields}


def message_out(msg: Message) -> dict:
    fields = ("id", "campaign_id", "lead_id", "direction", "kind", "node", "status", "source", "subject", "body",
              "reason", "error", "intent", "open_count", "created_at", "sent_at")
    shape = {k: getattr(msg, k) for k in fields}
    if msg.kind == "sequence" and msg.status in ("draft", "approved"):
        shape["warnings"] = check_email(msg.subject, msg.body)
    return shape
