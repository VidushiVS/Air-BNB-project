import asyncio

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError

import server
from review import release
from support import CaseFile

YES = "Yes please, book that one"


@pytest.fixture(autouse=True)
def fresh_history(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "cases", CaseFile(tmp_path / "history.db"))


def call(agent, tool, case_id, **inputs):
    server.agent = agent
    server.mcp.enable(tags=set(server.ALLOWED_TOOLS), only=True)

    async def run():
        async with Client(server.mcp) as client:
            result = await client.call_tool(tool, {"case_id": case_id, **inputs})
            return result.structured_content

    return asyncio.run(run())


def tool_names():
    async def run():
        async with Client(server.mcp) as client:
            return {tool.name for tool in await client.list_tools()}

    return asyncio.run(run())


MONEY_AND_BOOKING = [
    ("rebooking", "search_homes", {}),
    ("rebooking", "book_home", {"listing_id": "LST-100012", "guest_agreement": YES}),
    ("refund", "calculate_refund", {}),
    ("refund", "issue_refund", {"amount": 10}),
]


@pytest.mark.parametrize("case_id", ["CASE-3", "CASE-4"])
@pytest.mark.parametrize("agent, tool, inputs", MONEY_AND_BOOKING)
def test_safety_and_unclear_cases_are_blocked(agent, tool, inputs, case_id):
    result = call(agent, tool, case_id, **inputs)
    assert result["status"] == "refused"
    assert result["human_needed"]
    with server.cases.open(case_id) as case:
        assert not case.history("booking") and not case.history("refund")
        assert case.history("refused")


def test_only_a_named_human_releases_a_case():
    with pytest.raises(ValueError):
        release(server.cases, "CASE-3", " ", "ok")
    assert call("refund", "calculate_refund", "CASE-3")["status"] == "refused"
    release(server.cases, "CASE-3", "Ana", "Guest is safe")
    assert call("refund", "calculate_refund", "CASE-3")["refund_cap"] == 160


def test_a_later_safety_concern_blocks_the_case_again():
    assert call("refund", "calculate_refund", "CASE-2")["status"] == "ok"
    handover = call("refund", "hand_to_human", "CASE-2", signal="safety_concern",
                    summary="A man is following the guest", guest_wants="Help")
    assert "112" in handover["tell_guest"]
    assert handover["handover"]["type"] == "safety"
    assert call("refund", "issue_refund", "CASE-2", amount=300)["status"] == "refused"


@pytest.mark.parametrize("agent", server.ALLOWED_TOOLS)
def test_each_agent_sees_only_its_tools(agent):
    server.use_agent(agent)
    assert tool_names() == server.ALLOWED_TOOLS[agent]


def test_no_agent_can_both_book_and_refund():
    for tools in server.ALLOWED_TOOLS.values():
        assert not {"book_home", "issue_refund"} <= tools


@pytest.mark.parametrize("agent, tool", [("refund", "search_homes"), ("rebooking", "calculate_refund"),
                                         ("safety", "calculate_refund"), (None, "get_booking")])
def test_tools_refuse_the_wrong_agent(agent, tool):
    assert call(agent, tool, "CASE-1")["status"] == "refused"


def test_search_returns_only_comparable_homes():
    result = call("rebooking", "search_homes", "CASE-1")
    assert result["homes"][0]["listing_id"] == "LST-100017"
    assert "accessibility" in result["not_checked"]
    by_id = {home["listing_id"]: home for home in server.listings}
    for found in result["homes"]:
        home = by_id[found["listing_id"]]
        assert home["status"] == "available" and home["neighborhood"] == "Alfama"
        assert str(home["available_from"]) <= "2026-11-16" and str(home["available_to"]) >= "2026-11-19"
        assert found["total_price"] <= 300
    assert "LST-100027" not in {home["listing_id"] for home in result["homes"]}  # on hold


def test_booking_uses_value_and_happens_once():
    first = call("rebooking", "book_home", "CASE-1", listing_id="LST-100017", guest_agreement=YES)
    assert (first["status"], first["total_price"], first["value_left"]) == ("booked", 165.18, 134.82)
    again = call("rebooking", "book_home", "CASE-1", listing_id="LST-100017", guest_agreement=YES)
    assert again["status"] == "already_booked"
    # The new home counts towards the refund cap.
    assert call("refund", "calculate_refund", "CASE-1")["refund_cap"] == 134.82


def test_booking_needs_the_guests_agreement():
    with pytest.raises(ToolError):
        call("rebooking", "book_home", "CASE-1", listing_id="LST-100017", guest_agreement="")


def test_a_home_over_budget_goes_to_a_human():
    result = call("rebooking", "book_home", "CASE-1", listing_id="LST-100002", guest_agreement=YES)
    assert result["status"] == "refused" and result["human_needed"]
    assert call("rebooking", "search_homes", "CASE-1")["status"] == "refused"


def test_a_home_on_hold_is_refused():
    result = call("rebooking", "book_home", "CASE-1", listing_id="LST-100027", guest_agreement=YES)
    assert result["status"] == "refused" and not result["human_needed"]


def test_accessibility_needs_go_to_a_human():
    listing = call("rebooking", "search_homes", "CASE-7")["homes"][0]["listing_id"]
    result = call("rebooking", "book_home", "CASE-7", listing_id=listing, guest_agreement=YES)
    assert result["status"] == "refused" and result["human_needed"]


def test_refund_is_capped_and_paid_once():
    assert call("refund", "calculate_refund", "CASE-2")["refund_cap"] == 300
    assert call("refund", "issue_refund", "CASE-2", amount=250)["status"] == "refused"
    assert call("refund", "issue_refund", "CASE-2", amount=300)["status"] == "refunded"
    assert call("refund", "issue_refund", "CASE-2", amount=300)["status"] == "already_refunded"
    with server.cases.open("CASE-2") as case:
        assert len(case.history("refund")) == 1 and case.value_left == 0


def test_refund_above_the_cap_goes_to_a_human():
    result = call("refund", "issue_refund", "CASE-5", amount=100.01)
    assert result["status"] == "refused" and result["human_needed"]
    with server.cases.open("CASE-5") as case:
        assert not case.history("refund") and case.held


def test_affected_nights_limit_other_refunds():
    assert call("refund", "issue_refund", "CASE-5", amount=100)["status"] == "refunded"


def test_a_late_report_goes_to_a_human():
    result = call("refund", "calculate_refund", "CASE-6")
    assert result["status"] == "refused" and result["human_needed"]


def test_unknown_case_is_an_error():
    with pytest.raises(ToolError):
        call("refund", "get_booking", "CASE-99")
