"""A small reader for MaxMind DB (.mmdb) files, the format DB-IP and MaxMind publish.

Standard library only. The file is memory-mapped, so it costs page cache rather
than Python memory, and lookups read only the few nodes and records they need.
Format: https://maxmind.github.io/MaxMind-DB/
"""
import ipaddress, mmap, struct

METADATA_MARKER = b"\xab\xcd\xefMaxMind.com"


class Reader:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        start = self.buf.rfind(METADATA_MARKER, max(0, len(self.buf) - 128 * 1024))
        if start < 0:
            raise ValueError("not a MaxMind DB file")
        start += len(METADATA_MARKER)
        self.meta, _ = Decoder(self.buf, start).decode(start)
        self.node_count = self.meta["node_count"]
        self.record_size = self.meta["record_size"]
        if self.record_size not in (24, 28, 32):
            raise ValueError("unsupported record size")
        self.node_bytes = self.record_size // 4
        tree_size = self.node_bytes * self.node_count
        self.data = Decoder(self.buf, tree_size + 16)
        self.ip_version = self.meta["ip_version"]
        self._v4_start = None

    def close(self):
        self.buf.close()

    def _record(self, node, right):
        o = node * self.node_bytes
        b = self.buf
        if self.record_size == 24:
            o += 3 if right else 0
            return int.from_bytes(b[o:o + 3], "big")
        if self.record_size == 28:
            mid = b[o + 3]
            if right:
                return ((mid & 0x0F) << 24) | int.from_bytes(b[o + 4:o + 7], "big")
            return ((mid & 0xF0) << 20) | int.from_bytes(b[o:o + 3], "big")
        o += 4 if right else 0
        return int.from_bytes(b[o:o + 4], "big")

    def _v4_node(self):
        if self._v4_start is None:
            node = 0
            if self.ip_version == 6:                    # IPv4 lives under ::/96 in an IPv6 tree
                for _ in range(96):
                    if node >= self.node_count:
                        break
                    node = self._record(node, False)
            self._v4_start = node
        return self._v4_start

    def get(self, ip):
        """The record for an address, or None."""
        a = ipaddress.ip_address(ip)
        if a.version == 6 and self.ip_version == 4:
            return None
        bits = a.max_prefixlen
        n = int(a)
        node = self._v4_node() if a.version == 4 else 0
        for i in range(bits):
            if node >= self.node_count:
                break
            node = self._record(node, (n >> (bits - 1 - i)) & 1)
        if node == self.node_count:
            return None
        if node < self.node_count:
            raise ValueError("invalid database: search ran past the tree")
        value, _ = self.data.decode(self.data.base + node - self.node_count - 16)
        return value


class Decoder:
    def __init__(self, buf, base):
        self.buf, self.base = buf, base
        self.cache = {}

    def decode(self, o):
        b = self.buf
        ctrl = b[o]
        o += 1
        kind = ctrl >> 5
        if kind == 1:                                   # pointer
            ss, vvv = (ctrl >> 3) & 3, ctrl & 7
            if ss == 0:
                p, o = (vvv << 8) | b[o], o + 1
            elif ss == 1:
                p, o = ((vvv << 16) | int.from_bytes(b[o:o + 2], "big")) + 2048, o + 2
            elif ss == 2:
                p, o = ((vvv << 24) | int.from_bytes(b[o:o + 3], "big")) + 526336, o + 3
            else:
                p, o = int.from_bytes(b[o:o + 4], "big"), o + 4
            target = self.base + p
            if target not in self.cache:
                if len(self.cache) > 50000:
                    self.cache.clear()
                self.cache[target] = self.decode(target)[0]
            return self.cache[target], o
        if kind == 0:                                   # extended type
            kind, o = 7 + b[o], o + 1
        size = ctrl & 0x1F
        if size == 29:
            size, o = 29 + b[o], o + 1
        elif size == 30:
            size, o = 285 + int.from_bytes(b[o:o + 2], "big"), o + 2
        elif size == 31:
            size, o = 65821 + int.from_bytes(b[o:o + 3], "big"), o + 3
        if kind == 2:                                   # utf-8 string
            return b[o:o + size].decode("utf-8"), o + size
        if kind == 3:                                   # double
            return struct.unpack(">d", b[o:o + 8])[0], o + 8
        if kind == 4:                                   # bytes
            return bytes(b[o:o + size]), o + size
        if kind in (5, 6, 9, 10):                       # unsigned ints
            return int.from_bytes(b[o:o + size], "big"), o + size
        if kind == 8:                                   # int32
            return int.from_bytes(b[o:o + size], "big", signed=size == 4), o + size
        if kind == 7:                                   # map
            m = {}
            for _ in range(size):
                k, o = self.decode(o)
                v, o = self.decode(o)
                m[k] = v
            return m, o
        if kind == 11:                                  # array
            a = []
            for _ in range(size):
                v, o = self.decode(o)
                a.append(v)
            return a, o
        if kind == 14:                                  # boolean, value is the size
            return bool(size), o
        if kind == 15:                                  # float
            return struct.unpack(">f", b[o:o + 4])[0], o + 4
        raise ValueError(f"unsupported data type {kind}")
