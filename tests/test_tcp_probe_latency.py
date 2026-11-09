# -*- coding: utf-8 -*-
"""tcp_probe 접속 지연 측정 (최단·최장·평균).

넉넉한 제한 시간을 주고 여러 번 접속해 "느릴 뿐 결국 접속되는" 장치의 실제 지연을 잰다.
통계 계산은 가상 시계로 결정적으로 시험하고, 실장치 측정은 환경변수를 줄 때만 돈다:

    WIZ_PROBE_HOST=192.168.7.21 WIZ_PROBE_PORT=5001 uv run pytest tests/test_tcp_probe_latency.py -s

(-s 를 붙여야 보고서가 화면에 나온다. 환경변수가 없으면 실장치 시험은 건너뛴다.)
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from net_reachability import format_probe_report, measure_tcp_probe  # noqa: E402


class _Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def _scripted(clock, steps):
    """steps = [(결과 rc, 걸린 초), …] 를 차례로 재현하는 tcp_probe 대역."""
    steps = list(steps)
    seen = []

    def probe(ip, port, timeout):
        rc, took = steps.pop(0)
        seen.append(timeout)
        clock.now += took
        return rc
    probe.seen = seen
    return probe


def test_min_max_mean_over_successes():
    clock = _Clock()
    probe = _scripted(clock, [(0, 0.010), (0, 0.030), (0, 0.020)])
    stats = measure_tcp_probe("10.0.0.5", 50001, trials=3, interval=0,
                              probe=probe, clock=clock)
    assert stats["ok"] == 3 and stats["fail"] == 0
    assert stats["min_ms"] == pytest.approx(10.0)
    assert stats["max_ms"] == pytest.approx(30.0)
    assert stats["mean_ms"] == pytest.approx(20.0)


def test_failures_are_counted_but_excluded_from_the_time_stats():
    """실패는 제한 시간에 걸린 값이라 지연이 아니다 — 시간 통계에서 뺀다."""
    clock = _Clock()
    probe = _scripted(clock, [(0, 0.100), (1, 5.000), (0, 0.300)])
    stats = measure_tcp_probe("10.0.0.5", 50001, trials=3, interval=0,
                              probe=probe, clock=clock)
    assert stats["ok"] == 2 and stats["fail"] == 1
    assert stats["max_ms"] == pytest.approx(300.0)      # 5000ms 실패가 섞이지 않는다
    assert stats["mean_ms"] == pytest.approx(200.0)
    assert [ok for ok, _ in stats["samples"]] == [True, False, True]


def test_no_success_gives_none_stats():
    clock = _Clock()
    probe = _scripted(clock, [(1, 5.0), (1, 5.0)])
    stats = measure_tcp_probe("10.0.0.5", 50001, trials=2, interval=0,
                              probe=probe, clock=clock)
    assert stats["ok"] == 0
    assert stats["min_ms"] is stats["max_ms"] is stats["mean_ms"] is None
    assert "통계를 낼 수 없다" in format_probe_report("10.0.0.5", 50001, stats)


def test_generous_timeout_and_interval_are_used():
    clock = _Clock()
    sleeps = []
    probe = _scripted(clock, [(0, 0.01)] * 3)
    measure_tcp_probe("10.0.0.5", 50001, trials=3, timeout=5.0, interval=0.5,
                      probe=probe, clock=clock, sleep=sleeps.append)
    assert probe.seen == [5.0, 5.0, 5.0]
    assert sleeps == [0.5, 0.5]            # 마지막 시도 뒤에는 쉬지 않는다


def test_report_has_the_three_numbers_and_each_trial():
    clock = _Clock()
    probe = _scripted(clock, [(0, 0.010), (1, 5.0), (0, 0.030)])
    stats = measure_tcp_probe("10.0.0.5", 50001, trials=3, interval=0,
                              probe=probe, clock=clock)
    text = format_probe_report("10.0.0.5", 50001, stats)
    assert "2/3 성공" in text and "실패 1" in text
    assert "최단 10.0 ms" in text and "최장 30.0 ms" in text and "평균 20.0 ms" in text
    assert "ok 10ms" in text and "FAIL 5000ms" in text and "ok 30ms" in text


@pytest.mark.skipif(not os.environ.get("WIZ_PROBE_HOST"),
                    reason="실장치 측정: WIZ_PROBE_HOST(, WIZ_PROBE_PORT) 환경변수를 주면 돈다")
def test_live_device_latency_report():
    host = os.environ["WIZ_PROBE_HOST"]
    port = int(os.environ.get("WIZ_PROBE_PORT", "5001"))
    trials = int(os.environ.get("WIZ_PROBE_TRIALS", "10"))
    stats = measure_tcp_probe(host, port, trials=trials, timeout=5.0, interval=0.5)
    print("\n" + format_probe_report(host, port, stats))
    assert stats["trials"] == trials          # 측정 도구 시험이다 — 접속 성공 여부는 단정하지 않는다
