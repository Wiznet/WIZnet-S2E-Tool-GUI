# -*- coding: utf-8 -*-
"""TCP unicast(IP Address) 검색의 접속 가능 확인(tcp_probe) 지연 설정.

배경: unicast 검색은 설정 포트로 직접 TCP 연결을 시도해(tcp_probe, 제한 1.0초) 실패하면
"Network unreachable" 로 끝났다. 첫 접속이 느린 환경에서 거짓 실패가 났고, 반복 검색(retry)은
UDP broadcast 전용이라 도움이 되지 않았다. 그래서 확인 제한 시간(probe_timeout_sec)과
실패 후 다시 확인하기 전 대기(probe_retry_delay_sec)를 설정으로 열고, 소요 시간을 로그에 남긴다.
"""
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import device_search_config as dsc  # noqa: E402
from device_search_config import DeviceSearchConfig  # noqa: E402


def _bundled_tcp():
    with open(ROOT / "config" / "device_search_timing.default.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)["search"]["tcp"]


def _config(tmp_path, monkeypatch, user_yaml_text=None):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(dsc, "_resource_path", lambda rel: os.path.join(str(ROOT), rel))
    if user_yaml_text is not None:
        user_dir = tmp_path / ".wizconfig"
        user_dir.mkdir()
        (user_dir / "device_search_timing.yaml").write_text(user_yaml_text, encoding="utf-8")
    return DeviceSearchConfig()


# ── 설정 ────────────────────────────────────────────────────────────────

def test_defaults_in_code_and_bundled_yaml_agree():
    d = DeviceSearchConfig.get_defaults()["tcp"]
    b = _bundled_tcp()
    assert d["probe_timeout_sec"] == b["probe_timeout_sec"] == 3.0
    assert d["probe_retry_delay_sec"] == b["probe_retry_delay_sec"] == 1.0


def test_first_run_gets_defaults(tmp_path, monkeypatch):
    cfg = _config(tmp_path, monkeypatch)
    assert cfg.get_tcp_probe_timeout() == 3.0
    assert cfg.get_tcp_probe_retry_delay() == 1.0
    cur = cfg.get_current_values()
    assert cur["tcp_probe_timeout"] == 3.0
    assert cur["tcp_probe_retry_delay"] == 1.0


def test_old_user_config_without_new_keys_still_loads(tmp_path, monkeypatch):
    """새 키가 없는 예전 사용자 설정 파일도 기본값으로 채워져 읽혀야 한다."""
    text = (ROOT / "config" / "device_search_timing.default.yaml").read_text(encoding="utf-8")
    old = yaml.safe_load(text)
    old["search"]["tcp"].pop("probe_timeout_sec")
    old["search"]["tcp"].pop("probe_retry_delay_sec")
    cfg = _config(tmp_path, monkeypatch, yaml.safe_dump(old, allow_unicode=True))
    assert cfg.get_tcp_probe_timeout() == 3.0
    assert cfg.get_tcp_probe_retry_delay() == 1.0


def test_update_values_and_ranges(tmp_path, monkeypatch):
    cfg = _config(tmp_path, monkeypatch)
    cfg.update_config_values({"tcp_probe_timeout": 5.0, "tcp_probe_retry_delay": 0.0})
    assert cfg.get_tcp_probe_timeout() == 5.0
    assert cfg.get_tcp_probe_retry_delay() == 0.0


@pytest.mark.parametrize("key,bad", [
    ("tcp_probe_timeout", 0.4), ("tcp_probe_timeout", 10.5),
    ("tcp_probe_retry_delay", -0.1), ("tcp_probe_retry_delay", 5.5),
])
def test_out_of_range_is_rejected(tmp_path, monkeypatch, key, bad):
    """범위 밖 값은 거부(False)되고 기존 값이 그대로 남는다 — update_config_values 의 규약."""
    cfg = _config(tmp_path, monkeypatch)
    before = (cfg.get_tcp_probe_timeout(), cfg.get_tcp_probe_retry_delay())
    assert cfg.update_config_values({key: bad}) is False
    assert (cfg.get_tcp_probe_timeout(), cfg.get_tcp_probe_retry_delay()) == before


# ── 동작 (_probe_unicast_port) ──────────────────────────────────────────

@pytest.fixture
def win(qapp):
    import main_gui
    w = main_gui.WIZWindow()
    yield w
    w.close()


class _Probe:
    """tcp_probe 대역: 미리 정한 결과를 차례로 돌려주고 받은 인자를 기록한다."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def __call__(self, ip, port, timeout=1.0):
        self.calls.append((ip, port, timeout))
        return self.results.pop(0)


@pytest.fixture
def patched(monkeypatch):
    import main_gui
    sleeps = []
    monkeypatch.setattr(main_gui.time, "sleep", lambda s: sleeps.append(s))

    def install(results):
        probe = _Probe(results)
        monkeypatch.setattr(main_gui, "tcp_probe", probe)
        return probe
    return install, sleeps


def _set(win, timeout=1.0, delay=1.0, reboot_delay=1.5):
    tcp = win.timing_config.config["search"]["tcp"]
    tcp["probe_timeout_sec"] = timeout
    tcp["probe_retry_delay_sec"] = delay
    win.timing_config.config["search"]["phase3"]["post_apply_reboot_delay_sec"] = reboot_delay
    win._reboot_grace_until = 0.0


def test_first_probe_ok_no_wait(win, patched):
    install, sleeps = patched
    probe = install([0])
    _set(win)
    assert win._probe_unicast_port("10.0.0.5", 50001) == 0
    assert len(probe.calls) == 1 and sleeps == []


def test_probe_timeout_setting_is_passed_through(win, patched):
    install, _ = patched
    probe = install([0])
    _set(win, timeout=2.5)
    win._probe_unicast_port("10.0.0.5", 50001)
    assert probe.calls[0] == ("10.0.0.5", 50001, 2.5)


def test_first_fails_second_ok_after_configured_delay(win, patched):
    """이번 증상: 첫 확인은 실패(unreachable), 기다렸다가 다시 하면 성공."""
    install, sleeps = patched
    probe = install([1, 0])
    _set(win, delay=2.0)
    assert win._probe_unicast_port("10.0.0.5", 50001) == 0
    assert len(probe.calls) == 2 and sleeps == [2.0]


def test_both_fail_reports_unreachable(win, patched):
    install, sleeps = patched
    probe = install([1, 1])
    _set(win)
    assert win._probe_unicast_port("10.0.0.5", 50001) == 1
    assert len(probe.calls) == 2 and sleeps == [1.0]


def test_delay_zero_keeps_the_old_single_probe(win, patched):
    """대기 0 = 다시 확인하지 않는다(예전 동작)."""
    install, sleeps = patched
    probe = install([1])
    _set(win, delay=0.0)
    assert win._probe_unicast_port("10.0.0.5", 50001) == 1
    assert len(probe.calls) == 1 and sleeps == []


def test_reboot_grace_uses_reboot_delay_and_is_cleared(win, patched):
    """Apply 직후 유예 구간은 예전처럼 post_apply_reboot_delay 를 쓰고, 한 번 쓰면 끝낸다."""
    import main_gui
    install, sleeps = patched
    probe = install([1, 0])
    _set(win, delay=0.0, reboot_delay=1.5)   # 일반 대기는 0 이어도 유예 구간은 재확인한다
    win._reboot_grace_until = main_gui.time.time() + 60
    assert win._probe_unicast_port("10.0.0.5", 50001) == 0
    assert len(probe.calls) == 2 and sleeps == [1.5]
    assert win._reboot_grace_until == 0.0


# ── 대기 시간을 조금씩 늘려 성공하는 지점 찾기 ──────────────────────────
#
# 실장비에서 "처음엔 unreachable, 시간이 지나면 접속된다"는 환경을 가상 시계로 모사한다.
# 대기(probe_retry_delay_sec)를 0 부터 0.5 초씩 늘려 가며 어느 값에서 처음 성공하는지 본다.
# 실제로 기다리지 않으므로 빠르다. 이 표가 기본 대기값을 정하는 근거가 된다.

class _VirtualClock:
    def __init__(self):
        self.now = 0.0


class _FakeTime:
    """main_gui.time 대역: time()/sleep() 만 가상 시계로 바꾸고 나머지는 진짜 time 모듈에 맡긴다."""

    def __init__(self, clock):
        self._clock = clock

    def time(self):
        return self._clock.now

    def sleep(self, seconds):
        self._clock.now += seconds

    def __getattr__(self, name):
        import time as real_time
        return getattr(real_time, name)


class _SlowHost:
    """검색 시작 후 ready_after 초가 지나야 접속되는 장치. 실패는 제한 시간만큼 걸린다."""

    def __init__(self, clock, ready_after):
        self.clock = clock
        self.ready_after = ready_after
        self.calls = 0

    def __call__(self, ip, port, timeout=1.0):
        self.calls += 1
        if self.clock.now >= self.ready_after:
            return 0
        self.clock.now += timeout
        return 1


def _succeeds(win, monkeypatch, *, ready_after, timeout, delay):
    import main_gui
    clock = _VirtualClock()
    host = _SlowHost(clock, ready_after)
    monkeypatch.setattr(main_gui, "time", _FakeTime(clock))
    monkeypatch.setattr(main_gui, "tcp_probe", host)
    _set(win, timeout=timeout, delay=delay)
    return win._probe_unicast_port("10.0.0.5", 50001) == 0


def _sweep(win, monkeypatch, *, ready_after, timeout=1.0, step=0.5, max_delay=5.0):
    """대기를 0, step, 2*step … max_delay 로 늘려 가며 {대기: 성공 여부} 를 돌려준다."""
    result = {}
    delay = 0.0
    while delay <= max_delay + 1e-9:
        result[round(delay, 1)] = _succeeds(
            win, monkeypatch, ready_after=ready_after, timeout=timeout, delay=delay)
        delay += step
    return result


def _first_success(sweep):
    return next((d for d, ok in sweep.items() if ok), None)


@pytest.mark.parametrize("ready_after,timeout,expected", [
    (0.0, 1.0, 0.0),    # 처음부터 접속되면 대기 0 에서 이미 성공(재확인 불필요)
    (2.0, 1.0, 1.0),    # 첫 확인 1.0초 실패 → 1.0초 기다려 2.0초 시점에 재확인
    (3.5, 1.0, 2.5),
    (2.0, 2.0, 0.5),    # 확인 제한 시간을 늘리면 필요한 대기가 줄어든다(둘이 맞바뀐다)
])
def test_sweep_finds_the_smallest_delay_that_succeeds(win, patched, monkeypatch, ready_after, timeout, expected):
    sweep = _sweep(win, monkeypatch, ready_after=ready_after, timeout=timeout)
    assert _first_success(sweep) == expected, sweep


def test_sweep_is_monotonic_once_it_succeeds_longer_delays_succeed_too(win, patched, monkeypatch):
    sweep = _sweep(win, monkeypatch, ready_after=2.5)
    first = _first_success(sweep)
    assert first is not None
    assert all(ok for d, ok in sweep.items() if d >= first), sweep
    assert not any(ok for d, ok in sweep.items() if d < first), sweep


def test_sweep_reports_none_when_the_host_needs_longer_than_the_range(win, patched, monkeypatch):
    """설정 범위(최대 5초)로도 못 닿는 장치는 성공 지점이 없다 — 대기를 늘리는 것만으로는 안 된다."""
    sweep = _sweep(win, monkeypatch, ready_after=10.0)
    assert _first_success(sweep) is None, sweep
