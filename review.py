"""For the human reviewer, never for an agent: read a case's history and release it.

uv run review.py CASE-3
uv run review.py CASE-3 --release --reviewer "Ana" --note "Gas is off and the guest is safe"
"""

import argparse

from support import CaseFile


def release(cases: CaseFile, case_id: str, reviewer: str, note: str) -> None:
    if not reviewer.strip() or not note.strip():
        raise ValueError("A release needs a reviewer's name and a note")
    with cases.open(case_id) as case:
        case.record(reviewer.strip(), "release", note.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Review a case as a human.")
    parser.add_argument("case_id")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    try:
        if args.release:
            release(CaseFile(), args.case_id, args.reviewer, args.note)
        with CaseFile().open(args.case_id) as case:
            print(f"{case.id} ({case.type}): {'waiting for a human' if case.held else 'open'}")
            print(case.facts["ticket"])
            for event in case.history():
                print(f"  {event['at'][:16]}  {event['who']}  {event['action']}  {event['detail']}")
    except ValueError as error:
        parser.error(str(error))
