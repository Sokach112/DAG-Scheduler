import datetime

from dag_scheduler import CPMScheduler, Event, Plan
from dag_scheduler.parallel import ParallelScheduler
from dag_scheduler.work_calendar import WorkCalendar

TZ = datetime.timezone(datetime.timedelta(hours=8))
# Friday 20 Nov 2026 09:00
ORIGIN = datetime.datetime(2026, 11, 20, 9, 0, tzinfo=TZ)


def dt(day: int, hour: int = 9, minute: int = 0):
    return datetime.datetime(2026, 11, day, hour, minute, tzinfo=TZ)


def event(eid="A", duration=60, start=None, deadline=None):
    return Event(
        eid=eid, description=eid, duration=duration, priority=1,
        start=start or ORIGIN,
        deadline=deadline or dt(30, 23, 59),
    )


def test_calendar_add_skips_weekend():
    cal = WorkCalendar(ORIGIN, skip_weekends=True)
    # Friday 09:00 + 2880 working minutes = Tuesday 09:00
    end = cal.add_working(0, 2880)
    assert cal._local(end) == dt(24)


def test_calendar_skips_holiday():
    cal = WorkCalendar(
        ORIGIN, skip_weekends=True, holidays=["2026-11-23"])
    end = cal.add_working(0, 2880)
    assert cal._local(end) == dt(25)


def test_calendar_start_on_weekend_rolls_to_monday():
    cal = WorkCalendar(ORIGIN, skip_weekends=True)
    saturday = cal._linear_offset(dt(21))
    monday = cal._linear_offset(dt(23))
    assert cal.ceil_to_working(saturday) == monday


def test_cpm_uses_working_calendar():
    plan = Plan(
        [event("A", duration=2880)], ORIGIN, skip_weekends=True)
    CPMScheduler(plan).run()
    a = plan.index["A"]
    assert plan.to_datetime(a.eft) == dt(24)


def test_parallel_scheduler_uses_working_calendar():
    plan = Plan(
        [event("A", duration=2880)], ORIGIN, skip_weekends=True)
    CPMScheduler(plan).run()
    result = ParallelScheduler(plan, workers=1).run()
    finish = plan.to_datetime(result.end["A"])
    assert finish == dt(24)


def test_cpm_slack_respects_holiday_calendar():
    plan = Plan(
        [event("A", duration=2880, deadline=dt(25, 9))],
        ORIGIN, skip_weekends=True, holidays=["2026-11-23"])
    CPMScheduler(plan).run()
    a = plan.index["A"]
    assert plan.to_datetime(a.eft) == dt(25, 9)
    assert a.slack == 0


def test_cpm_start_on_weekend_rolls_forward():
    plan = Plan(
        [event("A", duration=60, start=dt(21, 9))],
        ORIGIN, skip_weekends=True)
    CPMScheduler(plan).run()
    a = plan.index["A"]
    assert plan.to_datetime(a.est) == dt(23, 9)
    assert plan.to_datetime(a.eft) == dt(23, 10)


def test_custom_holiday_range():
    plan = Plan(
        [event("A", duration=2880)], ORIGIN,
        skip_weekends=True,
        holiday_ranges=[{"start": "2026-11-23", "end": "2026-11-24"}])
    CPMScheduler(plan).run()
    assert plan.to_datetime(plan.index["A"].eft) == dt(26, 9)


def test_china_default_holidays_and_makeup_workday():
    origin = datetime.datetime(2026, 1, 1, 9, 0, tzinfo=TZ)
    plan = Plan(
        [event("A", duration=60, start=origin,
               deadline=datetime.datetime(2026, 1, 10, tzinfo=TZ))],
        origin, skip_weekends=True, default_holidays=True)
    CPMScheduler(plan).run()
    a = plan.index["A"]
    # Jan 1-3 are holidays; Jan 4 (Sunday) is an official make-up workday.
    assert plan.to_datetime(a.est) == datetime.datetime(
        2026, 1, 4, 9, 0, tzinfo=TZ)
    assert plan.to_datetime(a.eft) == datetime.datetime(
        2026, 1, 4, 10, 0, tzinfo=TZ)


def test_default_holidays_for_2025_and_2027():
    # 2025: New Year is one day, so Jan 2 is the first workday.
    origin = datetime.datetime(2025, 1, 1, 9, 0, tzinfo=TZ)
    plan = Plan(
        [event("A", duration=60, start=origin,
               deadline=datetime.datetime(2025, 1, 10, tzinfo=TZ))],
        origin, skip_weekends=True, default_holidays=True)
    CPMScheduler(plan).run()
    assert plan.to_datetime(plan.index["A"].est) == datetime.datetime(
        2025, 1, 2, 9, 0, tzinfo=TZ)

    # 2027: New Year is Jan 1-3, so Jan 4 is the first workday.
    origin = datetime.datetime(2027, 1, 1, 9, 0, tzinfo=TZ)
    plan = Plan(
        [event("A", duration=60, start=origin,
               deadline=datetime.datetime(2027, 1, 10, tzinfo=TZ))],
        origin, skip_weekends=True, default_holidays=True)
    CPMScheduler(plan).run()
    assert plan.to_datetime(plan.index["A"].est) == datetime.datetime(
        2027, 1, 4, 9, 0, tzinfo=TZ)


def test_default_makeup_workday_2027():
    origin = datetime.datetime(2027, 1, 31, 9, 0, tzinfo=TZ)  # Sunday
    plan = Plan(
        [event("A", duration=60, start=origin,
               deadline=datetime.datetime(2027, 2, 10, tzinfo=TZ))],
        origin, skip_weekends=True, default_holidays=True)
    CPMScheduler(plan).run()
    a = plan.index["A"]
    assert plan.to_datetime(a.est) == origin
    assert plan.to_datetime(a.eft) == origin + datetime.timedelta(hours=1)
