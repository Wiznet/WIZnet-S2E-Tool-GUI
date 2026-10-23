#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""장치를 바꿔 고를 때 앞 장치의 화면이 남는 결함 2건을 고정한다 (2026-10-23 재현).

- BUG-W550-STALE-WIDGETS: WIZ550 분기(`get_clicked_devinfo`)는 `general_tab_config()` 만 부르고
  `object_config()` 를 돌지 않는다. 그래서 같은 WIZ550SR 인데 앞에 고른 장치에 따라
  TCP timeout 상자·Status pin·User I/O 탭이 달라진다.
- BUG-USERIO-TAB-STALE-107: `general_tab_config()` 는 IO 기종도 보안 기종도 아닌 장치
  (WIZ107SR/108SR)에서 User I/O 탭을 떼지 않는다. 750 다음 107 을 고르면 탭이 남는다.

두 결함 테스트는 `xfail(strict=True)` 다. 고치면 XPASS 로 실패하니 그때 표시를 뗀다.

사용자가 표의 행을 고를 때와 같은 경로를 탄다: 검색이 채우는 목록·표 행 → `selectRow`
(→ `selected_devinfo`) → `dev_clicked`. 표 행이나 `vr_list`/`st_list` 를 빠뜨리면
`curr_ver`/`curr_st` 가 비어 `object_config_for_device` 가 첫 줄에서 빠져나가 결과가 무의미해진다
(재현 중 실제로 겪었다). 그래서 `test_harness_*` 가 경로가 살아 있는지 먼저 확인한다.

WIZ550 은 실제 UDP 대신 가짜 장치(`FakeWiz550Device.build_reply`)가 만든 바이트를 툴의
파서(`_parse_discovery_reply`, `_parse_get_info_reply`)에 넣는다 — 포트 6550 을 잡지 않는다.
"""
import pytest
from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QTableWidgetItem

from tests.fake_segcp_device import FakeSegcpDevice, mac_to_bytes, profile_from_spec
from tests.fake_wiz550_device import FakeWiz550Device
from WIZ550MSGHandler import (
    _build_discovery_all, _build_get_info, _parse_discovery_reply, _parse_get_info_reply,
)
from WIZMakeCMD import WIZMakeCMD
from WIZMSGHandler import parse_reply_lines

SEGCP = {
    "WIZ750SR": ("00:08:DC:AA:00:01", "1.4.5"),
    "WIZ107SR": ("00:08:DC:AA:00:02", "4.06"),
    "W55RP20-S2E": ("00:08:DC:AA:00:03", "1.2.4"),
}
MAC550 = "00:08:DC:55:00:01"
FAKE550 = FakeWiz550Device("WIZ550SR", mac=MAC550)


class _StubGetter(QObject):
    """WIZ550Getter 대신 — 소켓 없이 가짜 장치의 GET_INFO 응답을 툴 파서로 돌려준다."""
    get_done = pyqtSignal(dict)

    def __init__(self, target_mac, device_type, iface_ip="", timeout=5.0):
        super().__init__()
        self.target_mac, self.device_type = target_mac, device_type

    def start(self):
        reply = FAKE550.build_reply(_build_get_info(self.target_mac))
        self.get_done.emit(_parse_get_info_reply(reply, self.device_type))


def _wire_search(name, mac, ver):
    """설정툴이 만드는 검색 요청을 가짜 장치에 그대로 보내 응답을 파싱한다."""
    dev = FakeSegcpDevice(profile_from_spec(name, mac=mac, fw_version=ver), mac=mac,
                          validate_with_spec=name)
    data = {}
    for chunk in WIZMakeCMD().search_chunks(mac, " ", name, ver, "OPEN"):
        body = b"".join(c.encode() + b"\r\n" for c, _ in chunk[2:])
        reply = dev.build_reply(b"MA" + mac_to_bytes(mac) + b"\r\nPW \r\n" + body)
        assert reply, name
        data.update(parse_reply_lines(reply))
    return data


def _add_row(win, mac, name, ver, st):
    """검색이 남기는 표 행·목록을 같은 순서로 채운다 (_merge_wiz550_results 와 같은 형식)."""
    row = win.list_device.rowCount()
    win.list_device.insertRow(row)
    for col, text in ((0, mac), (1, name), (2, ver)):
        win.list_device.setItem(row, col, QTableWidgetItem(text))
    win.dev_data[mac] = [name, ver, st]
    win.mac_list.append(mac.encode())
    win.mn_list.append(name)
    win.vr_list.append(ver.encode())
    win.st_list.append(st.encode())
    win.mode_list.append(b"0")
    win.detected_list.append(True)


@pytest.fixture
def win(qapp, monkeypatch):
    import main_gui
    monkeypatch.setattr(main_gui, "WIZ550Getter", _StubGetter)
    w = main_gui.WIZWindow()
    for name, (mac, ver) in SEGCP.items():
        data = _wire_search(name, mac, ver)
        w.dev_profile[mac] = data
        _add_row(w, mac, data.get("MN", name), data.get("VR", ver), data.get("ST", "OPEN"))
    found = _parse_discovery_reply(FAKE550.build_reply(_build_discovery_all()))
    assert found and found["mac"].upper() == MAC550
    w._merge_wiz550_results([found])
    w.mac550 = found["mac"]
    yield w
    w.close()


def _select(win, name):
    mac = win.mac550 if name == "WIZ550SR" else SEGCP[name][0]
    win.list_device.clearSelection()
    win.curr_dev = None
    row = next(r for r in range(win.list_device.rowCount())
               if win.list_device.item(r, 0).text().upper() == mac.upper())
    win.list_device.selectRow(row)
    win.dev_clicked()
    assert win.curr_dev == name, f"선택 경로가 장치 이름을 못 잡음: {win.curr_dev!r}"


def _screen(win):
    tabs = [win.generalTab.widget(i).objectName() for i in range(win.generalTab.count())]
    return {
        "tabs": tabs,
        "tcp_timeoutbox_hidden": win.tcp_timeoutbox.isHidden(),
        "status_radio_hidden": win.radiobtn_group_s0.isHidden(),
        "status_dtrdsr_hidden": win.group_dtrdsr.isHidden(),
    }


# ── 경로 확인 (결함과 무관하게 항상 통과해야 한다) ───────────────────────

def test_harness_applies_per_device_widgets(win):
    """107 은 TCP timeout·Status pin 을 숨기고 750 은 보인다 — 위젯 설정이 실제로 돈다는 뜻."""
    _select(win, "WIZ107SR")
    s107 = _screen(win)
    assert s107["tcp_timeoutbox_hidden"] and s107["status_radio_hidden"]
    _select(win, "WIZ750SR")
    s750 = _screen(win)
    assert not s750["tcp_timeoutbox_hidden"] and not s750["status_radio_hidden"]
    assert "userio_tab" in s750["tabs"]


def test_harness_wiz550_first_selection_has_no_userio_tab(win):
    _select(win, "WIZ550SR")
    assert "userio_tab" not in _screen(win)["tabs"]


# ── 결함 ──────────────────────────────────────────────────────────────

@pytest.mark.xfail(strict=True, reason="BUG-W550-STALE-WIDGETS: WIZ550 분기가 object_config 를 안 돈다")
@pytest.mark.parametrize("before", ["WIZ750SR", "WIZ107SR", "W55RP20-S2E"])
def test_wiz550_screen_does_not_depend_on_previous_device(win, before):
    _select(win, "WIZ550SR")
    baseline = _screen(win)
    _select(win, before)
    _select(win, "WIZ550SR")
    assert _screen(win) == baseline


@pytest.mark.xfail(strict=True, reason="BUG-USERIO-TAB-STALE-107: 비IO·비보안 기종에서 User I/O 탭을 안 뗀다")
def test_wiz107_after_wiz750_has_no_userio_tab(win):
    _select(win, "WIZ107SR")
    assert "userio_tab" not in _screen(win)["tabs"]
    _select(win, "WIZ750SR")
    _select(win, "WIZ107SR")
    assert "userio_tab" not in _screen(win)["tabs"]
