#!/usr/bin/env python3
"""Realm (file format v24) 行级只读提取：先支持 BeatmapCollection。

用法: python3 tools/realm_rows.py <client.realm> <out.json>

已实现的格式要点（realm-core）：
- 文件头 0..7 为主 top ref，16..19 magic，20 format；8..15 备用 top。
- group top：[0] 表名数组，[1] 表引用数组。
- 表 top（14 槽）：[0] spec，[2] cluster tree 根。
- spec：[0] 列类型，[1] 列名，[5] 列 key。
- cluster：紧凑格式 [tagged_size, 列0, 列1, ...]；一般格式 [keys_ref, 列0, ...]；
  行数 = tagged_size>>1 或 keys.size-1；inner 节点（is_inner）的子节点从槽 3 开始。
- 列元素宽度 = (1 << (header&7)) >> 1 字节；wtype=0 为位宽、1 为字节宽、2 为 ignore。
- 字符串列：array header 无 has_refs 时短字符串内联；有 has_refs 时元素是 ref，
  指向 ArraySmallBlobs（[offsets, blob, nulls] 三个子 ref）。
- Timestamp 列：外层 2 个 ref = [seconds(ArrayIntNull), nanos(int32)]；
  ArrayIntNull 的槽 0 是 null 哨兵，真实值从槽 1 开始。
"""
import json
import struct
import sys


class Realm:
    def __init__(self, path):
        self.buf = open(path, "rb").read()

    def hdr(self, ref):
        h = self.buf[ref:ref + 8]
        return {
            "size": (h[5] << 16) | (h[6] << 8) | h[7],
            "wtype": (h[4] & 0x18) >> 3,
            "width": (1 << (h[4] & 7)) >> 1,
            "refs": bool(h[4] & 0x40),
            "inner": bool(h[4] & 0x80),
        }

    def values(self, ref, limit=None):
        h = self.hdr(ref)
        n = h["size"] if limit is None else min(h["size"], limit)
        out = []
        if h["wtype"] == 2:  # ignore：单字节
            return list(self.buf[ref + 8:ref + 8 + n]), h
        for i in range(n):
            if h["wtype"] == 0:
                bit = i * h["width"]
                chunk = int.from_bytes(self.buf[ref + 8 + (bit >> 3):ref + 8 + (bit >> 3) + 8], "little")
                out.append((chunk >> (bit & 7)) & ((1 << h["width"]) - 1))
            else:
                w = h["width"]
                out.append(int.from_bytes(self.buf[ref + 8 + i * w:ref + 8 + (i + 1) * w], "little"))
        return out, h

    def string(self, ref, idx):
        """读取字符串列的第 idx 个值。"""
        h = self.hdr(ref)
        if not h["refs"]:
            w = h["width"]
            if w == 0:
                return ""
            d = ref + 8 + idx * w
            last = self.buf[d + w - 1]
            if last == w:
                return None  # null
            length = (w - 1) - last
            return self.buf[d:d + length].decode("utf-8", "replace")
        val, _ = self.values(ref)
        blob_ref = val[idx]
        return self.blob_strings(blob_ref)[0]

    def blob_strings(self, blob_ref):
        """ArraySmallBlobs → 字符串列表（realm 用它存字符串数组）。"""
        kids, _ = self.values(blob_ref)
        offsets, _ = self.values(kids[0])
        blob_h = self.hdr(kids[1])
        blob = self.buf[kids[1] + 8:kids[1] + 8 + blob_h["size"]]
        out = []
        for i in range(len(offsets) - 1):
            chunk = blob[offsets[i]:offsets[i + 1]].rstrip(b"\x00")
            out.append(chunk.decode("utf-8", "replace"))
        return out

    def strings(self, ref):
        h = self.hdr(ref)
        return [self.string(ref, i) for i in range(h["size"])]

    def timestamp(self, ref, idx):
        kids, _ = self.values(ref)
        sec_ref, ns_ref = kids[0], kids[1]
        sec, _ = self.values(sec_ref)
        null = sec[0]
        s = sec[idx + 1]
        if s == null:
            return None
        ns, _ = self.values(ns_ref)
        return s + (ns[idx] if idx < len(ns) else 0) / 1e9

    # ---- 表与簇 ----
    def tables(self):
        top = struct.unpack_from("<Q", self.buf, 0)[0]
        topv, _ = self.values(top)
        names_ref = topv[0]
        names = self.strings(names_ref)
        trefs, _ = self.values(topv[1])
        out = {}
        for i, name in enumerate(names):
            topv_t, _ = self.values(trefs[i])
            spec_ref, tree_ref = topv_t[0], topv_t[2]
            specv, _ = self.values(spec_ref)
            col_names = self.strings(specv[1])
            col_types, _ = self.values(specv[0])
            out[name] = {
                "ref": trefs[i], "tree": tree_ref, "spec": spec_ref,
                "columns": col_names, "types": col_types,
            }
        return out

    def cluster_refs(self, tree_ref):
        """返回 [(cluster_ref, rows)]；支持 inner 节点。"""
        h = self.hdr(tree_ref)
        if h["inner"]:
            slots, _ = self.values(tree_ref)
            out = []
            for child in slots[3:]:
                out.extend(self.cluster_refs(child))
            return out
        vals, _ = self.values(tree_ref)
        if vals[0] & 1:
            rows = vals[0] >> 1
        else:
            keys, _ = self.values(vals[0])
            rows = len(keys) - 1
        return [(tree_ref, rows)]

    def table_rows(self, table, wanted_columns):
        """按列名取列 ref，返回 [{列名: 值}]。"""
        col_index = {name: i for i, name in enumerate(table["columns"])}
        rows = []
        for cluster_ref, n in self.cluster_refs(table["tree"]):
            cols, _ = self.values(cluster_ref)
            col_vals = {}
            for name in wanted_columns:
                cidx = col_index.get(name)
                if cidx is None:
                    continue
                col_ref = cols[1 + cidx]
                h = self.hdr(col_ref)
                ctype = table["types"][cidx] & 0xFF
                if ctype == 2:  # String
                    col_vals[name] = [self.string(col_ref, i) for i in range(n)]
                elif ctype == 8:  # Timestamp
                    col_vals[name] = [self.timestamp(col_ref, i) for i in range(n)]
                elif ctype == 1:  # Bool
                    v, _ = self.values(col_ref)
                    col_vals[name] = [bool(x & 1) for x in v]
                else:  # Int 等（未做 null 处理）
                    v, _ = self.values(col_ref)
                    col_vals[name] = v
                _ = h
            for i in range(n):
                rows.append({name: (vals[i] if i < len(vals) else None) for name, vals in col_vals.items()})
        return rows


def main():
    realm_path, out_path = sys.argv[1], sys.argv[2]
    rf = Realm(realm_path)
    tables = rf.tables()
    coll = tables["class_BeatmapCollection"]
    idx = {name: i for i, name in enumerate(coll["columns"])}
    collections = []
    for cluster_ref, n in rf.cluster_refs(coll["tree"]):
        cols, _ = rf.values(cluster_ref)
        names_ref = cols[1 + idx["Name"]]
        md5_ref = cols[1 + idx["BeatmapMD5Hashes"]]
        mtime_ref = cols[1 + idx["LastModified"]]
        md5_refs, _ = rf.values(md5_ref)
        for i in range(n):
            collections.append({
                "name": rf.string(names_ref, i),
                "last_modified": rf.timestamp(mtime_ref, i),
                "md5": rf.blob_strings(md5_refs[i]),
            })
    result = {"source": realm_path, "columns": coll["columns"], "collections": collections}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    for c in result["collections"]:
        print(f"{c['name']!r}: {len(c['md5'])} 张 | {c['last_modified']}")


if __name__ == "__main__":
    main()
