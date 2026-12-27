# Air BNB Project

Ticket handling rules for a support team of AI agents that helps stranded Airbnb guests in Lisbon.

- **Ticket types:** safety, rebooking, refund and unclear
- **Agents:** Triage, Rebooking, Refund and Safety, each with its own allowed tools
- **Full rules:** [the spec](specs/001-ticket-handling-rules/spec.md)
- **Project principles:** [the constitution](.specify/memory/constitution.md)

## Claude Code instruction (excerpt)

> Write the sorted ticket types, the four agents with their allowed tools, the AirCover
> comparable-home and refund-cap rules, and the human-takeover signals into a Spec Kit spec.
> Safety cases go to a human before any money or booking tool can run.

## What changed and why

The blank Spec Kit template is now a full set of ticket handling rules, so the limits on safety,
money and tool access are agreed before any agent is built.

## Status

These are rules only. The agents and tools aren't built yet. This is an independent project, not an
Airbnb product, and the spec marks which rules come from Airbnb and which are our own.
