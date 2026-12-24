# 预编译 U-Boot 救援与管理固件 (`prebuilt/`)

本目录提供针对 **Radxa ROCK 5B (RK3588)** 预编译并实机验证通过的 **4 套 U-Boot 固件**。无需编译，只需一根 C2C 数据线即可在 macOS / Linux 下通过 `rkusbboot` 直接注入板端内存运行（不触碰板载 SPI 或硬盘任何数据），或按需升级板载 16MB SPI 闪存。

## 固件清单与用途对照

| 固件文件 | 运行位置 | 核心功能与适用场景 |
| :--- | :--- | :--- |
| `u-boot-acm-admin-471.bin`<br>`u-boot-acm-admin-472.bin` | **纯内存运行**<br>(Maskrom 加载) | **虚拟串口诊断 + NVMe 底层管理工具版**：关闭 `FUSB302` 防 Mac C 口断电，把 Type-C 口虚拟为 `/dev/cu.usbmodem*` 串口控制台；内置扩展的 **`nvme smart`**（读取 `0E` 与 Error Log）、**`nvme format`**（安全擦除重置 FTL）、**`nvme check`**（热点与全盘延迟矩阵扫描）、**`nvme wrtest`**（不可压缩随机写+回读校验）。 |
| `u-boot-ums-ro-471.bin`<br>`u-boot-ums-ro-472.bin` | **纯内存运行**<br>(Maskrom 加载) | **硬件级只读 + 坏块容错“USB 硬盘盒”版**：修复主线 U-Boot 备份 GPT 回退、遇到坏块 USB 端点死锁、32 位容量溢出 3 个 Bug，将故障 NVMe 分区安全映射为宿主机只读块设备（如 `/dev/rdisk4`）抢救数据。 |
| `u-boot-rockusb-fast-471.bin`<br>`u-boot-rockusb-fast-472.bin` | **纯内存运行**<br>(Maskrom 加载) | **免 `sudo` 高速刷盘版**：开启 `64KB` 大块端点缓冲，自动挂载 `rockusb 0 nvme 0`，配合 `tools/rkflash` 在 macOS / Linux 下跑满 USB 2.0 极限带宽（`~30 MiB/s`）流式刷写新系统并自动回读校验。 |
| `u-boot-spi-c2c.bin` | **板载 16MB SPI**<br>(`mx25u12835f`) | **板载 SPI 永久升级版**：彻底解决出厂老版 SPI U-Boot 插电脑 C 口做 PD 握手导致断电无法开机的问题；每次冷启动自带 **1.5 秒非阻塞 USB 虚拟串口救援窗口**（不连串口终端时自动跳过，无感直进 NVMe Linux 系统）。 |

## SHA-256 校验值

```text
2853a0da7ab895af43d50615af73eccf0694115dd0202483ee1c93c9071a42c3  u-boot-acm-admin-471.bin
4bc5c44b1c6e068c3f57c8b3d8d81030f48a5b2071654bca463d1a0ce5a50fe5  u-boot-acm-admin-472.bin
2853a0da7ab895af43d50615af73eccf0694115dd0202483ee1c93c9071a42c3  u-boot-ums-ro-471.bin
59bf7ebec8b20d69031659194c8c894e329fb72fbe00bdf3712dfc624c8d65ab  u-boot-ums-ro-472.bin
2853a0da7ab895af43d50615af73eccf0694115dd0202483ee1c93c9071a42c3  u-boot-rockusb-fast-471.bin
3eae4764a2dc531f94e64d92e2078353f1d9ef8e0cb8e5679e5ee25fe1027af9  u-boot-rockusb-fast-472.bin
7a58d98b722bedc0531c1cfbf5cc85317fb3a19c1a7516772049dbcc97bee538  u-boot-spi-c2c.bin
```

## 快速加载示例（macOS / Linux）

1. 按住 ROCK 5B 上的 `MASKROM` 按键插入 C2C 数据线，保持 2 秒松手（仅绿灯常亮，蓝灯熄灭）。
2. 使用 [`RadxaNaoki/rkusbboot`](https://github.com/RadxaNaoki/rkusbboot) 将固件推进内存运行：

```bash
# 例 1：进入虚拟串口 + NVMe SMART/Format 诊断终端
rkusbboot prebuilt/u-boot-acm-admin-471.bin prebuilt/u-boot-acm-admin-472.bin
python3 tools/uboot_console.py exec --show-banner "pci enum" "nvme scan" "nvme smart" "nvme check 478"

# 例 2：进入免 sudo 30MiB/s 高速刷机模式
rkusbboot prebuilt/u-boot-rockusb-fast-471.bin prebuilt/u-boot-rockusb-fast-472.bin
sleep 4
xz -dc Armbian_Rock-5b.img.xz | ./tools/rkflash/rkflash flash <解压后精确字节数>
```
