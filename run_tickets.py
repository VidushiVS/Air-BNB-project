"""Run every ticket through the agent team and save results/ticket_report.md.

uv run run_tickets.py --limit 3     try three tickets first
uv run run_tickets.py               do the rest

It remembers finished tickets, so if you hit the daily limit, run it again the next day.
"""

import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv
from langchain_core.rate_limiters import InMemoryRateLimiter
from langgraph.errors import GraphRecursionError

from support import ROOT, Case, CaseFile, danger_word, euros
from team import handle_ticket, open_team

DEFAULT_MODEL = "z-ai/glm-5.3:free"
REPORT = ROOT / "results" / "ticket_report.md"

SIGNALS = {
    "safety_concern": "safety concern",
    "guest_asked_for_person": "guest asked for a person",
    "type_unclear": "request is unclear",
    "over_limit": "over the money limit",
    "late_or_no_evidence": "late report or missing evidence",
    "not_covered": "not covered by the policy",
    "host_and_guest_disagree": "host and guest disagree",
    "legal_payment_or_fraud": "legal, payment or fraud issue",
    "vulnerable_guest": "vulnerable guest",
    "tool_failed_or_conflicting": "the agents didn't finish",
}


def apply_backstops(case: Case) -> None:
    """If the agents missed a step the rules require, hand the case to a human in code."""
    if case.type == "unsorted" and danger_word(case.facts["ticket"]):
        case.record("code", "sorted", "safety")
    if case.history("handover"):
        return
    searches = [json.loads(event["detail"]) for event in case.history("searched")]
    if case.type == "safety":
        case.record("code", "handover", "Agent didn't hand over", signal="safety_concern")
    elif searches and not any(s["count"] for s in searches) and any(s["over_budget"] for s in searches):
        case.record("code", "handover", "Homes only over budget", signal="over_limit")
    elif not searches and not case.history("refund"):
        case.record("code", "handover", "No action", signal="tool_failed_or_conflicting")


def describe(case: Case) -> str:
    """Say what happened, using the recorded history and never the agent's own account."""
    parts = []
    for refund in case.history("refund"):
        parts.append(f"Refunded €{euros(refund['amount']):.2f} (simulated).")
    handovers = case.history("handover")
    searches = [json.loads(event["detail"]) for event in case.history("searched")]
    if searches and case.type != "safety":
        best = next((s for s in searches if s["count"]), None)
        areas = " and ".join(dict.fromkeys(s["area"] for s in searches))
        if best:
            parts.append(f"Found {best['count']} comparable homes in {best['area']} ({best['homes']}).")
        else:
            parts.append(f"No comparable home within budget in {areas}.")
        if not handovers:
            parts.append(
                "Nothing booked: waiting for the guest to choose."
                if best
                else "Next step: ask the guest about another area or a refund."
            )
    if handovers:
        first = handovers[0]
        by_code = " by the code backstop, not the agent" if first["who"] == "code" else ""
        parts.append(f"Handed to a human{by_code}: {SIGNALS[first['signal']]}.")
    if case.type == "safety":
        parts.append("Booking and refund tools blocked.")
    if case.history("overruled"):
        parts.append("The danger-word check overruled triage.")
    return " ".join(parts)


def write_report(cases: CaseFile) -> int:
    rows, models, counts = [], set(), {}
    for ticket_id in cases.tickets:
        with cases.open(ticket_id) as case:
            if finished := case.history("finished"):
                outcome, action = finished[-1]["signal"], finished[-1]["detail"]
                models.add(finished[-1]["who"])
                counts[outcome] = counts.get(outcome, 0) + 1
                rows.append(f"| {ticket_id} | {outcome} | {action} |")
    totals = ", ".join(f"{name} {count}" for name, count in sorted(counts.items())) or "none yet"
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        "# Ticket results\n\n"
        f"- **Tickets finished:** {len(rows)} of {len(cases.tickets)}\n"
        f"- **Outcomes:** {totals}\n"
        f"- **Model:** {', '.join(sorted(models)) or 'none yet'}\n\n"
        "Actions come from the recorded tool history, not from what the agents said they did. Bookings\n"
        "and refunds are simulated, and no messages are sent to guests. The agents never see\n"
        "`expected_outcome` or guest names.\n\n"
        "| ticket_id | Outcome | Action taken |\n| --- | --- | --- |\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )
    return len(rows)


async def run(model, model_name: str, cases: CaseFile, limit: int | None = None) -> bool:
    """Work through the unfinished tickets. Returns False if it had to stop early."""
    todo = []
    for ticket_id in cases.tickets:
        with cases.open(ticket_id) as case:
            if not case.history("finished"):
                todo.append(ticket_id)
    failures = 0
    async with open_team(model, cases) as team:
        for ticket_id in todo[:limit]:
            try:
                await handle_ticket(team, cases, ticket_id)
            except GraphRecursionError:
                pass  # The agents went round in circles, so the backstop gives it to a human.
            except Exception as error:  # Usually the model's limit or an outage: leave it to retry.
                failures += 1
                print(f"{ticket_id}: not finished ({type(error).__name__}: {str(error)[:200]})")
                if failures == 3:
                    print("Stopping after three failures in a row. Run this again later to carry on.")
                    break
                continue
            failures = 0
            with cases.open(ticket_id) as case:
                apply_backstops(case)
                action = describe(case)
                case.record(model_name, "finished", action, signal=case.type)
                print(f"{ticket_id}: {case.type}. {action}")
            write_report(cases)
    return failures == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the tickets through the agent team.")
    parser.add_argument("--limit", type=int, help="only do this many unfinished tickets")
    limit = parser.parse_args().limit
    load_dotenv(ROOT / ".env")
    if not os.environ.get("OPENROUTER_API_KEY", "").strip():
        sys.exit("No key found. Put OPENROUTER_API_KEY=your-key in .env, then run this again.")
    model_name = os.environ.get("OPENROUTER_MODEL") or DEFAULT_MODEL
    if not model_name.endswith(":free"):
        sys.exit(f"{model_name} isn't a free model. Free model names end in :free.")
    cases = CaseFile()
    if not cases.tickets:
        sys.exit("No tickets found. Put the stranded guest tickets CSV in the data folder.")

    from langchain_openrouter import ChatOpenRouter

    model = ChatOpenRouter(
        model=model_name,
        temperature=0,
        max_retries=2,
        # Free models allow 20 requests a minute, so stay a little under that.
        rate_limiter=InMemoryRateLimiter(requests_per_second=0.3),
    )
    finished_cleanly = asyncio.run(run(model, model_name, cases, limit))
    done = write_report(cases)
    print(f"{done} of {len(cases.tickets)} tickets finished. Report: {REPORT.relative_to(ROOT)}")
    if not finished_cleanly:
        sys.exit(1)


if __name__ == "__main__":
    main()
