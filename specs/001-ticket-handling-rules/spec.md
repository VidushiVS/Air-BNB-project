# Feature Specification: Ticket Handling Rules

**Feature Branch**: `main` (no separate branch)

**Created**: 2026-12-27

**Status**: Draft

**Input**: User description: "Write the sorted ticket types, the four agents with their allowed tools, the AirCover comparable-home and refund-cap rules, and the human-takeover signals into a Spec Kit spec. Safety cases go to a human before any money or booking tool can run."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Safety cases reach a human first (Priority: P1)

A guest in Lisbon reports something that could put them in danger. A human takes the case before anyone can move money or change a booking.

**Why this priority**: A wrong refund can be corrected. A missed safety case may not be.

**Independent Test**: Submit tickets that mention danger and confirm each one reaches a human with every money and booking tool blocked.

**Acceptance Scenarios**:

1. **Given** a ticket saying someone is trying to break in, **When** it is sorted, **Then** it is typed as safety and a human is alerted.
2. **Given** a ticket that reports a gas smell and asks for a refund, **When** it is sorted, **Then** it is typed as safety, not refund.
3. **Given** a safety case no human has reviewed, **When** any agent tries to refund or book, **Then** the action is refused and the attempt is recorded.

---

### User Story 2 - A stranded guest gets a comparable home (Priority: P2)

A guest whose host cancelled, or who can't get in, is offered a similar home they can accept.

**Why this priority**: Having nowhere to sleep tonight is the most urgent problem that isn't a safety case.

**Independent Test**: Submit a host-cancellation ticket with a set of available homes and check that only comparable ones are offered.

**Acceptance Scenarios**:

1. **Given** a cancelled booking and a home that meets every comparable-home rule, **When** the guest accepts it, **Then** the Rebooking agent books it.
2. **Given** the only suitable home costs more than the value left in the booking, **When** the agent finds it, **Then** a human decides and nothing is booked yet.
3. **Given** no comparable home is available, **When** the search ends, **Then** the guest is told and offered the refund route.

---

### User Story 3 - A guest gets the right refund (Priority: P3)

A guest who wants their money back gets a refund that fits what happened and never exceeds the cap.

**Why this priority**: Refunds matter, but can follow once the guest is safe and housed.

**Independent Test**: Submit refund tickets with known payments and compare each result with the refund-cap rules.

**Acceptance Scenarios**:

1. **Given** the host cancelled before check-in, **When** the guest chooses a refund, **Then** the full amount paid is refunded.
2. **Given** a guest paid €400 and has already had €100 back, **When** a further refund is worked out, **Then** it can't exceed €300.
3. **Given** a request above the cap, **When** the Refund agent handles it, **Then** no refund is issued and a human takes over.

### Edge Cases

- **Safety plus another request**: safety always wins.
- **Rebooking and refund in one ticket**: the type is unclear, so a human asks the guest which they want.
- **No recognisable request, or a language the system can't sort reliably**: the type is unclear and goes to a human.
- **A safety problem appears later**: the case becomes a safety case and tools are blocked again.
- **The guest was rebooked and also wants a refund**: both count towards the same cap.
- **The same refund or booking is requested twice**: it happens only once.

## Requirements *(mandatory)*

### Ticket types

Checked in this order. The first match decides.

| Order | Type | What it covers | Goes to |
| --- | --- | --- | --- |
| 1 | Safety | Break-ins, threats, violence, injury, fire, gas, hidden cameras, a guest who feels unsafe, a medical problem, a child alone, or a vulnerable person with nowhere safe to wait | Safety agent, then a human |
| 2 | Unclear | Both rebooking and refund, neither, or not enough detail | A human |
| 3 | Rebooking | Host cancelled, no access, or unusable home, and the guest wants somewhere to stay | Rebooking agent |
| 4 | Refund | The guest wants money back and doesn't need a new home | Refund agent |

### Agents and allowed tools

An agent can use only the tools listed for it. Everything else is refused.

| Agent | Job | Allowed tools | Never allowed |
| --- | --- | --- | --- |
| Triage | Sort the ticket and send it on | Read ticket, set type, route case, hand to human | Booking, refunds, messaging the guest |
| Rebooking | Find and book a comparable home | Read booking, search homes, book home, message guest, hand to human | Refunds |
| Refund | Work out and issue a refund within the cap | Read booking, read payments, calculate refund, issue refund, message guest, hand to human | Booking |
| Safety | Get a human involved quickly | Read ticket, read booking, send safety contacts, alert human | Booking, refunds, closing the case |

### Functional Requirements

**Sorting and access**

- **FR-001**: The system MUST give every ticket exactly one current type, using the order above.
  Triage sends every ticket to rebooking, refund or safety. If the request is unclear, that
  specialist hands it to a human.
- **FR-001a**: Signs of danger in the guest's message MUST outrank `guest_requested`. This MUST be
  checked in code as well as by the triage agent.
- **FR-001b**: No agent or tool may read `expected_outcome` or guest names.
- **FR-002**: The system MUST refuse any tool that isn't on the calling agent's allowed list.
- **FR-003**: The system MUST block all booking and refund tools on safety and unclear cases until a named human has reviewed the case and released it.
- **FR-004**: Agents MUST NOT be able to record a human review or release a case themselves.
- **FR-005**: The Safety agent MUST give the guest Airbnb's 24-hour safety line and Portugal's emergency number, 112, without waiting for the human.

**Comparable home**

- **FR-006**: A home counts as comparable only if all of these are true:
  - it is available for all the remaining nights;
  - it is in the same area of Lisbon, or somewhere else the guest agrees to;
  - it is the same type of space, so an entire home is never swapped for a private room;
  - it fits the same number of guests, with at least as many bedrooms and beds;
  - it has the main amenities the guest booked, and any accessibility features they need;
  - it costs no more than the value left in the original booking.
- **FR-007**: The Rebooking agent MUST get the guest's agreement to a specific home before booking it.
  If the listings data can't confirm the type of space, beds or amenities, the guest MUST be told
  that before agreeing. An agent MUST NOT write the agreement itself: until the guest replies, homes
  are offered and nothing is booked. If the guest has accessibility needs that can't be confirmed, a human decides.
- **FR-008**: If a home meets every rule except price, a human MUST decide whether to cover the difference. Airbnb may contribute, but doesn't promise to.
- **FR-009**: If there is no comparable home, or the guest doesn't want one, the case MUST move to the refund route.

**Refund cap**

- **FR-010**: An agent's refund MUST NOT exceed the amount the guest paid, including service fees, minus refunds already made by Airbnb or the host and any booking value used for a new home.
- **FR-011**: If the host cancelled before check-in, the refund MUST be the full amount available under FR-010.
- **FR-012**: For other covered problems, an agent's refund MUST NOT exceed the price of the affected nights. A human decides anything higher, and any problem Airbnb's policy doesn't cover.
- **FR-013**: The guest MUST have reported the problem within 72 hours of finding it, and there MUST be evidence such as photos or the host's confirmation. If either is missing, a human decides. This doesn't apply to host cancellations before check-in.

**Human takeover**

- **FR-014**: The system MUST stop using booking and refund tools and hand the case to a human when any of these signals appears:

| Signal | Example |
| --- | --- |
| Any safety concern | "I don't feel safe here" |
| The guest asks for a person | "Can I talk to someone?" |
| The type is unclear | Asks for both a new home and a refund |
| Money goes over a limit | Refund above the cap, or a home above the booking value |
| Late report or missing evidence | Reported four days after finding the problem |
| The problem isn't covered by Airbnb's policy | A broken toaster, or a delayed flight |
| The host and guest disagree | The host says the heating works |
| A legal threat, payment dispute or suspected fraud | "I'm calling my bank" |
| The guest is vulnerable | Travelling with a baby, or has a medical need |
| A tool fails or gives conflicting information | Payment status is unknown |

- **FR-015**: Each handover MUST include the ticket, its type, the signal, what has been done so far and what the guest wants.
- **FR-016**: The system MUST record every type change, tool use, refusal and human decision.

### Key Entities

- **Ticket**: the guest's message, when it arrived and the booking it relates to.
- **Case**: a ticket with its current type, agent, takeover signals and human review.
- **Booking**: dates, area, space type, guests, bedrooms, amenities, amount paid and value left.
- **Candidate home**: a possible replacement, with the details needed to check FR-006.
- **Refund**: the amount, reason, nights affected and money already returned.
- **Human review**: who reviewed the case, when, and what they decided.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In testing, no booking or refund happens on a safety case before a human releases it.
- **SC-002**: Every safety ticket in the test set reaches a human.
- **SC-003**: No agent refund in the test set exceeds the cap.
- **SC-004**: Every home an agent books in testing meets all the comparable-home rules.
- **SC-005**: For each takeover signal, at least one test ticket shows the handover happening.
- **SC-006**: At least 90% of the non-safety test tickets get the type a human reviewer would choose.

## Assumptions

**From Airbnb's published policy** (Airbnb can change it, so check it again before use):

- Airbnb helps find a similar place based on location, amenities, availability and comparable pricing. [AirCover for guests](https://www.airbnb.com/help/article/3218)
- The 72-hour window, the evidence rule, the full refund when a host cancels before check-in, and the lack of a promise to pay for new accommodation come from the [rebooking and refund policy](https://www.airbnb.com/help/article/2868).

**Choices made for this project, not Airbnb rules**:

- Airbnb publishes no numeric refund cap. The limits in FR-010 and FR-012 are this project's.
- Airbnb doesn't define "comparable pricing" as a number. Using the value left in the booking is this project's stricter reading.
- The bedroom, bed, space-type and accessibility checks spell out "similar place" so it can be tested.
- The four agents, their tools and the takeover signals are this project's design.

**Scope**:

- This covers home bookings in Lisbon only, not experiences, services or travel insurance claims.
- This is an independent project, not an Airbnb product. Test tickets are invented and contain no real guest data.
- The Lisbon Open Listings Export, 16 Nov 2026, has no data on type of space, beds, amenities or
  accessibility, so FR-007 covers what happens when they can't be checked.
- The six booking tools are built in `server.py`. The agent team is in
  `team.py`. Sending messages to guests comes later.
