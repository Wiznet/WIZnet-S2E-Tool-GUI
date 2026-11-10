# -*- coding: utf-8 -*-
"""TCP unicast 검색의 "Network unreachable" 재현 (한 세션만 받는 장치).

IP20 실측(2026-11-09): 세션을 닫은 직후 다시 접속하면 첫 SYN 이 거부되고 Windows 가 약 0.5초 뒤
다시 보내 ~510ms 에 접속된다. 장치가 세션을 푸는 데 0.5초를 넘기면 재전송도 거부되어 제한(1.0초)에
걸려 실패한다. 이 시험은 그 두 경우를 loopback 가짜 서버로 재현하고, 재확인 대기(probe_retry_delay_sec)가
실패를 구하는지 본다.

재전송 간격은 OS 동작이라 Windows 에서만 의미가 있다(다른 OS 는 거부가 즉시 돌아와 시간이 다르다).
"""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from net_reachability import tcp_probe  # noqa: E402
from tests.fake_single_session_tcp import FakeSingleSessionTcp  # noqa: E402

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="거부 후 SYN 재전송 간격(~0.5초)은 Windows 동작이다")

LIMIT = 1.0          # 현재 tcp_probe 제한 시간


def _previous_session_closed(port):
    """이전 검색이 남긴 세션: 접속했다가 닫는다. 이 시점부터 장치는 recover 초 동안 거부한다."""
    assert tcp_probe("127.0.0.1", port, 2.0) == 0


def _timed_probe(port, timeout=LIMIT):
    t = time.perf_counter()
    rc = tcp_probe("127.0.0.1", port, timeout)
    return rc, (time.perf_counter() - t) * 1000


@windows_only
def test_fast_recovery_costs_one_syn_retry_but_connects():
    """실장치와 같은 모양: 풀리는 데 0.2초 → 첫 SYN 거부, 0.5초 뒤 재전송으로 ~510ms 에 접속."""
    with FakeSingleSessionTcp(recover=0.2) as dev:
        _previous_session_closed(dev.port)
        rc, ms = _timed_probe(dev.port)
        assert rc == 0
        assert 400 < ms < 900, ms


@windows_only
def test_slow_recovery_reproduces_network_unreachable():
    """재현: 풀리는 데 0.8초 → 재전송(0.5초)도 거부, 제한 1.0초에 걸려 실패."""
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _previous_session_closed(dev.port)
        rc, ms = _timed_probe(dev.port)
        assert rc == 1, "느리게 풀리는 장치에서 첫 확인이 실패해야 한다(unreachable 재현)"
        assert ms >= 900, ms


@windows_only
def test_longer_probe_timeout_alone_also_connects():
    """제한을 늘리면(2.1초 이상) Windows 의 남은 재전송이 들어가 접속된다 — 다른 해결 후보."""
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _previous_session_closed(dev.port)
        rc, ms = _timed_probe(dev.port, timeout=3.0)
        assert rc == 0, ms


# ── 도구의 확인 경로(_probe_unicast_port)로 본다 ────────────────────────

@pytest.fixture
def win(qapp):
    import main_gui
    w = main_gui.WIZWindow()
    w._reboot_grace_until = 0.0
    yield w
    w.close()


def _configure(win, delay, timeout=LIMIT):
    tcp = win.timing_config.config["search"]["tcp"]
    tcp["probe_timeout_sec"] = timeout
    tcp["probe_retry_delay_sec"] = delay


@windows_only
def test_old_behavior_no_reprobe_reports_unreachable(win):
    """재확인 대기 0(예전 동작): 느리게 풀리는 장치에서 Network unreachable 이 된다."""
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _configure(win, delay=0.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 1


@windows_only
def test_reprobe_after_delay_recovers_the_search(win):
    """재확인 대기 1.0초: 첫 확인은 실패해도 기다린 뒤 다시 하면 장치가 풀려 있어 접속된다."""
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _configure(win, delay=1.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 0


@windows_only
def test_fast_device_needs_no_reprobe(win, monkeypatch):
    """풀리는 게 빠른 장치(0.2초)는 첫 확인(~510ms)에 성공 — 대기·재확인이 일어나지 않는다."""
    import main_gui
    sleeps = []
    with FakeSingleSessionTcp(recover=0.2) as dev:      # 서버가 뜬 뒤에 sleep 을 가로챈다
        monkeypatch.setattr(main_gui.time, "sleep", lambda s: sleeps.append(s))
        _configure(win, delay=1.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 0
    assert sleeps == []


@windows_only
def test_longer_probe_timeout_setting_alone_recovers(win):
    """설정 `Unicast Probe Timeout` 만 3.0초로 올리고 재확인 대기는 0 으로 둬도 접속된다.

    윈도우가 0.5초마다 SYN 을 다시 보내므로(최대 약 2초), 제한이 그보다 길면 장치가 늦게 풀려도
    재전송 중에 접속된다. 사용자가 설정 대화상자에서 이 값만 바꿔 시험하는 경로다.
    """
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _configure(win, delay=0.0, timeout=3.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 0


@windows_only
def test_default_timeout_alone_fails_where_longer_timeout_recovers(win):
    """같은 장치에서 제한만 다르게: 1.0초는 실패, 3.0초는 성공 — 설정이 실제로 먹는지 대조."""
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _configure(win, delay=0.0, timeout=1.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 1
    with FakeSingleSessionTcp(recover=0.8) as dev:
        _configure(win, delay=0.0, timeout=3.0)
        _previous_session_closed(dev.port)
        assert win._probe_unicast_port("127.0.0.1", dev.port) == 0
