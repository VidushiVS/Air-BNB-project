# Air BNB Project Constitution

## Core Principles

### I. Safety Cases Go to a Human First (NON-NEGOTIABLE)

No booking or refund tool may run on a safety case until a named human has reviewed and released it.
Any sign of danger outranks every other request in the ticket. This rule MUST be enforced in code,
not only in an agent's instructions, because an agent can misread or ignore an instruction.

### II. Each Agent Gets Only the Tools It Needs

Every agent MUST have a written list of allowed tools, and any other tool MUST be refused. No agent
may both book homes and issue refunds. No agent may approve its own work or record a human review.

### III. Money Has a Limit

Every refund and booking an agent makes MUST stay within the limits in the spec. Anything above a
limit MUST go to a human. The same refund or booking MUST NOT happen twice.

### IV. When Unsure, Hand Over

An agent MUST hand the case to a human when a takeover signal in the spec appears. It MUST NOT guess.
A needless handover costs some time, but a wrong guess can leave a guest unsafe or out of pocket.

### V. Every Rule Has a Test

Each safety, tool-access and money rule MUST have an automated test that fails if the rule is broken.
The test MUST exist before the agent or tool it protects is used.

## Data and Policy Sources

- Real guest data, passwords and keys MUST NOT be committed. Test tickets MUST be invented.
- Airbnb policy MUST be cited from Airbnb's own pages and checked again before use.
- Rules this project chose for itself MUST be labelled as such, never presented as Airbnb policy.

## Development Workflow

- Each feature starts with a spec, then a plan and tasks, before any code is written.
- A change to a rule MUST update the spec and its tests together.
- All tests MUST pass before a change reaches `main`.

## Governance

This constitution takes priority over other project documents. To amend it, change this file, state
the reason in the commit message and get the project owner's approval. Versions follow semantic
versioning: major for removing or redefining a principle, minor for adding one, and patch for
wording. Every plan and code review MUST check compliance with these principles.

**Version**: 1.0.0 | **Ratified**: 2026-12-27 | **Last Amended**: 2026-12-27
