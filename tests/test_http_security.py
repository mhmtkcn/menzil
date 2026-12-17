import ipaddress
import socket
import threading
import time
import unittest
from unittest.mock import patch
import menzil

class HTTPSecurity(unittest.TestCase):
    def test_proxy_trust(self):
        proxies = [ipaddress.ip_network("127.0.0.1/32")]
        self.assertEqual(menzil.visitor_address("203.0.113.1", "8.8.8.8", proxies), "203.0.113.1")
        self.assertEqual(menzil.visitor_address("127.0.0.1", "8.8.8.8", []), "127.0.0.1")
        self.assertEqual(menzil.visitor_address("127.0.0.1", "8.8.8.8", proxies), "8.8.8.8")
        self.assertEqual(menzil.visitor_address("127.0.0.1", "invalid", proxies), "127.0.0.1")
    def test_connection_cap(self):
        with patch.object(menzil, "HTTP_CONNECTIONS", 1):
            server = menzil.BoundedHTTPServer(("127.0.0.1", 0), menzil.Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with socket.create_connection(server.server_address, timeout=2) as held:
                deadline = time.monotonic() + 2
                while server.connections.acquire(blocking=False):
                    server.connections.release()
                    if time.monotonic() > deadline:
                        self.fail("connection not admitted")
                    time.sleep(.01)
                with socket.create_connection(server.server_address, timeout=2) as rejected:
                    self.assertEqual(rejected.recv(1), b"")
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
