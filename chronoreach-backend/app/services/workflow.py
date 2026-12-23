"""The workflow: a graph of steps the agent designs for each file, and the path every lead takes through it.

It is stored on the campaign as a list of steps. The first one is where everyone starts, and each step names the ones
after it. There is no other description of what a campaign does: sending, writing, the canvas and the wording of the
approval all read this list. A reply always ends a lead's path, whatever the workflow says.
"""
import re
from collections.abc import Collection, Iterable
from typing import Literal

from pydantic import BaseModel, Field

from app.models import Lead

END = "end"
MAX_STEPS = 20
MAX_EMAILS = 8  # in the whole workflow
MAX_EMAILS_EACH = 5  # to one person
DAY = 24.0
DEFAULT_WAIT = 72.0


class Step(BaseModel):
    id: str = Field(max_length=40, description="A short unique name for this step, such as intro or wait1")
    type: Literal["email", "wait", "check", "person"] = Field(
        description="email: send one. wait: let time pass. check: a yes or no question that splits the path. "
                    "person: hand this lead to a colleague and stop.")
    purpose: str = Field(default="", max_length=300, description="email: what it should achieve, in one sentence. "
                                                                 "person: what the colleague should do.")
    hours: float = Field(default=0, description="wait: how many hours, at least 24")
    check: Literal["", "opened", "good_fit", "mentions"] = Field(
        default="", description="opened: did they open the last email. good_fit: are they a very good fit for the "
                                "offer. mentions: does their job title, company or notes contain one of the words.")
    words: list[str] = Field(default_factory=list, description="mentions: the words to look for")
    next: str = Field(default=END, description="email and wait: the id of the step after this one, or end")
    yes: str = Field(default=END, description="check: the id of the step if the answer is yes, or end")
    no: str = Field(default=END, description="check: the id of the step if the answer is no, or end")


class WorkflowProblem(ValueError):
    """Why a workflow cannot run, in words for the customer."""


# ── Reading the graph ──────────────────────────────────────────────────────


def exits(step: dict) -> list[str]:
    return {"check": [step.get("yes", END), step.get("no", END)], "person": []}.get(step["type"],
                                                                                    [step.get("next", END)])


def find(steps: list[dict], id_: str) -> dict | None:
    return next((s for s in steps if s["id"] == id_), None)


def in_order(steps: list[dict], start: str | None = None) -> list[dict]:
    """The steps that can be reached, each one after everything that leads to it. Refuses loops."""
    by_id, done, on_path = {s["id"]: s for s in steps}, [], set()

    def visit(id_: str) -> None:
        if id_ in on_path:
            raise WorkflowProblem("The workflow goes round in a circle, so it would never finish.")
        if id_ == END or any(s["id"] == id_ for s in done):
            return
        on_path.add(id_)
        for following in reversed(exits(by_id[id_])):
            visit(following)
        on_path.remove(id_)
        done.append(by_id[id_])

    visit(start or steps[0]["id"])
    return done[::-1]


def emails_before(steps: list[dict]) -> dict[str, int]:
    """For every step: how many emails someone can have had when they get there."""
    most = {s["id"]: 0 for s in steps} | {END: 0}
    for step in in_order(steps):
        for following in exits(step):
            most[following] = max(most[following], most[step["id"]] + (step["type"] == "email"))
        if step["type"] == "person":
            most[END] = max(most[END], most[step["id"]])
    return most


def longest(steps: list[dict]) -> dict:
    """The most that one person can go through."""
    hours = {s["id"]: 0.0 for s in steps} | {END: 0.0}
    for step in in_order(steps):
        for following in exits(step):
            hours[following] = max(hours[following], hours[step["id"]] + step.get("hours", 0))
    return {"emails": emails_before(steps)[END], "days": round(max(hours.values()) / 24)}


def _routes(steps: list[dict], id_: str) -> list[tuple[bool, float, tuple[str, ...]]]:
    """Ways to get to a step since the email before it: (is there one, hours waited, conditions met)."""
    found: list[tuple[bool, float, tuple[str, ...]]] = []

    def back(at: str, hours: float, conditions: tuple[str, ...]) -> None:
        parents = [s for s in steps if at in exits(s)]
        if at == steps[0]["id"]:
            found.append((False, hours, conditions))
        for parent in parents:
            if len(found) >= 6:
                return
            if parent["type"] == "email":
                found.append((True, hours, conditions))
            elif parent["type"] == "wait":
                back(parent["id"], hours + parent["hours"], conditions)
            else:
                back(parent["id"], hours, (_condition(parent, at == parent["yes"]), *conditions))

    back(id_, 0, ())
    return list(dict.fromkeys(found))


def _condition(step: dict, yes: bool) -> str:
    if step["check"] == "opened":
        return "if they opened it" if yes else "if they have not opened it"
    if step["check"] == "good_fit":
        return "if they are a very good fit" if yes else "if they are not a clear fit"
    return f"if their details {'mention' if yes else 'do not mention'} {' or '.join(step['words'])}"


def when(steps: list[dict], id_: str) -> str:
    """When an email goes out, such as "3 days after the last email, if they opened it"."""
    texts = []
    for after_email, hours, conditions in _routes(steps, id_):
        days = f"{hours / 24:g} day{'' if hours == 24 else 's'}"
        start = f"{days} after the last email" if after_email else f"After {days}" if hours else "First email"
        texts.append(", ".join([start, *conditions]))
    return " or ".join(dict.fromkeys(texts)) or "Not used"


# ── Following it ───────────────────────────────────────────────────────────


def _mentions(lead: Lead, words: Iterable[str]) -> bool:
    text = f"{lead.title}\n{lead.company}\n{lead.notes}"
    return any(re.search(rf"(?<!\w){re.escape(w)}(?:e?s)?(?!\w)", text, re.IGNORECASE) for w in words)


def _answer(step: dict, lead: Lead, fit: str, opened: bool | None) -> bool | None:
    """The answer to a check, or None if it cannot be known yet."""
    if step["check"] == "opened":
        return opened
    if step["check"] == "good_fit":
        return fit == "high" if fit else None
    return _mentions(lead, step["words"])


def walk(steps: list[dict], to: str, lead: Lead, fit: str, opened: bool) -> list[str]:
    """Go to a step and through any checks there. The last id is where the lead stays: an email, a wait, a person
    or the end."""
    path = [to]
    while (step := find(steps, path[-1])) and step["type"] == "check":
        path.append(step["yes"] if _answer(step, lead, fit, opened) else step["no"])
    return path


def ahead(steps: list[dict], at: str, lead: Lead, fit: str) -> list[dict]:
    """Every step this lead could still get to, in order. Checks with a known answer lead only one way."""
    if at == END or not find(steps, at):
        return []
    known = []
    for step in in_order(steps, at):
        answer = _answer(step, lead, fit, None) if step["type"] == "check" else None
        known.append(step if answer is None else {**step, "yes": step["yes" if answer else "no"],
                                                  "no": step["yes" if answer else "no"]})
    return in_order(known, at)


def emails(steps: list[dict]) -> list[dict]:
    return [s for s in steps if s["type"] == "email"]


def after(steps: list[dict], at: str, still_there: set[str]) -> str:
    """Where to go when a step was removed: the next one that still exists."""
    while at != END and at not in still_there:
        step = find(steps, at)
        at = exits(step)[-1] if step and exits(step) else END
    return at


# ── Checking and repairing it ──────────────────────────────────────────────


def tidy(steps: list[Step], repair: bool = False) -> list[dict]:
    """A workflow that is safe to run, or a WorkflowProblem that says why not.

    With `repair`, small mistakes are put right. That is for what the AI designs. What a person draws is never changed
    behind their back.
    """
    if not steps or len(steps) > MAX_STEPS:
        raise WorkflowProblem(f"A workflow needs between 1 and {MAX_STEPS} steps.")
    if len({s.id for s in steps} | {END}) != len(steps) + 1:
        raise WorkflowProblem("Two steps have the same name.")
    names = {s.id: s.id for s in steps} | {END: END}
    for i, s in enumerate(steps):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", s.id):
            if not repair:
                raise WorkflowProblem("A step has a name that cannot be used.")
            names[s.id] = _new_name(names.values(), "step", i + 1)

    def link(id_: str) -> str:
        if id_ not in names and not repair:
            raise WorkflowProblem("A step leads to one that does not exist.")
        return names.get(id_, END)

    result = []
    for s in steps:
        step: dict = {"id": names[s.id], "type": s.type}
        if s.type in ("email", "person"):
            step["purpose"] = " ".join(s.purpose.split())
        if s.type == "wait":
            step["hours"] = min(max(float(s.hours), DAY), 60 * DAY)
        if s.type == "check":
            words = [" ".join(w.split())[:40] for w in s.words if w.strip()][:10] if s.check == "mentions" else []
            step |= {"check": s.check, "words": words, "yes": link(s.yes), "no": link(s.no)}
        elif s.type != "person":
            step["next"] = link(s.next)
        result.append(step)

    result = in_order(result)
    for _ in range(3 * MAX_STEPS):
        issue = _issue(result)
        if not issue:
            break
        text, fix, step = issue
        if not repair or not fix:
            raise WorkflowProblem(text)
        result = _repaired(result, fix, step)
    else:
        raise WorkflowProblem("The workflow could not be put right.")
    if len(result) > MAX_STEPS:
        raise WorkflowProblem(f"A workflow can have at most {MAX_STEPS} steps.")
    if not emails(result):
        raise WorkflowProblem("The workflow needs at least one email.")
    if len(emails(result)) > MAX_EMAILS:
        raise WorkflowProblem(f"A workflow can have at most {MAX_EMAILS} emails.")
    if longest(result)["emails"] > MAX_EMAILS_EACH:
        raise WorkflowProblem(f"Nobody should get more than {MAX_EMAILS_EACH} emails, and one path has more.")
    return result


def _new_name(taken: Collection[str], word: str, number: int = 1) -> str:
    while f"{word}{number}" in taken:
        number += 1
    return f"{word}{number}"


def _issue(steps: list[dict]) -> tuple[str, str, dict] | None:
    """The first thing wrong: (what, how it can be repaired or "", where)."""
    waited: dict[str, float | None] = {steps[0]["id"]: None}  # shortest wait since an email; None if there was none
    without: set[str] = {steps[0]["id"]}  # steps someone can reach without having had an email
    for step in steps:
        id_, gap = step["id"], waited.get(step["id"])
        if step["type"] == "email":
            if not step["purpose"]:
                return "Say what each email should achieve.", "", step
            if gap is not None and gap < DAY:
                return "Leave at least a day between two emails: put a wait between them.", "wait", step
            gap = 0.0
        elif step["type"] == "wait" and gap is not None:
            gap += step["hours"]
        elif step["type"] == "check":
            if step["yes"] == step["no"]:
                return "A question needs two different answers: “yes” and “no” lead to the same step.", "no", step
            if step["check"] == "" or step["check"] == "mentions" and not step["words"]:
                return "Say which words the question should look for.", "no", step
            if step["check"] == "opened" and id_ in without:
                return "“Did they open it?” needs an email before it.", "no", step
            if step["check"] == "opened" and (gap or 0) < DAY:
                return "“Did they open it?” needs a wait before it, or nobody has had time to.", "wait", step
        for following in exits(step):
            if gap is not None:
                waited[following] = min(gap, waited[following]) if waited.get(following) is not None else gap
            if step["type"] != "email" and id_ in without:
                without.add(following)
    return None


def _repaired(steps: list[dict], fix: str, broken: dict) -> list[dict]:
    """Put a wait before the step, or skip a check that makes no sense by always taking its "no"."""
    target, extra = broken.get("no", END), []
    if fix == "wait":
        target = _new_name([s["id"] for s in steps], "wait")
        extra = [{"id": target, "type": "wait", "hours": DEFAULT_WAIT, "next": broken["id"]}]
    moved = [{k: target if k in ("next", "yes", "no") and v == broken["id"] else v for k, v in s.items()}
             for s in steps]
    start = steps[0]["id"]
    if start == broken["id"] and fix == "no":
        if target == END:
            raise WorkflowProblem("The workflow needs at least one email.")
        start = target
    return in_order([*moved, *extra], start)
