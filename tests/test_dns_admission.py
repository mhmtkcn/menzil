import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import menzil as m


class DNSAdmissionTests(unittest.TestCase):
    def test_timeout_retains_slot_until_worker_finishes(self):
        entered, release = threading.Event(), threading.Event()
        pool = ThreadPoolExecutor(1)
        slot = threading.BoundedSemaphore(1)

        def stalled(*args, **kwargs):
            entered.set()
            release.wait(2)
            return [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("8.8.8.8", 0))]

        with patch.multiple(m, dns_slots=slot, dns_pool=pool, DNS_TIMEOUT=0.05,
                            dns_client=m.Limiter(20, 60), dns_total=m.Limiter(120, 60)),                 patch.object(socket, "getaddrinfo", side_effect=stalled):
            try:
                with self.assertRaises(m.InputError) as err:
                    m.resolve("slow.example", client="first")
                self.assertEqual(err.exception.status, 503)
                self.assertTrue(entered.is_set())
                with self.assertRaises(m.InputError) as err:
                    m.resolve("next.example", client="second")
                self.assertEqual(err.exception.code, "dns_busy")
                self.assertEqual(m.resolve("8.8.8.8", client="second"), ("8.8.8.8", "-4"))
            finally:
                release.set()
                pool.shutdown(wait=True)
            self.assertTrue(slot.acquire(False))
            slot.release()

    def test_per_client_budget_and_public_address_control(self):
        pool = ThreadPoolExecutor(1)
        slot = threading.BoundedSemaphore(1)
        response = [(socket.AF_INET, socket.SOCK_DGRAM, 0, "", ("8.8.8.8", 0))]
        with patch.multiple(m, dns_pool=pool, dns_slots=slot,
                            dns_client=m.Limiter(1, 60), dns_total=m.Limiter(3, 60)),                 patch.object(socket, "getaddrinfo", return_value=response) as dns:
            try:
                self.assertEqual(m.resolve("first.example", client="one"), ("8.8.8.8", "-4"))
                with self.assertRaises(m.InputError) as err:
                    m.resolve("other.example", client="one")
                self.assertEqual(err.exception.status, 429)
                self.assertEqual(dns.call_count, 1)
                self.assertEqual(m.resolve("first.example", client="two"), ("8.8.8.8", "-4"))
            finally:
                pool.shutdown(wait=True)
