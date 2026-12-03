"""Bidirectional relay for the VPN preview's private and published listeners."""
from __future__ import annotations

import argparse
import selectors
import socket
import socketserver


class Listener(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def forward(client: socket.socket, target: tuple[str, int], *, idle_timeout: int = 90, half_close: bool = False):
    try:
        with socket.create_connection(target, timeout=5) as upstream:
            upstream.settimeout(30)
            client.settimeout(30)
            with selectors.DefaultSelector() as selector:
                selector.register(client, selectors.EVENT_READ, upstream)
                selector.register(upstream, selectors.EVENT_READ, client)
                while selector.get_map() and (events := selector.select(timeout=idle_timeout)):
                    for key, _ in events:
                        payload = key.fileobj.recv(65536)
                        if payload:
                            key.data.sendall(payload)
                        elif half_close:
                            selector.unregister(key.fileobj)
                            key.data.shutdown(socket.SHUT_WR)
                        else:
                            return
    except OSError:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("listen_port", type=int)
    parser.add_argument("target_host")
    parser.add_argument("target_port", type=int)
    args = parser.parse_args()

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            forward(self.request, (args.target_host, args.target_port), idle_timeout=300, half_close=True)

    with Listener(("0.0.0.0", args.listen_port), Handler) as listener:
        listener.serve_forever()


if __name__ == "__main__":
    main()
