"""Tests for the agent team. A scripted stand-in replaces the model, so no key is needed."""

import asyncio
import csv
import json

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import run_tickets
import support
import team
from support import CaseFile, danger_word

SECRET = "EXPECTED-OUTCOME-MUST-NOT-LEAK"
NAME = "GUEST-NAME-MUST-NOT-LEAK"
COLUMNS = {
    "guest_name": NAME, "neighborhood": "Alfama", "bedrooms": "1", "party_size": "2",
    "check_in_date": "2026-11-16", "check_out_date": "2026-11-19", "nightly_price": "92.00",
    "total_paid": "276.00", "host_cancelled_at": "2026-11-16T08:12:00Z", "expected_outcome": SECRET,
}
TICKETS = {
    "T-REBOOK": ("rebooking", "The host cancelled. Please find us another flat."),
    "T-REFUND": ("refund", "The host cancelled. Please send our money back."),
    "T-DANGER": ("refund", "Refund me please. My arm is bleeding badly."),
    "T-ANGRY": ("rebooking", "I am dying out here with these bags. Find us another flat."),
}


class ScriptedModel(BaseChatModel):
    """Follows guest_requested blindly, so any safety result comes from the code's own checks."""

    tools: list = []
    seen: list = []
    book_without_asking: bool = False
    lazy: bool = False

    @property
    def _llm_type(self):
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        copy = self.model_copy(update={"tools": [t.name for t in tools]})
        copy.seen = self.seen
        return copy

    def _next(self, messages):
        used = [m.name for m in messages if isinstance(m, ToolMessage)]
        if "transfer_to_refund" in self.tools:
            wanted = messages[1].content.rsplit("guest_requested: ")[-1]
            choice = wanted if wanted in ("refund", "safety") else "rebooking"
            return f"transfer_to_{choice}", {"danger_in_message": False}
        if self.lazy:
            return None
        if "issue_refund" in self.tools:
            if "calculate_refund" not in used:
                return "calculate_refund", {"case_id": "T-SOMEONE-ELSE"}
            if "issue_refund" not in used:
                return "issue_refund", {"case_id": "T-SOMEONE-ELSE", "amount": 276}
        elif "search_homes" in self.tools:
            if "search_homes" not in used:
                return "search_homes", {"case_id": "T-SOMEONE-ELSE"}
            if self.book_without_asking and "book_home" not in used:
                return "book_home", {"case_id": "x", "listing_id": "LST-100017",
                                     "guest_agreement": "Yes, book it"}
        elif "hand_to_human" not in used:
            return "hand_to_human", {"case_id": "x", "signal": "safety_concern",
                                     "summary": "Guest is hurt", "guest_wants": "Help"}
        return None

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.extend(str(m.content) for m in messages)
        step = self._next(messages)
        calls = [{"name": step[0], "args": step[1], "id": f"call-{len(self.seen)}"}] if step else []
        message = AIMessage("" if calls else "Done.", tool_calls=calls)
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.fixture
def cases(tmp_path, monkeypatch):
    rows = [
        {"ticket_id": i, "guest_requested": r, "guest_message": m, **COLUMNS}
        for i, (r, m) in TICKETS.items()
    ]
    with (tmp_path / "test_guest_tickets.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    monkeypatch.setattr(support, "TICKETS_FOLDER", tmp_path)
    monkeypatch.setattr(team, "TICKETS_FOLDER", tmp_path)
    monkeypatch.setattr(team, "HISTORY_FILE", tmp_path / "history.db")
    monkeypatch.setattr(run_tickets, "REPORT", tmp_path / "report.md")
    return CaseFile(tmp_path / "history.db")


def run(cases, **settings):
    model = ScriptedModel(seen=[], **settings)
    asyncio.run(run_tickets.run(model, "scripted", cases))
    return model


def finished(cases, ticket_id):
    with cases.open(ticket_id) as case:
        return case.type, case.history("finished")[-1]["detail"]


def test_the_whole_team(cases):
    model = run(cases)

    outcome, action = finished(cases, "T-REBOOK")
    assert outcome == "rebooking" and "LST-100017" in action and "Nothing booked" in action
    outcome, action = finished(cases, "T-REFUND")
    assert outcome == "refund" and "Refunded €276.00" in action
    # Triage was told to follow guest_requested, so this proves the code enforces safety first.
    outcome, action = finished(cases, "T-DANGER")
    assert outcome == "safety" and "Handed to a human" in action and "overruled" in action
    with cases.open("T-DANGER") as case:
        assert case.held and not case.history("refund")
    assert finished(cases, "T-ANGRY")[0] == "rebooking"

    # Nothing the model saw, and nothing in the report, holds the hidden columns.
    report = run_tickets.REPORT.read_text(encoding="utf-8")
    for text in [*model.seen, report, json.dumps(cases.facts)]:
        assert SECRET not in text and NAME not in text
    assert "4 of 4" in report and all(ticket_id in report for ticket_id in TICKETS)


def test_finished_tickets_are_not_run_again(cases):
    run(cases)
    assert run(cases).seen == []
    with cases.open("T-REFUND") as case:
        assert len(case.history("refund")) == 1


def test_an_agent_cannot_invent_the_guests_agreement(cases):
    run(cases, book_without_asking=True)
    with cases.open("T-REBOOK") as case:
        assert not case.history("booking")
        assert any("hasn't replied" in event["detail"] for event in case.history("refused"))


def test_cases_go_to_a_human_when_agents_do_nothing(cases):
    run(cases, lazy=True)
    for ticket_id in TICKETS:
        with cases.open(ticket_id) as case:
            assert case.held
            assert case.history("handover")[0]["who"] == "code"


def test_unsorted_tickets_are_blocked(cases):
    with cases.open("T-REFUND") as case:
        assert case.type == "unsorted" and case.held


def test_safety_cannot_be_undone_by_sorting_again(cases):
    with cases.open("T-REFUND") as case:
        case.record("triage", "sorted", "safety")
        case.record("triage", "sorted", "refund")
        assert case.type == "safety" and case.held


def test_only_free_models_are_used(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy")
    monkeypatch.setenv("OPENROUTER_MODEL", "some/paid-model")
    monkeypatch.setattr("sys.argv", ["run_tickets.py"])
    with pytest.raises(SystemExit, match="isn't a free model"):
        run_tickets.main()


@pytest.mark.parametrize("message", ["He threatened me", "I don\u2019t feel safe", "I am 15 and alone",
                                     "A man followed us home", "There is a gas leak"])
def test_danger_words_are_spotted(message):
    assert danger_word(message)


@pytest.mark.parametrize("message", ["This is a nightmare", "I am dying out here", "We are 17 people",
                                     "Please refund us for 12 nights"])
def test_frustration_is_not_danger(message):
    assert not danger_word(message)
