"""Sending through, and reading from, a customer's own mailbox. Blocking code: call it with asyncio.to_thread."""
import email
import email.policy
import html
import imaplib
import ipaddress
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

from app.config import get_settings
from app.models import Workspace
from app.security import decrypt

SMTP_PORTS = {465, 587, 2525}
IMAP_PORTS = {993}
TIMEOUT = 30


class MailError(Exception):
    """`kind`: temporary (try again), recipient (address refused), mailbox (the customer must fix something),
    uncertain (the connection broke mid-send, so it may have been delivered: never retry)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass
class Creds:
    from_email: str
    from_name: str
    smtp_host: str
    smtp_port: int
    user: str
    password: str
    imap_host: str = ""
    imap_port: int = 993

    @classmethod
    def of(cls, ws: Workspace) -> "Creds":
        try:
            password = decrypt(ws.smtp_pass_enc)
        except ValueError as exc:
            raise MailError("mailbox", str(exc)) from exc
        return cls(ws.from_email, ws.sender_name, ws.smtp_host, ws.smtp_port, ws.smtp_user, password,
                   ws.imap_host, ws.imap_port)


def _connect(host: str, port: int, allowed: set[int]) -> socket.socket:
    """Open a socket to a public mail server. Customers choose the host, so internal addresses are refused."""
    dev = get_settings().allow_private_mail_hosts
    if port not in allowed and not dev:
        raise MailError("mailbox", f"Port {port} is not supported. Use {', '.join(map(str, sorted(allowed)))}.")
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise MailError("temporary", f"Could not find the mail server {host}.") from exc
    error: OSError | None = None
    for family, _, _, _, address in found:
        if not dev and not ipaddress.ip_address(address[0]).is_global:
            raise MailError("mailbox", f"{host} is not a public mail server.")
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(TIMEOUT)
        try:
            sock.connect(address)  # the address that was checked, so DNS cannot change in between
            return sock
        except OSError as exc:
            error = exc
            sock.close()
    raise MailError("temporary", f"Could not reach {host} on port {port}.") from error


def _smtp(creds: Creds) -> smtplib.SMTP:
    context = ssl.create_default_context()

    class Client(smtplib.SMTP):
        def _get_socket(self, host, port, timeout):
            sock = _connect(host, port, SMTP_PORTS)
            return context.wrap_socket(sock, server_hostname=host) if port == 465 else sock

    client = Client(creds.smtp_host, creds.smtp_port, timeout=TIMEOUT)
    try:
        client.ehlo()
        if creds.smtp_port != 465:
            if client.has_extn("starttls"):
                client.starttls(context=context)
                client.ehlo()
            elif not get_settings().allow_private_mail_hosts:
                raise MailError("mailbox", "The mail server does not offer an encrypted connection.")
        if creds.user and client.has_extn("auth"):
            client.login(creds.user, creds.password)
        return client
    except BaseException:
        client.close()
        raise


def _explain(exc: Exception) -> MailError:
    if isinstance(exc, MailError):
        return exc
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return MailError("mailbox", "The mailbox refused the username or password. For Gmail, use an app password.")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, text = next(iter(exc.recipients.values()))
        words = text.decode(errors="replace")[:200] if isinstance(text, bytes) else str(text)[:200]
        return MailError("recipient" if code >= 500 else "temporary", f"Address refused: {words}")
    if isinstance(exc, smtplib.SMTPResponseException):
        text = exc.smtp_error.decode(errors="replace")[:200] if isinstance(exc.smtp_error, bytes) else ""
        return MailError("mailbox" if exc.smtp_code >= 500 else "temporary", f"Mail server said: {text}")
    if isinstance(exc, ssl.SSLError):
        return MailError("mailbox", "The mail server's security certificate could not be verified.")
    return MailError("temporary", "The connection to the mail server failed.")


def check_smtp(creds: Creds) -> None:
    try:
        _smtp(creds).quit()
    except (smtplib.SMTPException, OSError, MailError) as exc:
        raise _explain(exc) from exc


_URL = re.compile(r"https?://[^\s<>\"]+")


def to_html(text: str) -> str:
    parts, last = [], 0
    for m in _URL.finditer(text):
        url = m[0].rstrip(".,;:!?)")
        parts += [html.escape(text[last:m.start()]), f'<a href="{html.escape(url)}">{html.escape(url)}</a>']
        last = m.start() + len(url)
    parts.append(html.escape(text[last:]))
    return "".join(parts).replace("\n", "<br>\n")


def compose(creds: Creds, to: str, subject: str, body: str, *, footer: str = "", unsubscribe_url: str = "",
            pixel_url: str = "", in_reply_to: str | None = None) -> EmailMessage:
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["From"] = formataddr((creds.from_name, creds.from_email))
    msg["To"] = to
    msg["Subject"] = " ".join(subject.split())
    msg["Message-ID"] = make_msgid(domain=creds.from_email.split("@")[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    text, page = body, to_html(body)
    small = "\n".join(filter(None, [footer, unsubscribe_url and f"Unsubscribe: {unsubscribe_url}"]))
    if small:
        text += f"\n\n--\n{small}"
        page += f'<br><br><div style="font-size:12px;color:#64748b">{html.escape(footer)}'
        if unsubscribe_url:
            page += f'<br><a href="{html.escape(unsubscribe_url)}" style="color:#64748b">Unsubscribe</a>'
        page += "</div>"
    if pixel_url:
        page += f'<img src="{html.escape(pixel_url)}" width="1" height="1" alt="">'
    msg.set_content(text)
    msg.add_alternative(f'<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5">{page}</div>',
                        subtype="html")
    return msg


def send(creds: Creds, msg: EmailMessage) -> None:
    try:
        client = _smtp(creds)
        try:
            client.send_message(msg)
        except (OSError, smtplib.SMTPServerDisconnected) as exc:
            if isinstance(exc, smtplib.SMTPServerDisconnected) or not isinstance(exc, smtplib.SMTPException):
                raise MailError("uncertain", "The connection broke while sending, so this email may or may not have "
                                             "arrived. It will not be sent again automatically.") from exc
            raise
        finally:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                pass
    except (smtplib.SMTPException, OSError, MailError) as exc:
        raise _explain(exc) from exc


# ── Reading ────────────────────────────────────────────────────────────────


@dataclass
class Header:
    uid: int
    sender: str
    references: list[str]
    automatic: bool


@dataclass
class Incoming:
    uid: int
    sender: str
    subject: str
    message_id: str
    text: str
    raw_ids: list[str]
    permanent_failure: bool


class _Imap(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout):
        return self.ssl_context.wrap_socket(_connect(self.host, self.port, IMAP_PORTS), server_hostname=self.host)


def _open_inbox(creds: Creds) -> _Imap:
    try:
        box = _Imap(creds.imap_host, creds.imap_port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    except MailError:
        raise
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailError("temporary", "Could not connect to the inbox.") from exc
    try:
        box.login(creds.user, creds.password)
        ok, _ = box.select("INBOX", readonly=True)  # read-only: never changes what is marked as read
        if ok != "OK":
            raise MailError("mailbox", "Could not open the inbox.")
        return box
    except imaplib.IMAP4.error as exc:
        box.shutdown()
        raise MailError("mailbox", "The inbox refused the username or password.") from exc
    except BaseException:
        box.shutdown()
        raise


def _status(box: _Imap) -> tuple[int, int]:
    """(uid validity, the last uid in the inbox now)"""
    _, data = box.status("INBOX", "(UIDVALIDITY UIDNEXT)")
    text = data[0].decode()
    return int(re.search(r"UIDVALIDITY (\d+)", text)[1]), int(re.search(r"UIDNEXT (\d+)", text)[1]) - 1


def inbox_position(creds: Creds) -> tuple[int, int]:
    box = _open_inbox(creds)
    try:
        return _status(box)
    finally:
        box.logout()


def _fetch(box: _Imap, uids: list[int], what: str) -> dict[int, bytes]:
    if not uids:
        return {}
    _, data = box.uid("FETCH", ",".join(map(str, uids)), f"(UID {what})")
    found: dict[int, bytes] = {}
    for i, part in enumerate(data):
        if isinstance(part, tuple):
            # The UID may come before the content or in the closing part after it
            after = data[i + 1] if i + 1 < len(data) and isinstance(data[i + 1], bytes) else b""
            if m := re.search(rb"UID (\d+)", part[0]) or re.search(rb"UID (\d+)", after):
                found[int(m[1])] = part[1]
    return found


_FIELDS = "BODY.PEEK[HEADER.FIELDS (FROM IN-REPLY-TO REFERENCES AUTO-SUBMITTED X-AUTOREPLY PRECEDENCE)]"
_ID = re.compile(r"<[^<>\s]+@[^<>\s]+>")


def new_headers(creds: Creds, validity: int | None, last_uid: int, limit: int = 200) -> tuple[int, int, list[Header]]:
    """Headers of mail that arrived since `last_uid`. If the server renumbered the inbox, start from now."""
    box = _open_inbox(creds)
    try:
        current, newest = _status(box)
        if current != validity:
            return current, newest, []
        _, data = box.uid("SEARCH", f"UID {last_uid + 1}:*")
        uids = sorted(u for u in map(int, (data[0] or b"").split()) if u > last_uid)[:limit]
        headers = []
        for uid, raw in _fetch(box, uids, _FIELDS).items():
            msg = email.message_from_bytes(raw, policy=email.policy.default)
            auto = str(msg.get("Auto-Submitted", "no")).lower() != "no" or bool(msg.get("X-Autoreply"))
            refs = _ID.findall(f"{msg.get('In-Reply-To', '')} {msg.get('References', '')}")
            headers.append(Header(uid, parseaddr(str(msg.get("From", "")))[1].lower(), refs, auto))
        return current, max(uids, default=last_uid), headers
    except (OSError, imaplib.IMAP4.error, TypeError) as exc:
        raise MailError("temporary", "Reading the inbox failed.") from exc
    finally:
        box.shutdown()


def full_messages(creds: Creds, uids: list[int]) -> list[Incoming]:
    box = _open_inbox(creds)
    try:
        return [parse_incoming(uid, raw) for uid, raw in _fetch(box, uids, "BODY.PEEK[]").items()]
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailError("temporary", "Reading the inbox failed.") from exc
    finally:
        box.shutdown()


def parse_incoming(uid: int, raw: bytes) -> Incoming:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    text = ""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is not None:
        try:
            text = part.get_content()
        except (LookupError, ValueError):
            text = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
        if part.get_content_type() == "text/html":
            text = re.sub(r"(?is)<(style|script|blockquote).*?</\1>", "", text)
            text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)))
    whole = raw.decode("utf-8", errors="replace")
    return Incoming(uid, parseaddr(str(msg.get("From", "")))[1].lower(), str(msg.get("Subject", ""))[:300],
                    str(msg.get("Message-ID", "")).strip()[:300], strip_quote(text), _ID.findall(whole),
                    bool(re.search(r"(?im)^(?:Status:\s*5\.|Diagnostic-Code:.*\b5\d\d\b)", whole)))


def strip_quote(text: str) -> str:
    """Only what the person wrote, without the email they are answering."""
    lines = text.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        two = f"{line} {lines[i + 1]}" if i + 1 < len(lines) else line
        if (line.startswith(">") or re.match(r"^\s*On .{5,200} wrote:\s*$", line)
                or re.match(r"^\s*On .{5,200} wrote:\s*$", two)
                or re.match(r"^\s*-{2,}\s*(Original|Forwarded) Message", line, re.I)
                or re.match(r"^_{10,}\s*$", line)
                or (i and re.match(r"^\s*From:\s.+@", line))):
            return "\n".join(lines[:i]).strip()
    return text.strip()
