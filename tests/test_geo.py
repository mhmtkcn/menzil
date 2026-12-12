"""Tests for the geographic evidence helpers."""
import unittest

from geo import city_candidate, fits, km, norm, registered_candidate


class GeographicHelpers(unittest.TestCase):
    def test_normalized_city_names(self):
        self.assertEqual(norm("São Paulo"), "saopaulo")
        self.assertEqual(norm("New York"), "newyork")

    def test_distance_is_symmetric(self):
        a, b = (25.77, -80.19), (51.51, -0.13)
        self.assertEqual(km(a, a), 0)
        self.assertAlmostEqual(km(a, b), km(b, a))
        self.assertGreater(km(a, b), 7000)
        self.assertLess(km(a, b), 7200)

    def test_registered_evidence(self):
        result = registered_candidate({"city": "Miami", "regionName": "Florida",
                                       "countryCode": "US", "lat": 25.77, "lon": -80.19})
        self.assertEqual(result["method"], "registered")
        self.assertEqual(result["label"], "Miami, Florida, US")
        self.assertTrue(fits(result, (25.77, -80.19), 1))
        self.assertIsNone(registered_candidate(None))
        self.assertIsNone(registered_candidate({"city": "Unknown"}))

    def test_unknown_city_is_not_evidence(self):
        self.assertIsNone(city_candidate("notacity", "router name", "unknown"))
