"""Tests for the time window of the dynamic limit."""

from datetime import time

import pytest

from custom_components.ev_opticharge.core import window_step

OFF = (False, False)
BY_WINDOW = (True, True)
BY_HAND = (True, False)

DAY = (time(8), time(16))
NIGHT = (time(22), time(4))


@pytest.mark.parametrize(
    ("window", "previous", "now", "before", "after"),
    [
        pytest.param(DAY, time(7, 59, 55), time(8, 0, 5), OFF, BY_WINDOW, id="start"),
        pytest.param(DAY, time(7, 59, 50), time(8), OFF, BY_WINDOW, id="start-on-now"),
        pytest.param(DAY, time(8), time(8, 0, 10), OFF, OFF, id="start-only-once"),
        pytest.param(DAY, time(15, 59, 55), time(16, 0, 5), BY_WINDOW, OFF, id="end"),
        pytest.param(
            DAY, time(15, 59, 55), time(16, 0, 5), BY_HAND, BY_HAND, id="end-by-hand"
        ),
        pytest.param(
            DAY, time(7, 59, 55), time(8, 0, 5), BY_HAND, BY_HAND, id="start-already-on"
        ),
        pytest.param(DAY, time(12), time(12, 0, 10), OFF, OFF, id="off-by-hand-inside"),
        pytest.param(DAY, time(12), time(12), OFF, OFF, id="no-time-passed"),
        pytest.param(
            NIGHT, time(21, 59, 55), time(22, 0, 5), OFF, BY_WINDOW, id="night-start"
        ),
        pytest.param(
            NIGHT, time(23, 59, 55), time(0, 0, 5), BY_WINDOW, BY_WINDOW, id="midnight"
        ),
        pytest.param(
            NIGHT, time(3, 59, 55), time(4, 0, 5), BY_WINDOW, OFF, id="night-end"
        ),
        pytest.param(
            (time(0), time(4)),
            time(23, 59, 55),
            time(0, 0, 5),
            OFF,
            BY_WINDOW,
            id="start-at-midnight",
        ),
        pytest.param(NIGHT, time(21), time(5), OFF, OFF, id="whole-window-missed"),
        pytest.param(
            NIGHT, time(3), time(23), BY_HAND, BY_HAND, id="clock-far-behind-by-hand"
        ),
        pytest.param(DAY, time(7), time(17), OFF, OFF, id="start-then-end"),
        pytest.param(DAY, time(15), time(9), BY_WINDOW, BY_WINDOW, id="clock-back-18h"),
        pytest.param(NIGHT, time(3), time(9), BY_WINDOW, OFF, id="late-end"),
        pytest.param(
            NIGHT, time(2, 59, 55), time(2, 0, 5), OFF, OFF, id="clock-set-back"
        ),
        pytest.param(
            (time(8), time(8)),
            time(7, 59, 55),
            time(8, 0, 5),
            BY_HAND,
            BY_HAND,
            id="empty-window",
        ),
    ],
)
def test_window(window, previous, now, before, after):
    assert window_step(True, *window, now, previous, *before) == after


@pytest.mark.parametrize("before", [OFF, BY_WINDOW, BY_HAND])
@pytest.mark.parametrize(
    ("previous", "now"),
    [(time(7, 59, 55), time(8, 0, 5)), (time(15, 59, 55), time(16, 0, 5))],
)
def test_window_not_used(previous, now, before):
    assert window_step(False, *DAY, now, previous, *before) == before
