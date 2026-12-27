# Air BNB Project

Booking tools and ticket handling rules for a team of AI agents that helps stranded Airbnb guests in
Lisbon.

- **Rules:** [the spec](specs/001-ticket-handling-rules/spec.md) and
  [the project principles](.specify/memory/constitution.md)
- **Tools:** [server.py](server.py), built with FastMCP
- **Rule checks, listings and case history:** [support.py](support.py)
- **Homes:** the Lisbon Open Listings Export, 16 Nov 2026, with 450 homes

## The six tools

| Tool | What it does | Agents that can use it |
| --- | --- | --- |
| `get_booking` | Reads the ticket, booking and value left | Rebooking, Refund, Safety |
| `search_homes` | Finds comparable homes in the export | Rebooking |
| `book_home` | Books one home the guest agreed to | Rebooking |
| `calculate_refund` | Works out the refund cap | Refund |
| `issue_refund` | Refunds up to the cap, once | Refund |
| `hand_to_human` | Stops work and gives the case to a person | All four |

The four tools that search, book or refund refuse to run on a safety or unclear case until a named
human releases it. That check is in the code, not only in the descriptions.

## Run it

You need [uv](https://docs.astral.sh/uv/).

```sh
uv run pytest                          # check every rule
uv run try_it.py                       # search for a home for CASE-1
uv run server.py --agent rebooking     # start the tools for one agent
uv run review.py CASE-3                # human only: read a case
```

To use the Rebooking agent's tools in Claude Code, run this in the project folder:

```sh
claude mcp add lisbon-rebooking -- uv run server.py --agent rebooking
```

Add only one agent's server at a time, so that no agent can both book homes and issue refunds.

## Add your API key

The tools don't need a key yet. When a later step does, keep it in `.env`, which Git ignores:

```sh
cp .env.example .env                       # then add your key to .env
uv run --env-file .env check_key.py        # checks the key loads, without showing it
```

Never put a key in the code, this README, a prompt or `.env.example`.

## Key Claude Code instruction

> Build the six booking tools with FastMCP. Make home search use the Lisbon Open Listings Export,
> 16 Nov 2026. Describe each tool using the ticket handling rules. Safety cases go to a human before
> any money or booking tool can run.

## Comparing a tool description with the rules

This compares the `search_homes` description with the comparable-home rules (FR-006 in the spec).

| Rule | What the description says | Does the code check it? |
| --- | --- | --- |
| Available for all remaining nights | "free for all the remaining nights" | Yes |
| Same area, or one the guest agrees to | "the guest's own area unless they agreed to another one" | Partly: it trusts the agent about the agreement |
| Fits the group, with enough bedrooms | "big enough, has at least as many bedrooms" | Yes |
| Costs no more than the value left | "costs no more than the value left in the booking" | Yes |
| Same type of space, enough beds, main amenities | "Never say these match" | No: the export has no such columns |
| Accessibility features | "Tell the guest they are unchecked" | No, so `book_home` sends these guests to a human |

**What I learned:** the description matches the rules on dates, size and price. It can't promise the
rest, because the export doesn't have the data. Saying so is safer than letting an agent guess.

## What changed and why

- **Rules first:** the blank Spec Kit template became a full set of ticket handling rules, so the
  limits on safety, money and tool access were agreed before anything was built.
- **Then the tools:** the six tools enforce those limits in code, because an agent can ignore a
  description.

## Limits

- Bookings and refunds are simulated. Nothing contacts Airbnb or moves money.
- The cases in `data/cases.json` are invented, and their types are already set. Sorting new tickets
  isn't built yet.
- The code can't prove that a guest really agreed, or that a reviewer is who they say they are. An
  agent with access to a terminal could run `review.py`, so don't give it one.
- Prices are nightly rates from the export and may leave out fees.
- This is an independent project, not an Airbnb product.
