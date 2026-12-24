# 用户态 `ext4` 坏块容错扫描与孤儿目录树重建工具 (`tools/ext4_rescue/`)

当 NVMe SSD 发生严重的 `0E` (`status = 0x2281` Unrecovered Read Error) 介质损坏，导致：
1. `LBA 0` 主 GPT 分区表损毁；
2. 根目录 `/` (`ino = 2`) 或用户主目录 `/home/<user>` 所在的早期块组（Group `0..15`）Inode Table 落入物理坏块区；

常规的 `mount -o ro`、`debugfs`、`ext4fuse` 会在读取 `Inode 2` 的第一步直接报 `Input/output error (EIO)` 退出。本目录的两个纯 Python 标准库脚本配合 `prebuilt/u-boot-ums-ro-471/472.bin`（只读容错 UMS 桥），可在**无硬盘盒、不改写原盘一字节**的前提下完成抢救：

## 1. `scan_surviving_ext4.py` —— 粗粒度跳块扫描与 `..` 父指针目录树重建

```bash
# macOS 下请务必传入 /dev/rdiskX 原始字符设备，避开缓冲块设备的内核预读放大
sudo python3 tools/ext4_rescue/scan_surviving_ext4.py /dev/rdisk4
```

- 直接解析主 `ext4_super_block` 与 64-bit 块组描述符表（GDT），秒级跳过 `EXT4_BG_INODE_UNINIT` 空块组；
- 首尾双探针识别整块全灭的 FTL 超级块并毫秒级跳过，存活块组按 `128 KiB -> 32 KiB -> 4 KiB` 自适应降级读取；
- 利用 `ext4` Orlov 目录分配器跨块组分散特征与子目录数据块内的 `..` (`dotdot_ino`) 父指针，反向拼出完整目录层级并输出 `surviving_inventory.json`。

## 2. `rescue_extract.py` —— 外科手术式 `ddrescue` 4KB 级坏块补零提取器

```bash
# 按重建清单中查到的目录或文件 Inode 号精确提取（自动跳过 >200MB 的大镜像）
sudo python3 tools/ext4_rescue/rescue_extract.py \
  --dev /dev/rdisk4 \
  --ino 131073 \
  --out ./rescued_workspace \
  --max-file-mb 200 \
  --manifest rescue_manifest.tsv
```

- 支持多层 `ext4` Extent B+ 树（`depth > 0`）与稀疏未初始化块；
- 正常区 `128 KiB` 满速批量 `pread`，命中坏块自动退化至 `4 KiB` 逐块读取，仅对真正报错的 `4 KiB` 块补零并在 `rescue_manifest.tsv` 中标注 `PARTIAL_BAD_BLOCKS`。
