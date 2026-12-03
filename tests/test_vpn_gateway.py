from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import threading
import time
import urllib.request

import pytest

import vpn_enrollment
import vpn_gateway
import vpn_runtime
from vpn_gateway import Gateway


@contextmanager
def backend(body: bytes):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def request_through(gateway):
    server, client = socket.socketpair()
    with server, client:
        client.settimeout(5)
        thread = threading.Thread(target=gateway.handle, args=(server,), daemon=True)
        thread.start()
        try:
            client.sendall(b"GET http://preview.invalid/ HTTP/1.1\r\nHost: preview.invalid\r\n\r\n")
            with client.makefile("rb") as stream:
                status = stream.readline()
                headers = {}
                while line := stream.readline().strip():
                    key, value = line.split(b":", 1)
                    headers[key.lower()] = value.strip()
                return status, stream.read(int(headers[b"content-length"]))
        finally:
            client.shutdown(socket.SHUT_RDWR)
            thread.join(timeout=5)


def test_gateway_blocks_instead_of_falling_back_when_protected_path_fails(monkeypatch):
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda _host: False)
    with backend(b"direct") as direct, backend(b"192.0.2.8") as protected:
        gateway = Gateway(protected, direct, "http://preview.invalid/", requested=False)
        assert request_through(gateway)[1] == b"direct"
        gateway.select(True)
        assert b"503" in request_through(gateway)[0]
        gateway.check()
        assert gateway.status()["gateway_healthy"]
        assert request_through(gateway)[1] == b"192.0.2.8"

    gateway.check()
    assert gateway.status()["gateway_failed_checks"] == 1
    assert b"503" in request_through(gateway)[0]
    with backend(b"192.0.2.9") as recovered:
        gateway.protected = recovered
        gateway.check()
        assert gateway.status()["gateway_failed_checks"] == 0
        assert request_through(gateway)[1] == b"192.0.2.9"


def test_monitor_checks_and_recovers_without_a_playback_request(monkeypatch):
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda _host: False)

    def wait_for(gateway, healthy):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = gateway.status()
            if state["gateway_healthy"] is healthy and (healthy or state["gateway_failed_checks"]):
                return
            time.sleep(0.02)
        raise AssertionError("Gateway monitor did not report the expected state")

    with backend(b"192.0.2.8") as protected:
        gateway = Gateway(protected, protected, "http://preview.invalid/", requested=False)
        worker = threading.Thread(target=gateway.monitor, daemon=True)
        worker.start()
        first_check = False
        try:
            wait_for(gateway, True)
            first_check = True
        finally:
            if not first_check:
                gateway.closed.set()
                gateway.wake.set()
                worker.join(timeout=5)
    try:
        gateway.wake.set()
        wait_for(gateway, False)
        with backend(b"192.0.2.9") as recovered:
            gateway.protected = recovered
            gateway.wake.set()
            wait_for(gateway, True)
            assert gateway.status()["gateway_egress"] == "192.0.2.9"
    finally:
        gateway.closed.set()
        gateway.wake.set()
        worker.join(timeout=5)


def test_enabling_settings_without_a_profile_keeps_direct_routing(tmp_path, monkeypatch):
    gateway = Gateway('http://tunnel:8888', 'http://direct:8888', 'https://example.test', False)
    gateway.set_profile_available(False)
    monkeypatch.setattr(vpn_gateway, 'instance', lambda: gateway)
    monkeypatch.setattr(vpn_enrollment, 'available', lambda: True)
    db = tmp_path / 'picker.db'

    state = vpn_runtime.set_enabled(db, True)
    assert state['enabled'] and state['profile_service_ready']
    assert not state['configured'] and not state['desired_on']
    assert not vpn_runtime.protection_missing(db)
    with pytest.raises(ValueError, match='Add and verify a WireGuard profile'):
        vpn_runtime.request_control(db, True)
