#!/usr/bin/env python3
"""
Surgical read-only ext4 file & directory extractor for /dev/rdiskX.
Supports --max-file-mb to automatically skip huge VM images / build artifacts while rescuing all code/docs/configs.
"""
import argparse
import glob
import os
import shutil
import struct
import sys
import time


def autodetect_rdisk():
    for cand in sorted(glob.glob("/dev/rdisk*")):
        base = os.path.basename(cand)
        if base in ("rdisk0", "rdisk1", "rdisk2", "rdisk3") or "s" in base[5:]:
            continue
        try:
            fd = os.open(cand, os.O_RDONLY)
            sb = os.pread(fd, 4096, 0)[1024:2048]
            os.close(fd)
            if struct.unpack_from("<H", sb, 0x38)[0] == 0xEF53:
                return cand
        except OSError:
            continue
    return "/dev/rdisk4"


class SurgicalExt4Extractor:
    def __init__(self, dev_path=None):
        if dev_path is None:
            dev_path = autodetect_rdisk()
        self.dev_path = dev_path
        self.fd = os.open(dev_path, os.O_RDONLY)
        blk0 = os.pread(self.fd, 4096, 0)
        sb = blk0[1024:2048]
        magic = struct.unpack_from("<H", sb, 0x38)[0]
        if magic != 0xEF53:
            raise RuntimeError(f"Invalid ext4 superblock magic on {dev_path}: {magic:#x}")

        log_bs = struct.unpack_from("<I", sb, 0x18)[0]
        self.block_size = 1024 << log_bs
        self.blocks_per_group = struct.unpack_from("<I", sb, 0x20)[0]
        self.inodes_per_group = struct.unpack_from("<I", sb, 0x28)[0]
        self.inode_size = struct.unpack_from("<H", sb, 0x58)[0]
        incompat = struct.unpack_from("<I", sb, 0x60)[0]
        self.is_64bit = bool(incompat & 0x80)
        blocks_lo = struct.unpack_from("<I", sb, 0x04)[0]
        blocks_hi = struct.unpack_from("<I", sb, 0x150)[0] if self.is_64bit else 0
        self.blocks_count = blocks_lo | (blocks_hi << 32)
        self.desc_size = struct.unpack_from("<H", sb, 0xFE)[0] if self.is_64bit else 32
        if self.desc_size == 0:
            self.desc_size = 64 if self.is_64bit else 32
        self.groups_count = (self.blocks_count + self.blocks_per_group - 1) // self.blocks_per_group
        self.gdt = self._load_gdt()

    def _load_gdt(self):
        total = self.groups_count * self.desc_size
        blks = (total + self.block_size - 1) // self.block_size
        start = 1 if self.block_size > 1024 else 2
        data = os.pread(self.fd, blks * self.block_size, start * self.block_size)
        return data[:total]

    def read_block_safe(self, blk_no):
        try:
            return os.pread(self.fd, self.block_size, blk_no * self.block_size)
        except OSError:
            return None

    def read_inode(self, ino):
        group = (ino - 1) // self.inodes_per_group
        idx = (ino - 1) % self.inodes_per_group
        gd = self.gdt[group * self.desc_size:(group + 1) * self.desc_size]
        it_lo = struct.unpack_from("<I", gd, 0x08)[0]
        it_hi = struct.unpack_from("<I", gd, 0x28)[0] if self.desc_size >= 64 else 0
        it_blk = it_lo | (it_hi << 32)
        byte_off = idx * self.inode_size
        blk = it_blk + (byte_off // self.block_size)
        in_blk = byte_off % self.block_size
        raw_blk = self.read_block_safe(blk)
        if raw_blk is None:
            return None
        return raw_blk[in_blk:in_blk + self.inode_size]

    def walk_extents(self, node_bytes):
        if len(node_bytes) < 12:
            return [], 0
        magic, entries, _max, depth = struct.unpack_from("<HHHH", node_bytes, 0)
        if magic != 0xF30A or entries > 340:
            return [], 1
        out = []
        bad_idx_blks = 0
        if depth == 0:
            for i in range(entries):
                off = 12 + i * 12
                ee_block, ee_len, ee_start_hi, ee_start_lo = struct.unpack_from("<IHHI", node_bytes, off)
                unwritten = ee_len > 32768
                real_len = ee_len - 32768 if unwritten else ee_len
                phys = ee_start_lo | (ee_start_hi << 32)
                out.append((ee_block, real_len, 0 if unwritten else phys))
        else:
            for i in range(entries):
                off = 12 + i * 12
                _ei_block, ei_leaf_lo, ei_leaf_hi, _ = struct.unpack_from("<IIHH", node_bytes, off)
                leaf_blk = ei_leaf_lo | (ei_leaf_hi << 32)
                leaf = self.read_block_safe(leaf_blk)
                if leaf is None:
                    bad_idx_blks += 1
                    continue
                sub, sub_bad = self.walk_extents(leaf)
                out.extend(sub)
                bad_idx_blks += sub_bad
        return out, bad_idx_blks

    def list_dir(self, dir_ino):
        raw = self.read_inode(dir_ino)
        if raw is None:
            return None, 1
        flags = struct.unpack_from("<I", raw, 0x20)[0]
        if not (flags & 0x80000):
            return [], 0
        exts, bad_idx = self.walk_extents(raw[0x28:0x28 + 60])
        entries = []
        bad_blks = bad_idx
        for _l_blk, count, p_blk in exts:
            if p_blk == 0:
                continue
            for i in range(count):
                blk = self.read_block_safe(p_blk + i)
                if blk is None:
                    bad_blks += 1
                    continue
                pos = 0
                while pos + 8 <= len(blk):
                    d_ino, rec_len, name_len, ftype = struct.unpack_from("<IHBB", blk, pos)
                    if rec_len < 8 or pos + rec_len > len(blk):
                        break
                    if d_ino != 0 and name_len > 0:
                        name = blk[pos + 8:pos + 8 + name_len].decode("utf-8", errors="replace")
                        if name not in (".", ".."):
                            entries.append((name, d_ino, ftype))
                    pos += rec_len
        return entries, bad_blks

    def extract_file(self, ino, dst_path, max_file_bytes=0):
        raw = self.read_inode(ino)
        if raw is None:
            return "FAILED_INODE", 0, 0, 1
        mode = struct.unpack_from("<H", raw, 0x00)[0]
        size_lo = struct.unpack_from("<I", raw, 0x04)[0]
        size_hi = struct.unpack_from("<I", raw, 0x6C)[0]
        size = size_lo | (size_hi << 32) if (mode & 0xF000) == 0x8000 else size_lo
        mtime = struct.unpack_from("<I", raw, 0x10)[0]
        atime = struct.unpack_from("<I", raw, 0x08)[0]

        if (mode & 0xF000) == 0x8000 and max_file_bytes > 0 and size > max_file_bytes:
            return "SKIPPED_LARGE_FILE", size, 0, 0

        os.makedirs(os.path.dirname(dst_path), exist_ok=True)

        # Symlink
        if (mode & 0xF000) == 0xA000:
            if size < 60:
                target = raw[0x28:0x28 + size].decode("utf-8", errors="replace")
            else:
                exts, _ = self.walk_extents(raw[0x28:0x28 + 60])
                blk = self.read_block_safe(exts[0][2]) if exts and exts[0][2] else None
                if blk is None:
                    return "FAILED_SYMLINK", size, 0, 1
                target = blk[:size].decode("utf-8", errors="replace")
            if os.path.lexists(dst_path):
                os.unlink(dst_path)
            os.symlink(target, dst_path)
            return "OK_SYMLINK", size, 1, 0

        if (mode & 0xF000) != 0x8000:
            return "SKIPPED_SPECIAL", 0, 0, 0

        flags = struct.unpack_from("<I", raw, 0x20)[0]
        if size == 0 or not (flags & 0x80000):
            with open(dst_path, "wb"):
                pass
            if mtime > 0:
                os.utime(dst_path, (atime or mtime, mtime))
            return "OK", 0, 0, 0

        exts, bad_idx = self.walk_extents(raw[0x28:0x28 + 60])
        ok_blks = 0
        bad_blks = bad_idx

        with open(dst_path, "wb") as out:
            out.truncate(size)
            for l_blk, count, p_blk in exts:
                if p_blk == 0:
                    ok_blks += count
                    continue
                step = 32
                for off in range(0, count, step):
                    c = min(step, count - off)
                    file_pos = (l_blk + off) * self.block_size
                    if file_pos >= size:
                        break
                    write_len = min(c * self.block_size, size - file_pos)
                    try:
                        chunk = os.pread(self.fd, c * self.block_size, (p_blk + off) * self.block_size)
                        out.seek(file_pos)
                        out.write(chunk[:write_len])
                        ok_blks += c
                    except OSError:
                        for bi in range(c):
                            b_pos = (l_blk + off + bi) * self.block_size
                            if b_pos >= size:
                                break
                            b_len = min(self.block_size, size - b_pos)
                            blk = self.read_block_safe(p_blk + off + bi)
                            if blk is not None:
                                out.seek(b_pos)
                                out.write(blk[:b_len])
                                ok_blks += 1
                            else:
                                bad_blks += 1

        if mtime > 0:
            try:
                os.utime(dst_path, (atime or mtime, mtime))
            except OSError:
                pass
        try:
            os.chmod(dst_path, mode & 0o777)
        except OSError:
            pass

        status = "OK" if bad_blks == 0 else "PARTIAL_BAD_BLOCKS"
        return status, size, ok_blks, bad_blks

    def extract_tree(self, root_ino, dst_root, manifest_fp, rel_prefix="", max_file_bytes=0, skip_dirs=None):
        if skip_dirs is None:
            skip_dirs = set()
        entries, bad_dir = self.list_dir(root_ino)
        if entries is None:
            manifest_fp.write(f"DIR_INODE_ERR\t{rel_prefix or '/'}\tino={root_ino}\n")
            return {"ok_files": 0, "partial_files": 0, "failed_files": 1, "skipped_large": 0, "bytes": 0}
        if bad_dir > 0:
            manifest_fp.write(f"DIR_PARTIAL_ERR({bad_dir}_bad_blks)\t{rel_prefix or '/'}\tino={root_ino}\n")

        os.makedirs(dst_root, exist_ok=True)
        stats = {"ok_files": 0, "partial_files": 0, "failed_files": 0, "skipped_large": 0, "bytes": 0}

        for name, c_ino, ftype in entries:
            safe_name = name.replace("/", "_").replace("\x00", "_")
            if safe_name in skip_dirs:
                manifest_fp.write(f"SKIPPED_DIR\t{rel_prefix}/{safe_name}\tino={c_ino}\n")
                continue
            c_rel = f"{rel_prefix}/{safe_name}" if rel_prefix else safe_name
            c_dst = os.path.join(dst_root, safe_name)

            is_dir = (ftype == 2)
            if ftype == 0:
                iraw = self.read_inode(c_ino)
                if iraw is not None and (struct.unpack_from("<H", iraw, 0)[0] & 0xF000) == 0x4000:
                    is_dir = True

            if is_dir:
                sub = self.extract_tree(c_ino, c_dst, manifest_fp, c_rel, max_file_bytes, skip_dirs)
                for k in stats:
                    stats[k] += sub[k]
            else:
                st, sz, ok_b, bad_b = self.extract_file(c_ino, c_dst, max_file_bytes=max_file_bytes)
                manifest_fp.write(f"{st}\t{c_rel}\tsize={sz}\tok_blks={ok_b}\tbad_blks={bad_b}\n")
                if st.startswith("OK"):
                    stats["ok_files"] += 1
                    stats["bytes"] += sz
                elif st == "PARTIAL_BAD_BLOCKS":
                    stats["partial_files"] += 1
                    stats["bytes"] += sz
                elif st == "SKIPPED_LARGE_FILE":
                    stats["skipped_large"] += 1
                elif st.startswith("FAILED"):
                    stats["failed_files"] += 1
        manifest_fp.flush()
        return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default=None)
    ap.add_argument("--ino", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-file-mb", type=float, default=0, help="Skip files larger than N MiB (0 = no limit)")
    ap.add_argument("--skip-dir", action="append", default=[], help="Directory basenames to skip")
    ap.add_argument("--manifest", default="rescue_manifest.tsv")
    args = ap.parse_args()

    ex = SurgicalExt4Extractor(args.dev)
    print(f"Using device {ex.dev_path}")
    max_b = int(args.max_file_mb * 1024 * 1024) if args.max_file_mb > 0 else 0

    raw = ex.read_inode(args.ino)
    if raw is None:
        print(f"ERROR: Target inode {args.ino} is unreadable!", file=sys.stderr)
        sys.exit(1)

    mode = struct.unpack_from("<H", raw, 0)[0]
    t0 = time.time()
    with open(args.manifest, "a", encoding="utf-8") as mf:
        if (mode & 0xF000) == 0x4000:
            stats = ex.extract_tree(args.ino, args.out, mf, rel_prefix=os.path.basename(args.out), max_file_bytes=max_b, skip_dirs=set(args.skip_dir))
            print(
                f"[{args.out}] Done in {time.time() - t0:.1f}s! "
                f"OK: {stats['ok_files']}, Partial: {stats['partial_files']}, "
                f"SkippedLarge: {stats['skipped_large']}, Failed: {stats['failed_files']}, "
                f"Extracted: {stats['bytes'] / (1024**2):.2f} MiB"
            )
        else:
            st, sz, ok_b, bad_b = ex.extract_file(args.ino, args.out, max_file_bytes=max_b)
            mf.write(f"{st}\t{args.out}\tsize={sz}\tok_blks={ok_b}\tbad_blks={bad_b}\n")
            print(f"[{args.out}] {st} ({sz} bytes)")


if __name__ == "__main__":
    main()
