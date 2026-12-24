#!/usr/bin/env python3
import datetime
import json
import os
import struct
import sys
import time

DEV_PATH = sys.argv[1] if len(sys.argv) > 1 else "/dev/rdisk4"


class FastRawExt4Scanner:
    def __init__(self, dev_path=DEV_PATH):
        self.fd = os.open(dev_path, os.O_RDONLY)
        self.eio_blocks = 0
        self.ok_blocks = 0

        blk0 = os.pread(self.fd, 4096, 0)
        sb = blk0[1024:2048]
        magic = struct.unpack_from("<H", sb, 0x38)[0]
        if magic != 0xEF53:
            raise RuntimeError(f"Invalid ext4 superblock magic: {magic:#x}")

        self.inodes_count = struct.unpack_from("<I", sb, 0x00)[0]
        blocks_lo = struct.unpack_from("<I", sb, 0x04)[0]
        free_blocks_lo = struct.unpack_from("<I", sb, 0x0C)[0]
        self.free_inodes = struct.unpack_from("<I", sb, 0x10)[0]
        log_bs = struct.unpack_from("<I", sb, 0x18)[0]
        self.block_size = 1024 << log_bs
        self.blocks_per_group = struct.unpack_from("<I", sb, 0x20)[0]
        self.inodes_per_group = struct.unpack_from("<I", sb, 0x28)[0]
        self.inode_size = struct.unpack_from("<H", sb, 0x58)[0]
        incompat = struct.unpack_from("<I", sb, 0x60)[0]
        self.is_64bit = bool(incompat & 0x80)
        blocks_hi = struct.unpack_from("<I", sb, 0x150)[0] if self.is_64bit else 0
        free_blocks_hi = struct.unpack_from("<I", sb, 0x158)[0] if self.is_64bit else 0
        self.blocks_count = blocks_lo | (blocks_hi << 32)
        self.free_blocks = free_blocks_lo | (free_blocks_hi << 32)
        self.desc_size = struct.unpack_from("<H", sb, 0xFE)[0] if self.is_64bit else 32
        if self.desc_size == 0:
            self.desc_size = 64 if self.is_64bit else 32
        self.groups_count = (self.blocks_count + self.blocks_per_group - 1) // self.blocks_per_group

    def read_block_safe(self, blk_no):
        try:
            data = os.pread(self.fd, self.block_size, blk_no * self.block_size)
            self.ok_blocks += 1
            return data
        except OSError:
            self.eio_blocks += 1
            return None

    def load_gdt(self):
        total_gdt_bytes = self.groups_count * self.desc_size
        gdt_blocks = (total_gdt_bytes + self.block_size - 1) // self.block_size
        gdt_start = 1 if self.block_size > 1024 else 2
        data = os.pread(self.fd, gdt_blocks * self.block_size, gdt_start * self.block_size)
        self.ok_blocks += gdt_blocks
        return data[:total_gdt_bytes]

    def walk_extents(self, node_bytes):
        if len(node_bytes) < 12:
            return []
        magic, entries, _max, depth = struct.unpack_from("<HHHH", node_bytes, 0)
        if magic != 0xF30A or entries > 340:
            return []
        out = []
        if depth == 0:
            for i in range(entries):
                off = 12 + i * 12
                if off + 12 > len(node_bytes):
                    break
                ee_block, ee_len, ee_start_hi, ee_start_lo = struct.unpack_from("<IHHI", node_bytes, off)
                if ee_len > 32768:
                    continue
                phys = ee_start_lo | (ee_start_hi << 32)
                out.append((ee_block, ee_len, phys))
        else:
            for i in range(entries):
                off = 12 + i * 12
                if off + 12 > len(node_bytes):
                    break
                _ei_block, ei_leaf_lo, ei_leaf_hi, _ = struct.unpack_from("<IIHH", node_bytes, off)
                leaf_blk = ei_leaf_lo | (ei_leaf_hi << 32)
                leaf_data = self.read_block_safe(leaf_blk)
                if leaf_data is not None:
                    out.extend(self.walk_extents(leaf_data))
        return out

    def parse_dir_inode(self, inode_raw):
        flags = struct.unpack_from("<I", inode_raw, 0x20)[0]
        size_lo = struct.unpack_from("<I", inode_raw, 0x04)[0]
        if not (flags & 0x80000) or size_lo == 0:
            return None, []
        exts = self.walk_extents(inode_raw[0x28:0x28 + 60])
        parent_ino = None
        children = []
        total_blks = 0
        for _l_blk, count, p_blk in exts:
            if total_blks >= 64:
                break
            c_lim = min(count, 64 - total_blks)
            # Fast bulk read of directory extent, coarse-skip if dead eraseblock
            try:
                raw_ext = os.pread(self.fd, c_lim * self.block_size, p_blk * self.block_size)
                self.ok_blocks += c_lim
                blks = [raw_ext[i * self.block_size:(i + 1) * self.block_size] for i in range(c_lim)]
            except OSError:
                self.eio_blocks += 1
                if c_lim == 1:
                    blks = []
                else:
                    # Probe first block only; if dead, skip extent
                    b0 = self.read_block_safe(p_blk)
                    blks = [b0] if b0 is not None else []
            total_blks += c_lim
            for blk in blks:
                pos = 0
                while pos + 8 <= len(blk):
                    d_ino, rec_len, name_len, ftype = struct.unpack_from("<IHBB", blk, pos)
                    if rec_len < 8 or pos + rec_len > len(blk):
                        break
                    if d_ino != 0 and name_len > 0:
                        name = blk[pos + 8:pos + 8 + name_len].decode("utf-8", errors="replace")
                        if name == "..":
                            parent_ino = d_ino
                        elif name != ".":
                            children.append((name, d_ino, ftype))
                    pos += rec_len
        return parent_ino, children


def main():
    t0 = time.time()
    sc = FastRawExt4Scanner(DEV_PATH)
    used_blocks = sc.blocks_count - sc.free_blocks
    used_gib = (used_blocks * sc.block_size) / (1024 ** 3)
    total_gib = (sc.blocks_count * sc.block_size) / (1024 ** 3)
    used_inodes = sc.inodes_count - sc.free_inodes
    print(f"Filesystem: {total_gib:.2f} GiB total, {used_gib:.2f} GiB allocated ({used_inodes} used inodes across {sc.groups_count} groups)")

    gdt = sc.load_gdt()
    print(f"Loaded GDT in {time.time() - t0:.1f}s")

    inodes_per_blk = sc.block_size // sc.inode_size

    # Phase 1: Collect active groups from GDT (in-memory, 0ms!)
    candidates = []
    total_dirs_in_gdt = 0
    for g in range(sc.groups_count):
        gd = gdt[g * sc.desc_size:(g + 1) * sc.desc_size]
        bg_flags = struct.unpack_from("<H", gd, 0x12)[0]
        if bg_flags & 0x0001:  # EXT4_BG_INODE_UNINIT
            continue
        free_ino_lo = struct.unpack_from("<H", gd, 0x0E)[0]
        free_ino_hi = struct.unpack_from("<H", gd, 0x2E)[0] if sc.desc_size >= 64 else 0
        free_ino = free_ino_lo | (free_ino_hi << 16)
        if free_ino >= sc.inodes_per_group:
            continue
        dirs_lo = struct.unpack_from("<H", gd, 0x10)[0]
        dirs_hi = struct.unpack_from("<H", gd, 0x30)[0] if sc.desc_size >= 64 else 0
        used_dirs = dirs_lo | (dirs_hi << 16)
        total_dirs_in_gdt += used_dirs

        unused_lo = struct.unpack_from("<H", gd, 0x1C)[0]
        unused_hi = struct.unpack_from("<H", gd, 0x3C)[0] if sc.desc_size >= 64 else 0
        unused = unused_lo | (unused_hi << 16)
        max_used = sc.inodes_per_group - unused
        if max_used <= 0 or max_used > sc.inodes_per_group:
            max_used = sc.inodes_per_group
        blks_to_read = (max_used + inodes_per_blk - 1) // inodes_per_blk

        it_lo = struct.unpack_from("<I", gd, 0x08)[0]
        it_hi = struct.unpack_from("<I", gd, 0x28)[0] if sc.desc_size >= 64 else 0
        it_blk = it_lo | (it_hi << 32)
        if it_blk > 0:
            candidates.append((g, it_blk, blks_to_read, max_used, sc.inodes_per_group - free_ino, used_dirs))

    print(f"Active groups with inodes: {len(candidates)} / {sc.groups_count} (total directories in GDT: {total_dirs_in_gdt})")

    # Phase 2: Coarse-skip ddrescue-style scan of candidate groups
    inode_meta = {}
    dir_parents = {}
    dir_children = {}
    parent_from_child = {}

    surviving_groups = 0
    dead_groups = 0
    last_log = time.time()

    for idx_c, (g, it_blk, blks_to_read, max_used, alloc_cnt, used_dirs) in enumerate(candidates):
        if time.time() - last_log >= 5.0:
            print(
                f"  [{time.time() - t0:5.1f}s] Progress: {idx_c}/{len(candidates)} active groups "
                f"(group #{g}, surviving_groups={surviving_groups}, dead_groups={dead_groups}, "
                f"inodes_found={len(inode_meta)}, dirs_parsed={len(dir_children)})"
            )
            last_log = time.time()

        # Quick probe of block 0 of this group's inode table; if dead, probe last block; if both dead, skip whole dead eraseblock!
        b0 = sc.read_block_safe(it_blk)
        if b0 is None:
            if blks_to_read > 32:
                blast = sc.read_block_safe(it_blk + blks_to_read - 1)
                if blast is None:
                    dead_groups += 1
                    continue
            else:
                dead_groups += 1
                continue

        surviving_groups += 1
        step = 32  # 128 KiB chunks!
        for b_off in range(0, blks_to_read, step):
            cnt = min(step, blks_to_read - b_off)
            try:
                chunk = os.pread(sc.fd, cnt * sc.block_size, (it_blk + b_off) * sc.block_size)
                sc.ok_blocks += cnt
                blks = [chunk[i * sc.block_size:(i + 1) * sc.block_size] for i in range(cnt)]
            except OSError:
                sc.eio_blocks += 1
                # Sub-probe in 8-block (32KB) sub-chunks instead of 32 x 4KB retries
                blks = []
                for sub_off in range(0, cnt, 8):
                    scnt = min(8, cnt - sub_off)
                    try:
                        schunk = os.pread(sc.fd, scnt * sc.block_size, (it_blk + b_off + sub_off) * sc.block_size)
                        sc.ok_blocks += scnt
                        blks.extend([schunk[i * sc.block_size:(i + 1) * sc.block_size] for i in range(scnt)])
                    except OSError:
                        sc.eio_blocks += 1
                        blks.extend([None] * scnt)

            for bi, raw_blk in enumerate(blks):
                if raw_blk is None:
                    continue
                base_idx = (b_off + bi) * inodes_per_blk
                for ii in range(inodes_per_blk):
                    idx = base_idx + ii
                    if idx >= max_used:
                        break
                    ino = g * sc.inodes_per_group + idx + 1
                    raw = raw_blk[ii * sc.inode_size:(ii + 1) * sc.inode_size]
                    mode = struct.unpack_from("<H", raw, 0x00)[0]
                    links = struct.unpack_from("<H", raw, 0x1A)[0]
                    dtime = struct.unpack_from("<I", raw, 0x14)[0]
                    if mode == 0 or links == 0 or dtime != 0:
                        continue
                    uid = struct.unpack_from("<H", raw, 0x02)[0]
                    size_lo = struct.unpack_from("<I", raw, 0x04)[0]
                    size_hi = struct.unpack_from("<I", raw, 0x6C)[0]
                    size = size_lo | (size_hi << 32) if (mode & 0xF000) == 0x8000 else size_lo
                    mtime = struct.unpack_from("<I", raw, 0x10)[0]
                    inode_meta[ino] = (mode, uid, size, mtime)
                    if (mode & 0xF000) == 0x4000:
                        p_ino, children = sc.parse_dir_inode(raw)
                        if p_ino is not None:
                            dir_parents[ino] = p_ino
                        if children:
                            dir_children[ino] = children
                            for cname, cino, _ft in children:
                                parent_from_child[cino] = (ino, cname)

    print(
        f"\nScan complete in {time.time() - t0:.1f}s! "
        f"Active groups={len(candidates)}, surviving_groups={surviving_groups}, dead_groups={dead_groups}, "
        f"surviving_inodes={len(inode_meta)}, surviving_dirs_with_entries={len(dir_children)}"
    )

    inferred_top_names = {2: ""}
    for dino, p_ino in dir_parents.items():
        if p_ino == 2 and dino not in parent_from_child:
            cnames = {c[0] for c in dir_children.get(dino, [])}
            if {"passwd", "fstab", "group"} & cnames or "os-release" in cnames:
                inferred_top_names[dino] = "etc"
            elif {"log", "cache", "spool"} & cnames:
                inferred_top_names[dino] = "var"
            elif {"bin", "sbin", "include", "share"} <= cnames or {"local", "share", "src"} <= cnames:
                inferred_top_names[dino] = "usr"
            elif {".bashrc", ".profile"} & cnames and inode_meta.get(dino, (0, 9999))[1] == 0:
                inferred_top_names[dino] = "root"
            elif any(c[0].startswith("vmlinuz") or c[0] == "extlinux" for c in dir_children.get(dino, [])):
                inferred_top_names[dino] = "boot"
            else:
                child_uids = [inode_meta[c[1]][1] for c in dir_children.get(dino, []) if c[1] in inode_meta]
                if child_uids and any(u >= 1000 for u in child_uids):
                    inferred_top_names[dino] = "home"
                else:
                    inferred_top_names[dino] = f"_topdir_ino{dino}"

    def get_path(ino):
        parts = []
        cur = ino
        seen = set()
        while cur is not None and cur != 2 and cur not in seen:
            seen.add(cur)
            if cur in parent_from_child:
                p_ino, name = parent_from_child[cur]
                parts.append(name)
                cur = p_ino
            elif cur in inferred_top_names:
                parts.append(inferred_top_names[cur])
                cur = dir_parents.get(cur)
            elif cur in dir_parents:
                parts.append(f"_dir_ino{cur}")
                cur = dir_parents[cur]
            else:
                parts.append(f"_orphan_ino{cur}")
                break
        return "/" + "/".join(reversed([p for p in parts if p]))

    summary = {}
    dir_roots = {}
    interesting_files = []
    for dino in dir_children:
        dpath = get_path(dino)
        segs = [s for s in dpath.strip("/").split("/") if s]
        if len(segs) <= 2:
            dir_roots[dpath] = dino

    for ino, (mode, uid, size, mtime) in inode_meta.items():
        if (mode & 0xF000) != 0x8000:
            continue
        path = get_path(ino)
        segs = [s for s in path.strip("/").split("/") if s]
        top = "/" + segs[0] if segs else "/"
        if len(segs) >= 2 and (top in ("/home", "/root", "/opt", "/srv", "/mnt", "/data", "/www", "/var") or top.startswith("/_")):
            bucket = "/" + "/".join(segs[:2])
        else:
            bucket = top
        cnt, tot = summary.get(bucket, (0, 0))
        summary[bucket] = (cnt + 1, tot + size)

        if top in ("/home", "/root", "/opt", "/srv", "/data", "/www") or uid >= 1000:
            interesting_files.append({
                "ino": ino,
                "path": path,
                "size": size,
                "uid": uid,
                "mtime": datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S") if mtime > 0 else "",
            })

    print("\n=== SURVIVING TOP/SECOND-LEVEL DIRECTORIES (WITH INODE IDs) ===")
    for dpath, dino in sorted(dir_roots.items())[:80]:
        print(f"  ino={dino:<10} {dpath}")

    print("\n=== SURVIVING FILES BY DIRECTORY BUCKET ===")
    for bucket, (cnt, tot) in sorted(summary.items(), key=lambda x: (-x[1][1], x[0]))[:60]:
        print(f"  {bucket:<38} {cnt:>8} files   {tot / (1024**2):>10.2f} MiB")

    out_report = {
        "total_gib": total_gib,
        "used_gib": used_gib,
        "active_groups": len(candidates),
        "surviving_groups": surviving_groups,
        "dead_groups": dead_groups,
        "surviving_inodes": len(inode_meta),
        "inferred_top_names": inferred_top_names,
        "dir_roots": dir_roots,
        "buckets": {k: {"files": v[0], "bytes": v[1]} for k, v in summary.items()},
        "user_files_sample": sorted(interesting_files, key=lambda x: (-x["size"], x["path"]))[:500],
        "total_user_files": len(interesting_files),
    }
    with open("surviving_inventory.json", "w", encoding="utf-8") as f:
        json.dump(out_report, f, ensure_ascii=False, indent=2)
    print(f"\nSaved detailed inventory ({len(interesting_files)} user/custom files) to surviving_inventory.json")


if __name__ == "__main__":
    main()
