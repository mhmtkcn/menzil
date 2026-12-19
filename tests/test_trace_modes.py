"""Offline API and streaming regressions."""
import threading
import unittest
from unittest.mock import Mock, patch

import menzil as m


class TraceModes(unittest.TestCase):
    def setUp(self):
        self.h = object.__new__(m.Handler)
        self.h.headers = {}
        self.h.client_address = ("8.8.8.8", 12345)
        self.h.send_json = Mock()
        self.h.fail = Mock()
        self.h.open_stream = Mock()
        self.h.emit = Mock()
        self.slot = threading.BoundedSemaphore(1)
        mocks = patch.multiple(m, slots=self.slot, cached=Mock(return_value=None),
                               source_geo=Mock(return_value=("1.1.1.1", None)), pool=Mock(),
                               pow_ok=Mock(return_value=True), check_limits=Mock(return_value=None),
                               trace=Mock(return_value=[]), Locator=Mock(), counter=Mock(),
                               store=Mock(), save_result=Mock(return_value="abc"))
        mocks.start()
        self.addCleanup(mocks.stop)
        m.Locator.return_value.place.return_value = []

    def request(self, query):
        self.h.path = "/api?" + query
        self.h.do_GET()

    def test_streaming_skips_remote_hop_jobs_by_default(self):
        with patch.object(m, "IPMAP", False):
            m.trace.side_effect = lambda ip, fam, callback: callback(Mock()) or []
            self.request("me=1&stream=1")
            m.Locator.return_value.ask.assert_not_called()
            self.assertEqual(self.h.emit.call_args.args[0]["type"], "done")

    def test_personal_and_explicit_private_results_are_isolated(self):
        for query in ("me=1", "host=8.8.8.8", "host=9.9.9.9&private=1"):
            self.request(query)
            result = self.h.send_json.call_args.args[1]
            self.assertTrue(result["private"])
            self.assertNotIn("id", result)
        m.cached.assert_not_called()
        m.store.assert_not_called()
        m.save_result.assert_not_called()

    def test_self_alias(self):
        with patch.object(m, "resolve", return_value=("8.8.8.8", "-4")):
            self.request("host=example.org&stream=1")
        self.assertTrue(self.h.emit.call_args_list[0].args[0]["private"])
        m.save_result.assert_not_called()

    def test_cached_then_fresh(self):
        m.cached.return_value = (m.time.time(), {"id": "old"})
        self.request("host=9.9.9.9")
        self.assertTrue(self.h.send_json.call_args.args[1]["cached"])
        m.trace.assert_not_called()
        self.request("host=9.9.9.9&fresh=1")
        m.check_limits.assert_called_once()
        m.pow_ok.assert_called_once()
        m.trace.assert_called_once()
        m.store.assert_called_once()
        self.assertEqual(self.h.send_json.call_args.args[1]["id"], "abc")

    def test_cached_link_is_only_shared_for_the_same_target(self):
        saved = {"id": "old", "target": "name.example"}
        m.cached.return_value = (m.time.time(), saved)
        with patch.object(m, "resolve", return_value=("9.9.9.9", "-4")):
            self.request("host=Name.example")
            self.assertEqual(self.h.send_json.call_args.args[1]["id"], "old")
            for other in ("9.9.9.9", "other.example"):
                self.request("host=" + other)
                result = self.h.send_json.call_args.args[1]
                self.assertNotIn("id", result)
                self.assertNotIn("name.example", str(result))
        self.assertEqual(saved["id"], "old")             # the cached copy is untouched

    def test_limits_still_apply(self):
        m.check_limits.return_value = ("limit_you", "Wait", 5)
        self.request("host=9.9.9.9&fresh=1")
        self.assertEqual(self.h.fail.call_args.args[0], 429)
        m.trace.assert_not_called()

    def test_disconnect_releases_slot(self):
        self.h.open_stream.side_effect = BrokenPipeError
        self.request("me=1&stream=1")
        self.assertTrue(self.slot.acquire(False))
        m.trace.assert_not_called()

    def test_setup_failure_releases_slot(self):
        m.source_geo.side_effect = RuntimeError
        self.request("me=1")
        self.assertTrue(self.slot.acquire(False))
        self.assertEqual(self.h.fail.call_args.args[0], 502)

    def test_jitter(self):
        rt = m.RawTrace("10.0.0.1")
        rt.feed("h 0 10.0.0.1")
        rt.feed("p 0 10000 1")
        self.assertIsNone(rt.hops()[0]["jitter"])
        rt.feed("p 0 17000 2")
        rt.feed("p 0 14000 3")
        self.assertEqual(rt.hops()[0]["jitter"], 5)


class SpeedTests(unittest.TestCase):
    def test_remote_geolocation_requires_opt_in(self):
        rt = m.RawTrace("8.8.8.8")
        rt.feed("h 0 8.8.8.8")
        rt.feed("p 0 10000 1")
        for enabled in (False, True):
            with patch.multiple(m, IPMAP=enabled, pool=Mock(), geolocate=Mock(return_value={}),
                                needs_ipmap=Mock(return_value=True)):
                m.pool.submit.return_value.result.return_value = None
                m.Locator(None).place(rt.hops(final=True), deadline=0)
                self.assertEqual(m.pool.submit.call_count, int(enabled))

    def test_one_lookup_per_address_including_misses(self):
        locator = m.Locator(None)
        rt = m.RawTrace("8.8.8.8")
        rt.feed("h 0 1.1.1.1")
        rt.feed("h 1 8.8.8.8")
        with patch.object(m.city_db, "get", return_value=None) as city, \
             patch.object(m.asn_db, "get", side_effect=lambda ip:
                          {"autonomous_system_number": 15169} if ip == "8.8.8.8" else None) as asn:
            locator.place(rt.hops())
            hops = locator.place(rt.hops(final=True), 0)
            self.assertEqual((city.call_count, asn.call_count), (2, 2))
            self.assertEqual(hops[1]["asn"], "AS15169")
            self.assertIsNone(hops[0]["asn"])

    def test_expired_deadline_keeps_completed_jobs(self):
        from concurrent.futures import Future
        completed, queued = Future(), Future()
        completed.set_result({"as": "AS123"})
        self.assertIsNone(m.optional_result(queued, 0))
        self.assertTrue(queued.cancelled())
        self.assertEqual(m.optional_result(completed, 0), {"as": "AS123"})

    def test_budget_is_shared(self):
        job = Mock()
        with patch.object(m.time, "monotonic", side_effect=[100, 100.75, 101.25]):
            for _ in range(3):
                m.optional_result(job, 101)
        self.assertEqual([c.kwargs["timeout"] for c in job.result.call_args_list], [1, .25, 0])

    def test_longest_exchange_prefix_in_both_families(self):
        nets = [(m.ipaddress.ip_network(prefix), name, "Miami", "US") for prefix, name in
                [("8.8.0.0/16", "broad"), ("8.8.8.0/24", "specific"), ("2001:db8::/32", "v6")]]
        with patch.object(m, "ix_nets", m.index_exchanges(nets)):
            self.assertEqual(m.exchange_of("8.8.8.1")["name"], "specific")
            self.assertEqual(m.exchange_of("8.8.9.1")["name"], "broad")
            self.assertEqual(m.exchange_of("2001:db8::1")["name"], "v6")
            self.assertIsNone(m.exchange_of("2001:db9::1"))
