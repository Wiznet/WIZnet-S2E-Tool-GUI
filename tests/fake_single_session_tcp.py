# -*- coding: utf-8 -*-
"""한 번에 TCP 세션 하나만 받는 장치(IP20 등)의 가짜 서버.

실장치 측정(2026-11-09, IP20 192.168.7.26:50001)에서 확인한 동작을 loopback 에서 재현한다:
- 세션이 열려 있는 동안은 새 접속을 거부한다 (RST → WinError 10061).
- 세션을 닫은 뒤에도 `recover` 초 동안은 거부한다. 실장치는 0.2초 안에 풀려, 곧바로 다시
  접속하면 첫 SYN 이 거부되고 Windows 가 0.5초 뒤 다시 보내 약 510ms 에 접속됐다.
- `recover` 가 0.5초를 넘으면 재전송도 거부되어 tcp_probe 의 제한(1.0초)에 걸려 실패한다.
  → 고객이 본 "처음엔 Network unreachable, 다시 하면 접속" 의 후보 메커니즘.

거부는 서버 소켓을 닫아 두는 방식이다(포트가 닫혀 있으면 OS 가 RST 로 답한다).
"""
import socket
import threading
import time


class FakeSingleSessionTcp:
    def __init__(self, recover=0.2, bind="127.0.0.1"):
        self.recover = recover
        self.bind = bind
        probe = socket.socket()
        probe.bind((bind, 0))
        self.port = probe.getsockname()[1]
        probe.close()
        self.sessions = 0
        self._stop = threading.Event()
        self._thread = None

    def _listen(self):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((self.bind, self.port))
        s.listen(1)
        s.settimeout(0.05)
        return s

    def _serve(self):
        listener = self._listen()
        while not self._stop.is_set():
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            self.sessions += 1
            listener.close()                 # 세션 동안·해제 대기 동안 새 접속은 거부(RST)
            conn.settimeout(0.05)
            while not self._stop.is_set():
                try:
                    if conn.recv(16) == b"":
                        break
                except socket.timeout:
                    continue
                except OSError:
                    break
            conn.close()
            self._stop.wait(self.recover)
            if self._stop.is_set():
                return
            listener = self._listen()
        listener.close()

    def start(self):
        self._thread = threading.Thread(target=self._serve, daemon=True, name="fake-single-session")
        self._thread.start()
        time.sleep(0.15)            # 리스너가 뜰 시간
        return self

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
