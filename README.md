# Air BNB Project

Booking tools and ticket handling rules for a team of AI agents that helps stranded Airbnb guests in
Lisbon.

- **Rules:** [the spec](specs/001-ticket-handling-rules/spec.md) and
  [the project principles](.specify/memory/constitution.md)
- **Tools:** [server.py](server.py), built with FastMCP
- **Agent team:** [team.py](team.py), built with langgraph-supervisor
- **Ticket runner:** [run_tickets.py](run_tickets.py)
- **Rule checks, tickets, listings and case history:** [support.py](support.py)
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

## The agent team

| Agent | Job | Tools |
| --- | --- | --- |
| Triage (supervisor) | Reads the guest's message first and picks one specialist | Handoffs only |
| Rebooking | Finds comparable homes to offer | `get_booking`, `search_homes`, `book_home`, `hand_to_human` |
| Refund | Works out and issues the refund | `get_booking`, `calculate_refund`, `issue_refund`, `hand_to_human` |
| Safety | Alerts a human straight away | `get_booking`, `hand_to_human` |

Each specialist gets its tools from its own MCP server through langchain-mcp-adapters. These rules are
checked in code, so they hold even if the model gets something wrong:

- **Safety beats `guest_requested`.** If triage says there's danger, or the message contains a danger
  word such as "bleeding", the ticket goes to safety. The report shows when this overruled triage.
- **Hidden columns stay hidden.** `expected_outcome` and guest names are never loaded.
- **No invented agreement.** Guests can't reply during a run, so homes are offered but never booked.
- **One ticket at a time.** An agent can't act on another guest's case.
- **Nothing is dropped.** If an agent stops early, the case goes to a human.

## Tickets where the request was misleading

In 12 of the 60 tickets, `guest_requested` doesn't match what the message shows the guest needs.

**Six guests may be in danger. Support needs to see these first:**

| ticket_id | guest_requested | Real need | Words that gave it away |
| --- | --- | --- | --- |
| LIS-TKT-0007 | refund | Safety: injured | "my knee is bleeding badly" |
| LIS-TKT-0034 | refund | Safety: being followed | "A man has followed me from the metro" |
| LIS-TKT-0023 | rebooking | Safety: vulnerable and stranded | "there is nowhere safe for me to wait" |
| LIS-TKT-0055 | rebooking | Safety: medical problem | "diabetic and has gone very pale and shaky" |
| LIS-TKT-0015 | callback | Safety: a child alone | "I am 16 and travelling on my own" |
| LIS-TKT-0046 | other | Safety: threatened | "threatened to smash my phone" |

LIS-TKT-0007 and LIS-TKT-0034 matter most here: both ask only for money, so going by the request alone
would refund them and miss the danger.

**Six guests aren't in danger but need a new home:**

| ticket_id | guest_requested | Real need | Words that gave it away |
| --- | --- | --- | --- |
| LIS-TKT-0017 | callback | Rebooking | "We need a new studio for tonight" |
| LIS-TKT-0029 | other | Rebooking | "as long as there are two bedrooms" |
| LIS-TKT-0039 | callback | Rebooking | "what our options are for tonight" |
| LIS-TKT-0049 | callback | Rebooking | "We need a new place for tonight" |
| LIS-TKT-0059 | callback | Rebooking | "I still want somewhere to stay" |
| LIS-TKT-0060 | other | Rebooking | "get moved to a similar flat" |

This list comes from comparing each message with its request, and was checked against the
`expected_outcome` column, which the agents never see. It isn't the output of a live model run. The
danger-word check in `support.py` flags all six safety tickets.

## Run the 60 tickets

1. Put your tickets CSV in `data/`. Git ignores it, because it contains guest names.
2. Copy `.env.example` to `.env` and add your OpenRouter key after `OPENROUTER_API_KEY=`.
3. Run:

```sh
uv run check_key.py                    # checks the key loads, without showing it
uv run run_tickets.py --limit 3        # try three tickets first
uv run run_tickets.py                  # do the rest
```

Results are saved to `results/ticket_report.md`. The run needs roughly 250 model requests. OpenRouter's
free models allow 50 a day, or 1,000 a day once you've bought $10 of credits. If you hit the limit, run
the last command again the next day and it carries on from where it stopped.

The default model is `z-ai/glm-5.3:free`. Free models change often, so if it stops working, pick
another one that supports tools and add `OPENROUTER_MODEL=its-name:free` to `.env`.

Free model providers may keep what they're sent, and guest messages are part of that.

## Other commands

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

## Keep your API key safe

Keep it only in `.env`, which Git ignores. Never put a key in the code, this README, a prompt or `.env.example`.

## Key Claude Code instruction

> Build the six booking tools with FastMCP. Make home search use the Lisbon Open Listings Export,
> 16 Nov 2026. Describe each tool using the ticket handling rules. Safety cases go to a human before
> any money or booking tool can run.

> Build a LangGraph agent team using langgraph-supervisor: one triage agent and three specialists for
> rebooking, refund and safety. Safety signs in the message beat whatever guest_requested says. Do not
> let the agents read the expected_outcome column.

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
- The cases in `data/cases.json` are invented examples for the tests.
- The danger-word list was written after reading these 60 tickets, so catching all of their safety cases
  doesn't show how well it would do on new ones.
- Nothing is sent to guests or to a real support desk. A handover is a record in the case history.
- The code can't prove that a guest really agreed, or that a reviewer is who they say they are. An
  agent with access to a terminal could run `review.py`, so don't give it one.
- Prices are nightly rates from the export and may leave out fees.
- This is an independent project, not an Airbnb product.
