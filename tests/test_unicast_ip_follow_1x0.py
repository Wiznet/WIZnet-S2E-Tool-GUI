#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WIZ1x0SR: TCP unicast 접속 IP(search_ipaddr)가 장치 IP 를 따라가는가.

`BUG-SEARCHIP-STALE-OTHERS` 의 1x0 부분. 1x0 프로파일은 IP 를 "ip" 키에 담는데
(WIZ1x0Profile.parse_imin), 접속 IP 를 맞추는 코드는 "LI"/"local_ip" 만 읽거나
1x0 경로에서 아예 부르지 않았다. 그래서 세 곳에서 접속 IP 가 옛 값에 남았다.

- Apply 성공 처리(_on_1x0_set_done)
- 목록에서 장치 클릭(get_clicked_devinfo 의 1x0 분기)
- broadcast 에서 TCP unicast 로 전환(_on_unicast_selected)

소켓 없이 설정툴의 실제 apply_1x0() → _on_1x0_set_done() 을 태운다.
WIZ1x0Setter 만 가짜로 갈아 끼워, FakeWiz1x0Device.build_reply() 가 만든 SETC 응답을
set_done 시그널로 돌려준다(SETT 바이트는 실제 build_sett() 결과 그대로).
"""
import pytest

from tests.fake_wiz1x0_device import FakeWiz1x0Device
from WIZ1x0Profile import build_sett, parse_imin

MAC = "00:08:DC:1A:00:01"
OLD_IP = "192.168.7.60"
NEW_IP = "192.168.7.99"


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for s in self.slots:
            s(*args)


def _make_fake_setter(device):
    """WIZ1x0Setter 대역: 받은 board_dict 를 SETT 로 만들어 장치에 먹이고 응답을 준다."""

    class FakeSetter:
        def __init__(self, target_ip, board_dict, iface_ip="", timeout=3.0):
            self.board_dict = board_dict
            self.set_done = _Signal()

        def start(self):
            reply = device.build_reply(build_sett(self.board_dict))
            if reply is None:
                self.set_done.emit(False, b"")
                return
            self.set_done.emit(True, reply)

    return FakeSetter


@pytest.fixture
def win(qapp, monkeypatch):
    import main_gui
    from PyQt5.QtWidgets import QMessageBox

    w = main_gui.WIZWindow()
    monkeypatch.setattr(w, "show_msgbox", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Ok)
    yield w
    w.close()


def _setup(win, monkeypatch, *, setc_carries_board=True, unicast=True):
    """검색으로 찾은 1x0 장치를 목록에서 골라 둔 상태를 만든다."""
    import main_gui
    from PyQt5.QtWidgets import QTableWidgetItem

    device = FakeWiz1x0Device(mac=MAC, board={"ip": OLD_IP},
                              setc_carries_board=setc_carries_board)
    monkeypatch.setattr(main_gui, "WIZ1x0Setter", _make_fake_setter(device))

    win.dev_profile[MAC] = parse_imin(device.build_reply(b"FIND"))
    win.list_device.setRowCount(1)
    win.list_device.setItem(0, 0, QTableWidgetItem(MAC))
    win.list_device.selectRow(0)

    if unicast:
        win.unicast_ip.setChecked(True)
    else:
        win.broadcast.setChecked(True)
    win.get_clicked_devinfo(MAC)
    win.search_ipaddr.setText(OLD_IP)
    return device


def _apply_new_ip(win):
    win.wiz1x0_localip.setText(NEW_IP)
    assert win.search_ipaddr.text() == OLD_IP, "타이핑이 접속 IP 를 미리 바꿨다"
    win.apply_1x0()


# ── 전제 고정 ─────────────────────────────────────────────────────────────

def test_premise_profile_uses_ip_key(win, monkeypatch):
    _setup(win, monkeypatch)
    prof = win.dev_profile[MAC]
    assert prof.get("_proto") == "wiz1x0"
    assert prof.get("ip") == OLD_IP
    assert "LI" not in prof and "local_ip" not in prof


def test_premise_device_took_new_ip(win, monkeypatch):
    device = _setup(win, monkeypatch)
    _apply_new_ip(win)
    assert device.board["ip"] == NEW_IP, "가짜 장치가 SETT 를 반영하지 않았다(시험 배선 오류)"
    assert win.dev_profile[MAC]["ip"] == NEW_IP


# ── Apply 뒤 ──────────────────────────────────────────────────────────────

def test_search_ip_follows_new_ip_after_apply(win, monkeypatch):
    _setup(win, monkeypatch)
    _apply_new_ip(win)
    assert win.search_ipaddr.text() == NEW_IP


def test_search_ip_follows_sent_ip_when_setc_has_no_board(win, monkeypatch):
    """SETC 응답에 BoardInfo 가 없으면 보낸 값으로 프로파일을 채운다 — 접속 IP 도 그 값."""
    _setup(win, monkeypatch, setc_carries_board=False)
    _apply_new_ip(win)
    assert win.dev_profile[MAC]["ip"] == NEW_IP
    assert win.search_ipaddr.text() == NEW_IP


def test_broadcast_mode_leaves_search_ip_alone_after_apply(win, monkeypatch):
    _setup(win, monkeypatch, unicast=False)
    _apply_new_ip(win)
    assert win.search_ipaddr.text() == OLD_IP


# ── 클릭과 전환 ───────────────────────────────────────────────────────────

def test_click_syncs_search_ip(win, monkeypatch):
    _setup(win, monkeypatch)
    win.search_ipaddr.setText("10.0.0.1")   # 다른 장치를 보던 흔적
    win.get_clicked_devinfo(MAC)
    assert win.search_ipaddr.text() == OLD_IP


def test_unicast_switch_syncs_search_ip(win, monkeypatch):
    _setup(win, monkeypatch, unicast=False)
    win.search_ipaddr.setText("10.0.0.1")
    win.unicast_ip.click()   # 사용자 클릭과 같은 경로(clicked 시그널)
    assert win.search_ipaddr.text() == OLD_IP
