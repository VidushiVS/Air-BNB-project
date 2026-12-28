"""The rules, the listings and the case history behind the tools in server.py."""

import csv
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parent
LISTINGS_FILE = ROOT / "data" / "lisbon_open_listings_2026-11-16.csv"
CASES_FILE = ROOT / "data" / "cases.json"
HISTORY_FILE = Path(os.environ.get("SUPPORT_HISTORY", ROOT / "state" / "history.db"))
TICKETS_FOLDER = Path(os.environ.get("SUPPORT_TICKETS_FOLDER", ROOT / "data"))

# The export has no columns for these, so nobody may claim they were checked.
NOT_IN_EXPORT = ["type of space", "number of beds", "amenities", "accessibility"]

SAFETY_MESSAGE = (
    "If you are in immediate danger, call 112 now. "
    "You can also reach Airbnb's 24-hour safety line from the Airbnb app."
)


# A backstop for triage. It can only move a ticket to safety, never away from it, so a false alarm
# costs a human a few minutes and a missed word still leaves the triage agent's own reading.
DANGER_WORDS = re.compile(
    r"\b(?:bleed(?:ing)?|injur(?:y|ed)|hurt|unconscious|ambulance|hospital|police|diabetic|"
    r"faint(?:ed|ing)?|chest pain|can(?:'t|not) breathe|threat(?:s|en|ened|ening)?|"
    r"attack(?:ed|ing)?|assault(?:ed)?|harass(?:ed|ing|ment)?|weapon|knife|gun|intruder|"
    r"follow(?:ed|ing) (?:me|us)|br(?:eak|eaking|oke|oken) in|break-in|hidden camera|"
    r"smell of gas|gas leak|smoke|on fire|carbon monoxide|scared|afraid|frightened|unsafe|"
    r"(?:not|\w+n't|never|nowhere) (?:feel )?safe|i am 1[0-7]|i'm 1[0-7])\b",
    re.IGNORECASE,
)


def danger_word(message: str) -> str:
    """The first word or phrase that suggests danger, or an empty string."""
    found = DANGER_WORDS.search(message.replace("\u2019", "'"))
    return found.group(0) if found else ""


def load_tickets() -> dict[str, dict]:
    """Read the stranded-guest tickets, keeping only what the agents may see.

    Columns are picked one by one. expected_outcome and guest_name are never copied, so no agent
    or tool can read them.
    """
    files = sorted(TICKETS_FOLDER.glob("*[Gg]uest_[Tt]ickets*.csv"))
    if not files:
        return {}
    if len(files) > 1:
        raise ValueError(f"Keep only one tickets file in {TICKETS_FOLDER}, found {len(files)}")
    tickets = {}
    with files[0].open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            check_in = date.fromisoformat(row["check_in_date"])
            nights = (date.fromisoformat(row["check_out_date"]) - check_in).days
            cancelled = row["host_cancelled_at"]
            tickets[row["ticket_id"]] = {
                "case_id": row["ticket_id"],
                "type": "unsorted",
                "ticket": row["guest_message"],
                "guest_requested": row["guest_requested"],
                "neighborhood": row["neighborhood"],
                "bedrooms": int(row["bedrooms"]),
                "guests": int(row["party_size"]),
                "stay_from": row["check_in_date"],
                "check_out": row["check_out_date"],
                "nightly_price": float(row["nightly_price"]),
                "paid": float(row["total_paid"]),
                "already_refunded": 0,
                # These guests never got in, so a cancellation by check-in day came before check-in.
                "host_cancelled_before_check_in": bool(cancelled)
                and date.fromisoformat(cancelled[:10]) <= check_in,
                "covered_issue": True,
                "hours_to_report": 0,
                "has_evidence": bool(cancelled),
                "affected_nights": nights,
                "accessibility_needs": [],
                "guest_replies": [],  # nobody has been offered a home yet
            }
    return tickets


def cents(euros) -> int:
    """Money is counted in whole cents so that rounding can't break a limit."""
    return int((Decimal(str(euros)) * 100).quantize(Decimal(1)))


def euros(amount: int) -> float:
    return amount / 100


def load_listings() -> list[dict]:
    with LISTINGS_FILE.open(encoding="utf-8") as file:
        return [
            {
                "listing_id": row["listing_id"],
                "title": row["title"],
                "neighborhood": row["neighborhood"],
                "bedrooms": int(row["bedrooms"]),
                "max_guests": int(row["max_guests"]),
                "nightly": cents(row["nightly_price"]),
                "available_from": date.fromisoformat(row["available_from"]),
                "available_to": date.fromisoformat(row["available_to"]),
                "status": row["status"],
                "instant_book": row["instant_book"] == "True",
                "rating": float(row["rating"]) if row["rating"] else None,
            }
            for row in csv.DictReader(file)
        ]


class Case:
    """One case: the facts on file plus everything that has happened since."""

    def __init__(self, db: sqlite3.Connection, facts: dict):
        self.db = db
        self.facts = facts
        self.id = facts["case_id"]
        self.stay_from = date.fromisoformat(facts["stay_from"])
        self.check_out = date.fromisoformat(facts["check_out"])
        self.nights = (self.check_out - self.stay_from).days

    def record(self, who: str, action: str, detail: str = "", signal: str = "", amount: int = 0):
        self.db.execute(
            "INSERT INTO history (at, case_id, who, action, signal, amount, detail)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(UTC).isoformat(), self.id, who, action, signal, amount, detail),
        )

    def history(self, action: str | None = None) -> list[dict]:
        rows = self.db.execute("SELECT * FROM history WHERE case_id = ? ORDER BY id", (self.id,))
        return [dict(row) for row in rows if action in (None, row["action"])]

    @property
    def type(self) -> str:
        """Once a case is a safety case it stays one. Otherwise the latest sorting counts."""
        sorted_as = [event["detail"] for event in self.history("sorted")]
        concerns = [event["signal"] for event in self.history("handover")]
        if "safety" in sorted_as or "safety_concern" in concerns:
            return "safety"
        return sorted_as[-1] if sorted_as else self.facts["type"]

    @property
    def held(self) -> bool:
        """True while a human still has to release the case."""
        releases = [event["id"] for event in self.history("release")]
        handovers = [event["id"] for event in self.history("handover")]
        if not releases:
            return bool(handovers) or self.type in ("safety", "unclear", "unsorted")
        return bool(handovers) and handovers[-1] > releases[-1]

    @property
    def value_left(self) -> int:
        """What was paid, minus refunds and any value already used for a new home."""
        spent = sum(e["amount"] for e in self.history() if e["action"] in ("booking", "refund"))
        return cents(self.facts["paid"]) - cents(self.facts["already_refunded"]) - spent

    def failed_rules(self, home: dict) -> list[str]:
        """The comparable-home rules this home breaks. An empty list means it passes."""
        checks = {
            "not open for booking": home["status"] == "available",
            "not free for every remaining night": home["available_from"] <= self.stay_from
            and home["available_to"] >= self.check_out,
            "too small for the group": home["max_guests"] >= self.facts["guests"],
            "too few bedrooms": home["bedrooms"] >= self.facts["bedrooms"],
            "costs more than the value left": home["nightly"] * self.nights <= self.value_left,
        }
        return [problem for problem, passed in checks.items() if not passed]

    def refund_limit(self) -> tuple[int, str, str]:
        """The refund cap, the reason for it, and a takeover signal if a human must decide."""
        facts = self.facts
        if facts["host_cancelled_before_check_in"]:
            return self.value_left, "Host cancelled before check-in: refund all the value left.", ""
        if not facts["covered_issue"]:
            return 0, "Airbnb's policy doesn't cover this problem.", "not_covered"
        if facts["hours_to_report"] is None or facts["hours_to_report"] > 72:
            return 0, "Not reported within 72 hours.", "late_or_no_evidence"
        if not facts["has_evidence"]:
            return 0, "There is no evidence on file.", "late_or_no_evidence"
        affected = cents(facts["nightly_price"]) * facts["affected_nights"]
        return min(self.value_left, affected), "Price of the affected nights.", ""


class CaseFile:
    """Opens cases. The history is saved to disk so separate agents share one refund cap."""

    def __init__(self, history: Path = HISTORY_FILE):
        self.path = history
        self.facts = {c["case_id"]: c for c in json.loads(CASES_FILE.read_text(encoding="utf-8"))}
        self.tickets = load_tickets()
        self.facts |= self.tickets

    @contextmanager
    def open(self, case_id: str):
        """Lock the history while a case is open, so two agents can't spend the same money."""
        if case_id not in self.facts:
            raise ValueError(f"There is no case {case_id}")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, at TEXT, case_id TEXT,"
                " who TEXT, action TEXT, signal TEXT, amount INTEGER, detail TEXT)"
            )
            yield Case(db, self.facts[case_id])
            db.execute("COMMIT")
        finally:
            db.close()  # anything not committed is undone
