import pytest

from app.models import CalendarEvent
from app.services.conflict_engine import detect_conflicts, intervals_overlap


def make_event(
    event_id: str,
    start: str,
    end: str,
    title: str = "Existing Meeting",
    time_zone: str = "Asia/Kolkata",
    creator_email: str = "usera@gmail.com",
    creator_name: str = "User A",
) -> CalendarEvent:
    return CalendarEvent(
        id=event_id,
        calendarId="shared-cal",
        title=title,
        start=start,
        end=end,
        timeZone=time_zone,
        creatorEmail=creator_email,
        creatorName=creator_name,
        userColor="#2563EB",
        source="app",
        createdAt="2026-12-03T00:00:00Z",
        updatedAt="2026-12-03T00:00:00Z",
    )


def test_back_to_back_boundaries_are_non_conflicting():
    existing = [
        make_event(
            "evt-1",
            "2026-12-04T14:00:00+05:30",
            "2026-12-04T15:00:00+05:30",
            title="Slot 1",
        )
    ]

    res_after = detect_conflicts(
        existing,
        start="2026-12-04T15:00:00+05:30",
        end="2026-12-04T16:00:00+05:30",
        time_zone="Asia/Kolkata",
    )
    assert res_after.hasConflict is False

    res_before = detect_conflicts(
        existing,
        start="2026-12-04T13:00:00+05:30",
        end="2026-12-04T14:00:00+05:30",
        time_zone="Asia/Kolkata",
    )
    assert res_before.hasConflict is False
    assert intervals_overlap(100, 200, 200, 300) is False


def test_cross_timezone_overlap_and_alternatives():
    # 09:00-10:00Z === 14:30-15:30 IST
    existing = [
        make_event(
            "evt-utc",
            "2026-12-04T09:00:00Z",
            "2026-12-04T10:00:00Z",
            title="Architecture Review",
            time_zone="UTC",
            creator_email="usera@gmail.com",
            creator_name="User A",
        )
    ]

    result = detect_conflicts(
        existing,
        start="2026-12-04T14:00:00+05:30",
        end="2026-12-04T15:00:00+05:30",
        time_zone="Asia/Kolkata",
    )
    assert result.hasConflict is True
    assert len(result.conflictingEvents) == 1
    assert result.conflictingEvents[0].creatorEmail == "usera@gmail.com"
    assert result.conflictingEvents[0].creatorName == "User A"
    assert len(result.suggestedSlots) >= 2

    for slot in result.suggestedSlots:
        assert slot.sameDay is True
        check = detect_conflicts(
            existing, start=slot.start, end=slot.end, time_zone="Asia/Kolkata"
        )
        assert check.hasConflict is False


def test_exclude_self_on_edit():
    existing = [
        make_event(
            "evt-self",
            "2026-12-04T15:00:00+05:30",
            "2026-12-04T16:00:00+05:30",
            title="Design Sync",
        )
    ]
    result = detect_conflicts(
        existing,
        start="2026-12-04T15:30:00+05:30",
        end="2026-12-04T16:30:00+05:30",
        time_zone="Asia/Kolkata",
        exclude_event_id="evt-self",
    )
    assert result.hasConflict is False


def test_fallback_to_next_day_when_full():
    existing = [
        make_event(
            "evt-full",
            "2026-12-04T09:00:00+05:30",
            "2026-12-04T18:00:00+05:30",
            title="Full Day Workshop",
        )
    ]
    result = detect_conflicts(
        existing,
        start="2026-12-04T11:00:00+05:30",
        end="2026-12-04T12:00:00+05:30",
        time_zone="Asia/Kolkata",
    )
    assert result.hasConflict is True
    assert len(result.suggestedSlots) >= 2
    assert all(slot.sameDay is False for slot in result.suggestedSlots)


def test_invalid_range_and_timezone():
    with pytest.raises(ValueError, match="strictly after"):
        detect_conflicts(
            [],
            start="2026-12-04T15:00:00+05:30",
            end="2026-12-04T15:00:00+05:30",
            time_zone="Asia/Kolkata",
        )

    with pytest.raises(ValueError, match="timezone"):
        detect_conflicts(
            [],
            start="2026-12-04T15:00:00+05:30",
            end="2026-12-04T16:00:00+05:30",
            time_zone="Invalid/Zone",
        )
