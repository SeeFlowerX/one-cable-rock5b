# `one-cable-rock5b` —— 仅靠一根 C2C 线的 ROCK 5B 绝境抢救、免网线直连与智能无级风扇工具箱

当一台 **Radxa ROCK 5B (RK3588)** 突然变砖（蓝绿灯常亮），而你手边**没有 USB 转 TTL 串口模块、没有 TF 卡、没有 eMMC、没有 M.2 NVMe 硬盘盒、没有显示器、没有网线、甚至没有独立电源适配器**——只有一台笔记本电脑和**一根普通的 USB-C to USB-C (C2C) 数据线**时，能做到什么程度？

本仓库整理了从**内存级无损诊断 -> 绕过 Type-C PD 握手断电深坑 -> 改造开发板为硬件只读坏块容错“硬盘盒” -> 用户态重建 `0E` 坏块损毁的 `ext4` 目录树 -> NVMe SMART 取证与底层安全擦除 -> 30 MiB/s 免 `sudo` 流式重刷主线系统 -> 单根 C2C 线跨平台（macOS / Win11 / Linux）免驱虚拟串口+零网关自动发 IP 虚拟网卡 -> 双温域融合无级智能风扇**的全套补丁、脚本、工具与**开箱即用的预编译固件**。

![单线全链路架构总览](article/images/01_c2c_lifeline_arch.png)

---

## 目录结构

| 目录 / 文件 | 说明 |
| :--- | :--- |
| [`prebuilt/`](prebuilt/README.md) | **4 套开箱即用的预编译 U-Boot 二进制**：① 虚拟串口 + `nvme smart/format/check` 管理版；② 硬件只读 + 坏块容错 UMS 救数据版；③ `64KB` 大缓冲 `30 MiB/s` 免 `sudo` 高速刷盘版；④ 防电脑 C 口掉电 + 带 1.5s 非阻塞串口救援窗口的板载 16MB SPI 升级版。 |
| [`patches/`](patches/) | 基于主线 U-Boot 的 3 个核心补丁（修复 `FUSB302` `HARD_RESET` 断电、`LBA 0` 损毁时拒绝回退备份 GPT、UMS 坏块死锁、32 位容量溢出，并新增 `nvme smart` / `format` / `check` / `wrtest` 指令）。 |
| [`scripts/build_all_uboot.sh`](scripts/build_all_uboot.sh) | 一键可复现构建脚本（支持 Apple Silicon macOS Docker 离线构建与 Linux 原生/交叉编译）。 |
| [`tools/uboot_console.py`](tools/uboot_console.py) | 免串口线 USB CDC ACM 交互客户端（内置 `DTR=True` 握手、CRC32 内存文件读写与 YMODEM 传输）。 |
| [`tools/rkflash/`](tools/rkflash/) | 基于 `libusb-1.0` 的免 `sudo` 高速流式刷盘工具（支持 `xz -dc` 管道直刷、块级增量秒打补丁与 5 点扇区回读校验）。 |
| [`tools/ext4_rescue/`](tools/ext4_rescue/README.md) | 当 `LBA 0` 与 `/` 顶层目录 Inode 均落入 `0E` (`0x2281`) 坏块时，基于 GDT 跳块扫描与 `..` 父指针反向重建整棵目录树并按 4KB 容错提取数据的纯 Python 工具。 |
| [`c2c-headless-kit/`](c2c-headless-kit/) | **单根 C2C 线玩转无网线 ROCK 5B 套件**：自动修补 Linux 6.18+ DTB，开启 `CDC-ACM` 虚拟串口 + `CDC-NCM` 虚拟网卡，自带不抢宿主机 Wi-Fi 的零网关 DHCP 服务（插上任意 Mac / Win11 秒连 `ssh root@10.55.0.2`）、**借道宿主机局域网代理（Clash/Mihomo/Surge 等）的免配置外网共享 + 无 RTC 电池开机自动对时 + Tailscale 单线组网自适应**，以及 `5V C2C <-> 60W 满血` 自动功耗切换。 |
| [`smart-fan/`](smart-fan/) | **SoC + NVMe 双温域融合无级智能风扇**：1Hz 采样、主动照顾无缓 NVMe 固态温度、`dT/dt` 升温导数预判、Hermite 无级平滑变速与 4 阶防涌流软启动（防止 5V C 口被风扇启动冲击拉垮）。 |
| [`article/`](article/one-cable-save-rock5b.md) | 完整图文复盘长文与 5 张高清架构/盘面/曲线配图生成脚本。 |

---

## 三分钟极速上手

### 场景 A：板子无法开机，单线进内存 U-Boot 看串口与 NVMe SMART 健康度

```bash
# 1. 编译轻量 Maskrom 加载器 rkusbboot (macOS: brew install libusb pkg-config)
git clone https://github.com/RadxaNaoki/rkusbboot.git && make -C rkusbboot

# 2. 按住板载 MASKROM 键插入 C2C 线 2 秒松手（仅绿灯亮），推入管理版 U-Boot（纯内存运行，不改原盘一字节）
./rkusbboot/rkusbboot prebuilt/u-boot-acm-admin-471.bin prebuilt/u-boot-acm-admin-472.bin

# 3. 直接在电脑上查看 NVMe 0E 错误日志与 478 格全盘响应延迟矩阵
python3 tools/uboot_console.py exec --show-banner "pci enum" "nvme scan" "nvme smart" "nvme check 478"
```

### 场景 B：无硬盘盒、免 `sudo` 单线 `30 MiB/s` 重刷主线系统

```bash
make -C tools/rkflash

# 按住 MASKROM 插入 C2C 线 2 秒，推入 64KB 加速版 Rockusb 固件
./rkusbboot/rkusbboot prebuilt/u-boot-rockusb-fast-471.bin prebuilt/u-boot-rockusb-fast-472.bin
sleep 4

# 流式解压刷入并自动完成 5 处关键扇区回读校验（以解压后 7079985152 字节镜像为例）
xz -dc Armbian_26.11_Rock-5b_current_6.18.img.xz | ./tools/rkflash/rkflash flash 7079985152
```

### 场景 C：在已运行的 ROCK 5B 上安装单线直连套件（含宿主机代理共享外网）与双温域智能风扇

```bash
# 安装 C2C 虚拟串口 + 虚拟网卡 + 零网关自动 DHCP + 宿主机代理共享外网探测
# 默认自动探测宿主机 10.55.0.10 上的 7890 / 7897 / 10808 / 10809 端口（需在宿主机 Clash/Mihomo/Surge 开启“允许局域网连接 / Allow LAN”）
# 若你的代理软件使用自定义端口，可通过 C2C_PROXY_PORTS 指定：
sudo C2C_PROXY_PORTS="7890 7897 10808" ./c2c-headless-kit/install.sh

# 安装 SoC + NVMe 双温域无级智能风扇
sudo ./smart-fan/install.sh
smart-fan status
```

> **提示（配合宿主机代理软件无痛共享外网）**：无需折腾 macOS“互联网共享”或 Windows ICS（避免网段被强改或重启失效），只需打开电脑上代理客户端的 **“允许局域网连接（Allow LAN）”**，板子上的 `c2c-proxy-helper.sh` 会自动探测 `10.55.0.10:<端口>` 并完成三件事：
> 1. **无 RTC 电池开机自动对时**：冷启动通过代理读取 HTTPS `Date:` 响应头秒级校准 UTC 时间（彻底解决无纽扣电池导致 `apt` 报 `InRelease is not valid yet` 证书未生效死锁）；
> 2. **APT / Shell 自动挂代理**：通过 `Acquire::http/https::Proxy-Auto-Detect` 与 `/etc/profile.d` 实现插电脑 C2C 自动走宿主机代理、换插路由器网线自动切回 `DIRECT` 直连；
> 3. **Tailscale 单线组网支持**：通过 `ExecStart` 包装脚本将动态探测到的代理注入 `tailscaled` 环境（绕过 `systemd` 先解析 `EnvironmentFile` 后执行 `ExecStartPre` 的经典陷阱），单根 C2C 线也能直接把板子挂入 Tailscale 异地虚拟局域网！

---

## License

工具代码、脚本与配图采用 [MIT License](LICENSE)；U-Boot 补丁及预编译固件遵循上游 `GPL-2.0+` 协议。
