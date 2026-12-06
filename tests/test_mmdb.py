"""Tests for the MaxMind DB reader, using a tiny database built here."""
import os, struct, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mmdb  # noqa: E402


def enc(v):
    def ctrl(kind, size):
        if kind <= 7:
            return bytes([(kind << 5) | size])
        return bytes([size, kind - 7])
    if isinstance(v, str):
        b = v.encode()
        return ctrl(2, len(b)) + b
    if isinstance(v, float):
        return ctrl(3, 8) + struct.pack(">d", v)
    if isinstance(v, int):
        b = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
        return ctrl(6 if v < 2 ** 32 else 9, len(b)) + b
    if isinstance(v, dict):
        return ctrl(7, len(v)) + b"".join(enc(k) + enc(x) for k, x in v.items())
    if isinstance(v, list):
        return ctrl(11, len(v)) + b"".join(enc(x) for x in v)
    raise TypeError(v)


def tiny_db(record):
    """One-node IPv4 tree: 0.0.0.0/1 has `record`, 128.0.0.0/1 has nothing."""
    node_count = 1
    tree = (node_count + 16).to_bytes(3, "big") + node_count.to_bytes(3, "big")
    meta = {"node_count": node_count, "record_size": 24, "ip_version": 4, "database_type": "Test",
            "languages": ["en"], "binary_format_major_version": 2, "binary_format_minor_version": 0,
            "build_epoch": 1, "description": {"en": "test"}}
    return tree + b"\0" * 16 + enc(record) + mmdb.METADATA_MARKER + enc(meta)


class Reader(unittest.TestCase):
    def setUp(self):
        rec = {"city": {"names": {"en": "Miami"}}, "country": {"iso_code": "US"},
               "location": {"latitude": 25.77, "longitude": -80.19}, "subdivisions": [{"names": {"en": "Florida"}}]}
        fd, self.path = tempfile.mkstemp(suffix=".mmdb")
        with os.fdopen(fd, "wb") as f:
            f.write(tiny_db(rec))
        self.r = mmdb.Reader(self.path)

    def tearDown(self):
        self.r.close()
        os.remove(self.path)

    def test_metadata(self):
        self.assertEqual(self.r.meta["database_type"], "Test")
        self.assertEqual(self.r.node_count, 1)

    def test_lookup(self):
        rec = self.r.get("1.2.3.4")
        self.assertEqual(rec["city"]["names"]["en"], "Miami")
        self.assertEqual(rec["location"]["latitude"], 25.77)
        self.assertEqual(rec["subdivisions"][0]["names"]["en"], "Florida")
        self.assertIsNone(self.r.get("200.1.1.1"))
        self.assertIsNone(self.r.get("2001:db8::1"))           # IPv6 in an IPv4-only database

    def test_not_a_database(self):
        fd, p = tempfile.mkstemp()
        os.write(fd, b"hello" * 100)
        os.close(fd)
        with self.assertRaises(ValueError):
            mmdb.Reader(p)
        os.remove(p)

    def test_pointer_decoding(self):
        buf = bytes([0x20, 0x05]) + b"\0" * 3 + enc("x")       # pointer to offset 5
        self.assertEqual(mmdb.Decoder(buf, 0).decode(0), ("x", 2))


@unittest.skipUnless(os.environ.get("MENZIL_TEST_CITY_DB"), "set MENZIL_TEST_CITY_DB to a real city database")
class RealDatabase(unittest.TestCase):
    def test_known_addresses(self):
        r = mmdb.Reader(os.environ["MENZIL_TEST_CITY_DB"])
        self.assertEqual(r.get("8.8.8.8")["country"]["iso_code"], "US")
        self.assertIsNone(r.get("10.0.0.1"))


if __name__ == "__main__":
    unittest.main()
