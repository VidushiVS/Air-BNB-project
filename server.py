"""Six booking tools for the Lisbon stranded-guest support team.

Start one server per agent:  uv run server.py --agent rebooking
The rules come from specs/001-ticket-handling-rules/spec.md.
"""

import argparse
import json
from typing import Annotated, Literal

from fastmcp import FastMCP
from pydantic import Field

from support import NOT_IN_EXPORT, SAFETY_MESSAGE, Case, CaseFile, cents, euros, load_listings

mcp = FastMCP("Lisbon stranded-guest support")
cases = CaseFile()
listings = load_listings()

# FR-002: an agent can use only the tools on its own list.
ALLOWED_TOOLS = {
    "triage": {"hand_to_human"},
    "rebooking": {"get_booking", "search_homes", "book_home", "hand_to_human"},
    "refund": {"get_booking", "calculate_refund", "issue_refund", "hand_to_human"},
    "safety": {"get_booking", "hand_to_human"},
}
agent: str | None = None  # Nothing runs until main() says which agent this is.

CaseId = Annotated[str, Field(description="The case to work on, such as CASE-1")]
Signal = Literal[
    "safety_concern", "guest_asked_for_person", "type_unclear", "over_limit", "late_or_no_evidence",
    "not_covered", "host_and_guest_disagree", "legal_payment_or_fraud", "vulnerable_guest",
    "tool_failed_or_conflicting",
]


def refuse(case: Case, tool: str, reason: str, signal: str = "") -> dict:
    """Say no and record it. With a takeover signal, also hand the case to a human."""
    case.record(agent or "unknown", "refused", f"{tool}: {reason}")
    if signal:
        case.record(agent or "unknown", "handover", reason, signal=signal)
    return {"status": "refused", "reason": reason, "human_needed": bool(signal) or case.held}


def blocked(case: Case, tool: str, held_cases_ok: bool = False) -> dict | None:
    """The check every tool makes first. Returns a refusal, or None to go ahead."""
    if tool not in ALLOWED_TOOLS.get(agent or "", set()):
        return refuse(case, tool, f"The {agent or 'unnamed'} agent isn't allowed to use {tool}.")
    if case.held and not held_cases_ok:
        return refuse(case, tool, f"This {case.type} case is waiting for a human to release it.")
    case.record(agent, "used", tool)
    return None


@mcp.tool(tags={"rebooking", "refund", "safety"})
def get_booking(case_id: CaseId) -> dict:
    """Read a case: the guest's ticket, its type, the booking and the value left in it.

    Use this first, before searching, booking or refunding. It changes nothing and also works on
    cases waiting for a human. If waiting_for_human is true, don't try to book or refund.
    If the ticket shows any sign of danger, call hand_to_human with safety_concern, whatever
    else the guest asks for.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "get_booking", held_cases_ok=True):
            return refusal
        facts = case.facts
        return {
            "status": "ok",
            "case_id": case.id,
            "type": case.type,
            "waiting_for_human": case.held,
            "ticket": facts["ticket"],
            "neighborhood": facts["neighborhood"],
            "bedrooms": facts["bedrooms"],
            "guests": facts["guests"],
            "stay_from": facts["stay_from"],
            "check_out": facts["check_out"],
            "paid": facts["paid"],
            "value_left": euros(case.value_left),
            "accessibility_needs": facts["accessibility_needs"],
        }


@mcp.tool(tags={"rebooking"})
def search_homes(
    case_id: CaseId,
    neighborhood: Annotated[
        str | None, Field(description="Another area, only if the guest agreed to it")
    ] = None,
) -> dict:
    """Find comparable homes for a stranded guest in the Lisbon Open Listings Export, 16 Nov 2026.

    Use this for a rebooking case. It is refused on safety and unclear cases until a human releases
    them. Every home returned is open for booking, free for all the remaining nights, big enough,
    has at least as many bedrooms, and costs no more than the value left in the booking. It searches
    the guest's own area unless they agreed to another one.

    The export doesn't list type of space, beds, amenities or accessibility. Never say these match.
    Tell the guest they are unchecked. If nothing is found, follow next_step.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "search_homes"):
            return refusal
        area = neighborhood or case.facts["neighborhood"]
        areas = sorted({home["neighborhood"] for home in listings})
        if area not in areas:
            return refuse(case, "search_homes", f"Unknown area. Choose from: {', '.join(areas)}.")

        homes = []
        over_budget = 0
        for home in listings:
            if home["neighborhood"] != area:
                continue
            problems = case.failed_rules(home)
            if not problems:
                homes.append(
                    {
                        "listing_id": home["listing_id"],
                        "title": home["title"],
                        "bedrooms": home["bedrooms"],
                        "max_guests": home["max_guests"],
                        "total_price": euros(home["nightly"] * case.nights),
                        "rating": home["rating"],
                        "instant_book": home["instant_book"],
                    }
                )
            elif problems == ["costs more than the value left"]:
                over_budget += 1
        homes.sort(key=lambda home: home["total_price"])
        cheapest = ", ".join(home["listing_id"] for home in homes[:3])
        found = {"area": area, "count": len(homes), "over_budget": over_budget, "homes": cheapest}
        case.record(agent, "searched", json.dumps(found))

        if homes:
            next_step = "Offer these to the guest and get their agreement to one home."
        elif over_budget:
            next_step = "Homes fit but cost too much. Call hand_to_human with over_limit."
        else:
            next_step = "Ask the guest about another area, or offer the refund route."
        return {
            "status": "ok",
            "neighborhood": area,
            "homes": homes,
            "over_budget_count": over_budget,
            "not_checked": NOT_IN_EXPORT,
            "next_step": next_step,
        }


@mcp.tool(tags={"rebooking"})
def book_home(
    case_id: CaseId,
    listing_id: Annotated[str, Field(description="The home the guest chose, from search_homes")],
    guest_agreement: Annotated[
        str, Field(min_length=5, description="The guest's own words agreeing to this home")
    ],
) -> dict:
    """Book one comparable home that the guest has agreed to.

    Only call this after the guest was told the price, the area and what is unchecked, and said yes
    to this exact home. Never write the agreement for them. It is refused on safety and unclear
    cases until a human releases them. Every comparable-home rule is checked again here.

    A home over the value left goes to a human, and so does any guest with accessibility needs,
    because the export can't confirm them. Each case gets one booking. This is a simulation: it
    records the booking but doesn't contact Airbnb.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "book_home"):
            return refusal
        if previous := case.history("booking"):
            if previous[0]["detail"] == listing_id:
                return {"status": "already_booked", "listing_id": listing_id}
            return refuse(case, "book_home", "This case already has a new home.", "over_limit")
        home = next((h for h in listings if h["listing_id"] == listing_id), None)
        if home is None:
            return refuse(case, "book_home", f"{listing_id} isn't in the export.")
        taken = case.db.execute(
            "SELECT 1 FROM history WHERE action = 'booking' AND detail = ?", (listing_id,)
        ).fetchone()
        if taken:
            return refuse(case, "book_home", f"{listing_id} was just booked for another guest.")
        replies = case.facts.get("guest_replies")
        if replies is not None and guest_agreement not in replies:
            reason = "The guest hasn't replied yet. Offer the home and wait for their answer."
            return refuse(case, "book_home", reason)
        if case.facts["accessibility_needs"]:
            reason = "The export can't confirm the guest's accessibility needs."
            return refuse(case, "book_home", reason, "vulnerable_guest")
        if problems := case.failed_rules(home):
            only_price = problems == ["costs more than the value left"]
            reason = f"Not a comparable home: {', '.join(problems)}."
            return refuse(case, "book_home", reason, "over_limit" if only_price else "")

        total = home["nightly"] * case.nights
        case.record(agent, "agreement", guest_agreement)
        case.record(agent, "booking", listing_id, amount=total)
        return {
            "status": "booked" if home["instant_book"] else "waiting_for_host",
            "listing_id": listing_id,
            "total_price": euros(total),
            "value_left": euros(case.value_left),
        }


@mcp.tool(tags={"refund"})
def calculate_refund(case_id: CaseId) -> dict:
    """Work out the most this guest can be refunded. It moves no money.

    Use this before issue_refund, and never promise an amount before calling it. It is refused on
    safety and unclear cases until a human releases them.

    The cap is what the guest paid, minus refunds already made and any value used for a new home.
    If the host cancelled before check-in, the refund is all of that. For other covered problems it
    is no more than the price of the affected nights. A late report, missing evidence or a problem
    Airbnb's policy doesn't cover goes to a human. These caps are this project's rules, not Airbnb's.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "calculate_refund"):
            return refusal
        limit, reason, signal = case.refund_limit()
        if signal:
            return refuse(case, "calculate_refund", reason, signal)
        return {"status": "ok", "refund_cap": euros(limit), "reason": reason}


@mcp.tool(tags={"refund"})
def issue_refund(
    case_id: CaseId,
    amount: Annotated[
        float, Field(gt=0, allow_inf_nan=False, description="Euros, from calculate_refund")
    ],
) -> dict:
    """Refund the guest, up to the cap from calculate_refund.

    Only call this when the guest wants money back rather than a new home. It is refused on safety
    and unclear cases until a human releases them. The cap is worked out again here, and any amount
    above it is refused and handed to a human. If the host cancelled before check-in, refund the
    full cap, not part of it.

    Each case gets one refund, so asking twice never pays twice. This is a simulation: it records
    the refund but moves no real money.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "issue_refund"):
            return refusal
        wanted = cents(amount)
        if previous := case.history("refund"):
            if previous[0]["amount"] == wanted:
                return {"status": "already_refunded", "amount": euros(wanted)}
            return refuse(case, "issue_refund", "This case already had a refund.", "over_limit")
        limit, reason, signal = case.refund_limit()
        if signal:
            return refuse(case, "issue_refund", reason, signal)
        if wanted > limit:
            reason = f"€{euros(wanted):.2f} is above the cap of €{euros(limit):.2f}."
            return refuse(case, "issue_refund", reason, "over_limit")
        if case.facts["host_cancelled_before_check_in"] and wanted < limit:
            return refuse(case, "issue_refund", f"Refund the full €{euros(limit):.2f}.")
        if wanted < 1:
            return refuse(case, "issue_refund", "The amount is less than one cent.")
        case.record(agent, "refund", reason, amount=wanted)
        return {
            "status": "refunded",
            "amount": euros(wanted),
            "value_left": euros(case.value_left),
        }


@mcp.tool(tags={"triage", "rebooking", "refund", "safety"})
def hand_to_human(
    case_id: CaseId,
    signal: Annotated[Signal, Field(description="The takeover signal you saw")],
    summary: Annotated[str, Field(min_length=5, description="What happened, in a sentence or two")],
    guest_wants: Annotated[str, Field(min_length=2, description="What the guest is asking for")],
) -> dict:
    """Stop work on a case and give it to a human. When unsure, use this rather than guess.

    Use it as soon as you see: any safety concern; a guest asking for a person; an unclear request;
    money over a limit; a late report or missing evidence; a problem Airbnb doesn't cover; a host and
    guest who disagree; a legal threat, payment dispute or suspected fraud; a vulnerable guest; or a
    tool that fails or contradicts another.

    Safety comes first, even if the guest only asks for a refund. For safety_concern, pass
    tell_guest on straight away. Booking and refund tools stay blocked until a human releases the
    case. No agent can release it.
    """
    with cases.open(case_id) as case:
        if refusal := blocked(case, "hand_to_human", held_cases_ok=True):
            return refusal
        case.record(agent, "handover", f"{summary} Guest wants: {guest_wants}", signal=signal)
        is_safety = case.type == "safety"
        return {
            "status": "waiting_for_human",
            "handover": {
                "case_id": case.id,
                "ticket": case.facts["ticket"],
                "type": case.type,
                "signal": signal,
                "summary": summary,
                "guest_wants": guest_wants,
                "done_so_far": [f"{e['who']} {e['action']}: {e['detail']}" for e in case.history()],
            },
            "tell_guest": SAFETY_MESSAGE if is_safety else "A person is taking over your case.",
        }


def use_agent(name: str) -> None:
    """Choose which agent this server is for, and show only that agent's tools."""
    global agent
    if name not in ALLOWED_TOOLS:
        raise ValueError(f"Unknown agent {name}")
    agent = name
    mcp.enable(tags={name}, only=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the booking tools for one agent.")
    parser.add_argument("--agent", required=True, choices=ALLOWED_TOOLS)
    use_agent(parser.parse_args().agent)
    mcp.run(show_banner=False)
