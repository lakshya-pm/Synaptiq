"""Rule-based checks on the wording of an email."""
import re

SPAM_PHRASES = [
    "act now", "act fast", "amazing offer", "buy now", "click here", "congratulations", "don't miss", "exclusive deal",
    "free trial", "guaranteed", "incredible deal", "instant approval", "last chance", "limited offer", "limited time",
    "make money", "no risk", "100% free", "risk-free", "special offer", "urgent", "winner", "you've been selected",
]


def check_email(subject: str, body: str) -> list[str]:
    text = f"{subject}\n{body}"
    lower = text.lower().replace("’", "'")
    issues = [f"Contains “{p}”, which spam filters look for" for p in SPAM_PHRASES
              if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", lower)]
    if len([w for w in re.findall(r"[A-Za-z]{4,}", text) if w.isupper()]) > 2:
        issues.append("Several words are in capitals")
    if text.count("!") > 1:
        issues.append("More than one exclamation mark")
    if len(re.findall(r"https?://", text)) > 2:
        issues.append("More than two links")
    if len(body.split()) > 180:
        issues.append(f"Long for a sales email ({len(body.split())} words)")
    if len(subject) > 70:
        issues.append("The subject may be cut off on phones")
    if re.search(r"\[[A-Za-z][^\]\n]{0,40}\]|\{\{?[^}\n]{1,40}\}?\}", text):
        issues.append("Looks like it has an unfilled placeholder")
    return issues
