"""Picker-side proxy selection and independent gateway checks for the 9998 preview."""
from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import socketserver
import threading
import time
import urllib.error
import urllib.request
from tcp_relay import Listener, forward


def enabled() -> bool:
    port = os.environ.get("M3U_PORT")
    return (port in {"9998", "9999"} and os.environ.get("M3U_VPN_GATEWAY") == "1") or (
        port == "9998" and os.environ.get("M3U_VPN_GATEWAY_PREVIEW") == "1"
    )


class Gateway:
    def __init__(self, protected: str, direct: str, probe_url: str, requested: bool):
        self.protected = protected
        self.direct = direct
        self.probe_url = probe_url
        self.requested = requested
        self.profile_available = True
        self.healthy = False
        self.last_check = None
        self.last_success = None
        self.egress = None
        self.error = "Waiting for the first gateway check"
        self.failures = 0
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.closed = threading.Event()
        self.connections: set[socket.socket] = set()

    def _disconnect(self):
        for connection in self.connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def select(self, enabled: bool):
        with self.lock:
            if self.requested != enabled:
                self.requested = enabled
                self._disconnect()
                self.wake.set()

    def status(self) -> dict:
        with self.lock:
            return {
                "gateway_healthy": self.healthy,
                "gateway_profile_available": self.profile_available,
                "gateway_last_check_at": self.last_check,
                "gateway_last_success_at": self.last_success,
                "gateway_error": self.error,
                "gateway_failed_checks": self.failures,
                "gateway_egress": self.egress if self.healthy else None,
            }

    def probe_egress(self, proxy: str) -> str:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        with opener.open(self.probe_url, timeout=4) as response:
            return str(ipaddress.ip_address(response.read(128).decode("ascii").strip()))

    def set_profile_available(self, available: bool):
        with self.lock:
            if self.profile_available == available:
                return
            self.profile_available = available
            self.healthy = False
            self.failures = 0
            self.error = "Waiting for the first gateway check" if available else "Waiting for a WireGuard profile"
            if self.requested:
                self._disconnect()
            self.wake.set()

    def check(self):
        if not self.profile_available:
            return
        try:
            egress = self.probe_egress(self.protected)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                reason = f"HTTP {exc.code}"
            else:
                cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
                reason = type(cause).__name__
            with self.lock:
                if not self.profile_available:
                    return
                if self.healthy and self.requested:
                    self._disconnect()
                self.healthy = False
                self.last_check = time.time()
                self.failures += 1
                self.error = f"Gateway check failed ({reason})"
        else:
            with self.lock:
                if not self.profile_available:
                    return
                self.healthy = True
                self.last_check = self.last_success = time.time()
                self.egress = egress
                self.error = ""
                self.failures = 0

    def monitor(self):
        while not self.closed.is_set():
            self.check()
            self.wake.wait(min(60, 5 * 2 ** min(self.failures, 4)) if self.failures else 15)
            self.wake.clear()

    def handle(self, client: socket.socket):
        with self.lock:
            if self.requested and not self.healthy:
                client.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                return
            proxy = self.protected if self.requested else self.direct
            self.connections.add(client)
        try:
            host, port = proxy.removeprefix("http://").rsplit(":", 1)
            forward(client, (host, int(port)))
        finally:
            with self.lock:
                self.connections.discard(client)


_GATEWAY: Gateway | None = None


def instance() -> Gateway | None:
    return _GATEWAY


def start(requested: bool):
    global _GATEWAY
    if not enabled() or _GATEWAY is not None:
        return
    gateway = Gateway(
        os.environ["M3U_VPN_PROTECTED_PROXY"],
        os.environ["M3U_VPN_DIRECT_PROXY"],
        os.environ.get("M3U_VPN_PROBE_URL", "https://api.ipify.org"),
        requested,
    )
    gateway.set_profile_available(False)

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            gateway.handle(self.request)

    proxy = Listener(("127.0.0.1", 9997), Handler)
    _GATEWAY = gateway
    threading.Thread(target=proxy.serve_forever, name="vpn-egress-proxy", daemon=True).start()
    threading.Thread(target=gateway.monitor, name="vpn-egress-monitor", daemon=True).start()
    return gateway
