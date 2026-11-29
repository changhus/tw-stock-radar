import time
from radar.timer import LiveSpinnerTimer, format_duration


def test_format_duration_mmss_and_hhmmss():
    assert format_duration(0) == "00:00"
    assert format_duration(65.4) == "01:05"
    assert format_duration(3661) == "01:01:01"


def test_live_spinner_timer_tracks_elapsed_cleanly():
    with LiveSpinnerTimer("測試步驟", timeout_sec=30, interval_sec=0.05, enabled=False) as t:
        time.sleep(0.06)
    assert t.elapsed_sec >= 0.05
