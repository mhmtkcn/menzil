"""Offline API and streaming regressions."""
import threading
import unittest
from unittest.mock import Mock, patch

import menzil as m


class TraceModes(unittest.TestCase):
    def setUp(self):
        self.h = object.__new__(m.Handler)
        self.h.headers = {"X-Real-IP": "8.8.8.8"}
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
