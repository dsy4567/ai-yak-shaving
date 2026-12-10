#!/usr/bin/env python3
"""Realm (file format v24) 只读探测：解析顶层 group、表名与列定义。

仅用于验证对 realm-core 文件格式的理解，不写入任何数据文件。
"""
import struct
import sys


class RealmFile:
    def __init__(self, path):
        self.buf = open(path, "rb").read()
        # 头部：0..7 主 top ref，8..15 备用 top ref
        self.top_main = struct.unpack_from("<Q", self.buf, 0)[0]
        self.top_alt = struct.unpack_from("<Q", self.buf, 8)[0]
        self.magic = self.buf[16:20]
        self.fmt = self.buf[20]

    def header(self, ref):
        h = self.buf[ref:ref + 8]
        size = (h[5] << 16) | (h[6] << 8) | h[7]
        wtype = (h[4] & 0x18) >> 3
        width = (1 << (h[4] & 0x07)) >> 1
        has_refs = bool(h[4] & 0x40)
        is_inner = bool(h[4] & 0x80)
        return size, wtype, width, has_refs, is_inner

    def read_array(self, ref):
        size, wtype, width, has_refs, is_inner = self.header(ref)
        data = ref + 8
        if wtype == 0:  # bits
            nbytes = (size * width + 7) // 8
            vals = []
            for i in range(size):
                bitpos = i * width
                if width == 64:
                    v = struct.unpack_from("<Q", self.buf, data + (bitpos >> 3))[0]
                elif width == 32:
                    v = struct.unpack_from("<I", self.buf, data + (bitpos >> 3))[0]
                elif width == 16:
                    v = struct.unpack_from("<H", self.buf, data + (bitpos >> 3))[0]
                elif width == 8:
                    v = self.buf[data + (bitpos >> 3)]
                else:
                    byte_off = bitpos >> 3
                    chunk = int.from_bytes(self.buf[data + byte_off:data + byte_off + 8], "little")
                    v = (chunk >> (bitpos & 7)) & ((1 << width) - 1)
                vals.append(v)
            return vals, has_refs, is_inner
        if wtype == 1:  # multiply
            nbytes = size * width
            vals = []
            for i in range(size):
                vals.append(int.from_bytes(self.buf[data + i * width:data + (i + 1) * width], "little"))
            return vals, has_refs, is_inner
        # ignore: each element 1 byte
        return list(self.buf[data:data + size]), has_refs, is_inner

    def refs(self, ref):
        vals, has_refs, is_inner = self.read_array(ref)
        assert has_refs, f"array {ref:#x} is not ref array"
        out = []
        for v in vals:
            if v & 1:
                out.append(("tag", v >> 1))
            else:
                out.append(("ref", v))
        return out

    def slot(self, ref, ndx):
        return struct.unpack_from("<Q", self.buf, ref + 8 + ndx * 8)[0]

    def count_rows(self, cluster_ref):
        size, wtype, width, has_refs, is_inner = self.header(cluster_ref)
        if is_inner:
            total = 0
            for i in range(3, size):
                total += self.count_rows(self.slot(cluster_ref, i))
            return total
        vals, _, _ = self.read_array(cluster_ref)
        first = vals[0]
        if first & 1:
            return first >> 1  # 紧凑格式：size 以 tagged 形式存在
        # 一般格式：index0 是 keys 数组的 ref
        return self.header(first)[0]

    def string_short(self, ref, ndx):
        size, wtype, width, has_refs, is_inner = self.header(ref)
        if width == 0:
            return ""
        data = ref + 8 + ndx * width
        last = self.buf[data + width - 1]
        length = (width - 1) - last
        if length < 0:
            return ""
        return self.buf[data:data + length].decode("utf-8", "replace")

    def string_array(self, ref):
        size, _, width, _, _ = self.header(ref)
        return [self.string_short(ref, i) for i in range(size)]


def main():
    rf = RealmFile(sys.argv[1])
    print("magic", rf.magic, "format", rf.fmt, "top", hex(rf.top_main), "alt", hex(rf.top_alt))
    for label, top in (("main", rf.top_main), ("alt", rf.top_alt)):
        if not (0 < top < len(rf.buf)):
            continue
        try:
            top_items = rf.refs(top)
            print(f"--- {label} top size={len(top_items)}")
            names = []
            tables = []
            if top_items:
                kind, tref = top_items[0]
                if kind == "ref":
                    names = rf.string_array(tref)
                print("table count", len(names))
                if len(top_items) > 1 and top_items[1][0] == "ref":
                    tables = rf.refs(top_items[1][1])
                    print("table refs", len(tables))
            for i, name in enumerate(names[:60]):
                info = ""
                if i < len(tables) and tables[i][0] == "ref":
                    t = tables[i][1]
                    ttop = rf.refs(t)
                    rows = rf.count_rows(ttop[2][1]) if len(ttop) > 2 and ttop[2][0] == "ref" else 0
                    spec_ref = ttop[0][1]
                    spec = rf.refs(spec_ref)
                    types_ref = spec[0][1]
                    keys_ref = spec[5][1] if len(spec) > 5 and spec[5][0] == "ref" else None
                    col_names = rf.string_array(spec[1][1])
                    col_types = rf.read_array(types_ref)[0]
                    keys = rf.read_array(keys_ref)[0] if keys_ref else []
                    cols = []
                    for j, cn in enumerate(col_names):
                        ct = col_types[j] & 0xFFFF if j < len(col_types) else -1
                        ck = keys[j] if j < len(keys) else None
                        cols.append(f"{cn}:{ct}@{ck}")
                    info = f"rows={rows} cols={len(col_names)} " + ", ".join(cols[:6])
                print(f"  [{i}] {name}  {info}")
        except Exception as e:
            print(f"{label} parse error:", type(e).__name__, e)


if __name__ == "__main__":
    main()
