#!/usr/bin/env python3
"""
Generate the 5 high-DPI technical illustrations for the one-cable-rock5b article.

Usage:
    python3 article/generate_diagrams.py
"""

from __future__ import annotations

import os
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

OUT_DIR = Path(__file__).resolve().parent / "images"
OUT_DIR.mkdir(parents=True, exist_ok=True)

CJK_FONT_CANDIDATES = [
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]

MONO_FONT_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Monaco.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
]


def find_font_path(candidates: list[str]) -> str:
    for p in candidates:
        if os.path.exists(p):
            return p
    raise FileNotFoundError(f"No suitable font found among {candidates}")


CJK_PATH = find_font_path(CJK_FONT_CANDIDATES)
MONO_PATH = find_font_path(MONO_FONT_CANDIDATES)


def cjk(size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(CJK_PATH, size=size, index=index)
    except Exception:
        return ImageFont.truetype(CJK_PATH, size=size)


def cjk_bold(size: int) -> ImageFont.FreeTypeFont:
    # Hiragino Sans GB.ttc index 2 or 0; try index 2 (W6 bold) if present, else fallback
    if "Hiragino" in CJK_PATH:
        for idx in (2, 1, 0):
            try:
                return ImageFont.truetype(CJK_PATH, size=size, index=idx)
            except Exception:
                continue
    return cjk(size, 0)


def mono(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    idx = 1 if (bold and MONO_PATH.endswith(".ttc")) else 0
    try:
        return ImageFont.truetype(MONO_PATH, size=size, index=idx)
    except Exception:
        return ImageFont.truetype(MONO_PATH, size=size)


def draw_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    fill: str = "#FFFFFF",
    outline: str = "#CBD5E1",
    width: int = 2,
    radius: int = 16,
    shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = box
    if shadow:
        draw.rounded_rectangle(
            (x0 + 3, y0 + 5, x1 + 3, y1 + 5),
            radius=radius,
            fill="#E2E8F0",
        )
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    bg: str,
    fg: str = "#FFFFFF",
    pad_x: int = 14,
    pad_y: int = 6,
    radius: int = 10,
) -> tuple[int, int, int, int]:
    x, y = xy
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    box = (x, y, x + tw + pad_x * 2, y + th + pad_y * 2)
    draw.rounded_rectangle(box, radius=radius, fill=bg)
    draw.text((x + pad_x, y + pad_y - bbox[1]), text, font=font, fill=fg)
    return box


def draw_arrow_h(
    draw: ImageDraw.ImageDraw,
    x0: int,
    x1: int,
    y: int,
    color: str = "#2563EB",
    width: int = 4,
    bidirectional: bool = False,
) -> None:
    draw.line((x0, y, x1, y), fill=color, width=width)
    ah = 11
    if x1 >= x0:
        draw.polygon([(x1, y), (x1 - ah * 1.4, y - ah), (x1 - ah * 1.4, y + ah)], fill=color)
        if bidirectional:
            draw.polygon([(x0, y), (x0 + ah * 1.4, y - ah), (x0 + ah * 1.4, y + ah)], fill=color)
    else:
        draw.polygon([(x1, y), (x1 + ah * 1.4, y - ah), (x1 + ah * 1.4, y + ah)], fill=color)


def draw_arrow_v(
    draw: ImageDraw.ImageDraw,
    x: int,
    y0: int,
    y1: int,
    color: str = "#2563EB",
    width: int = 4,
) -> None:
    draw.line((x, y0, x, y1), fill=color, width=width)
    ah = 10
    if y1 >= y0:
        draw.polygon([(x, y1), (x - ah, y1 - ah * 1.4), (x + ah, y1 - ah * 1.4)], fill=color)
    else:
        draw.polygon([(x, y1), (x - ah, y1 + ah * 1.4), (x + ah, y1 + ah * 1.4)], fill=color)


# ==============================================================================
# Diagram 1: Single C2C Cable Full Lifecycle Architecture
# ==============================================================================
def gen_01_lifeline_arch() -> Path:
    W, H = 2000, 1180
    img = Image.new("RGB", (W, H), "#F8FAFC")
    d = ImageDraw.Draw(img)

    # Top title banner
    d.rectangle((0, 0, W, 118), fill="#0F172A")
    d.text((48, 24), "一根 C2C 数据线救活变砖 ROCK 5B：从内存无损取证到免网线主线工作站", font=cjk_bold(34), fill="#F8FAFC")
    d.text(
        (48, 72),
        "零串口模块 · 零硬盘盒 · 零 TF/eMMC · 零显示器 · 零网线 · 零独立电源 —— 全链路 5 阶段协议演进总览",
        font=cjk(21),
        fill="#94A3B8",
    )

    # Left Host column
    host_box = (44, 152, 464, 1126)
    draw_card(d, host_box, fill="#FFFFFF", outline="#94A3B8", width=2, radius=20)
    draw_badge(d, (72, 178), "宿主机 Host (Mac / Win11 / Linux)", cjk_bold(20), bg="#1E293B")

    host_items = [
        ("1. Maskrom 内存注入", "rkusbboot (libusb)", "无需拆盘，将定制 SPL + U-Boot\n直接推入板载 LPDDR5 内存运行", "#EFF6FF", "#2563EB"),
        ("2. 虚拟串口交互诊断", "uboot_console.py (DTR=1)", "通过 USB CDC ACM 直连 U-Boot\n读取 SMART 0E 与全盘坏块矩阵", "#F0FDF4", "#16A34A"),
        ("3. 用户态 ext4 孤儿抢救", "scan & rescue_extract.py", "对接只读补零 UMS 块设备\n借 .. 父指针反向重建损毁目录树", "#FFFBEB", "#D97706"),
        ("4. 免 sudo 流式高速刷机", "rkflash (29.6 MiB/s)", "xz -dc 管道直刷 6.75GiB 镜像\n自动回读校验 5 处关键 LBA 扇区", "#FAF5FF", "#9333EA"),
        ("5. 免网线跨平台直连开发", "ssh root@10.55.0.2 (<1ms)", "原生免驱识别虚拟网卡 + 虚拟串口\n宿主机 Wi-Fi 外网路由零冲突", "#ECFEFF", "#0891B2"),
    ]
    y = 240
    for title, sub, desc, bg, accent in host_items:
        box = (68, y, 440, y + 158)
        d.rounded_rectangle(box, radius=14, fill=bg, outline=accent, width=2)
        d.text((86, y + 14), title, font=cjk_bold(21), fill="#0F172A")
        d.text((86, y + 46), sub, font=mono(17, bold=True), fill=accent)
        d.multiline_text((86, y + 78), desc, font=cjk(17), fill="#334155", spacing=6)
        y += 174

    # Center USB-C Cable Lifeline spine
    spine_box = (504, 152, 756, 1126)
    draw_card(d, spine_box, fill="#0F172A", outline="#38BDF8", width=3, radius=20)
    d.text((542, 180), "单根 C2C 数据线", font=cjk_bold(24), fill="#38BDF8")
    d.text((536, 214), "ROCK 5B Type-C OTG", font=mono(17, bold=True), fill="#E2E8F0")

    cable_specs = [
        ("VBUS 供电", "5.0V USB-C 直供\n禁用 PD HARD_RESET\n启动期 4 核软限流防欠压", "#1E293B", "#F59E0B"),
        ("D+ / D- 数据", "USB 2.0 High-Speed\n480 Mbps 复用通道\n动态切换 5 种设备形态", "#1E293B", "#38BDF8"),
        ("硬件救援入口", "板载 MASKROM 按键\n按住插线 2 秒即进\nSPI 刷坏亦 100% 兜底", "#1E293B", "#34D399"),
    ]
    cy = 278
    for stitle, sdesc, sbg, scol in cable_specs:
        d.rounded_rectangle((526, cy, 734, cy + 168), radius=14, fill=sbg, outline=scol, width=2)
        d.text((544, cy + 16), stitle, font=cjk_bold(20), fill=scol)
        d.multiline_text((544, cy + 52), sdesc, font=cjk(17), fill="#CBD5E1", spacing=8)
        cy += 196

    d.rounded_rectangle((526, 882, 734, 1096), radius=14, fill="#172554", outline="#60A5FA", width=2)
    d.text((544, 900), "双供电自适应", font=cjk_bold(20), fill="#93C5FD")
    d.multiline_text(
        (544, 936),
        "• 接电脑 C 口 (5V):\n  4 核省电 + 软启风扇\n• 接 60W PD 充电器:\n  1.5s 超时自动盲启\n  满血 8 核 2.4GHz",
        font=cjk(16),
        fill="#E2E8F0",
        spacing=7,
    )

    # Right Target ROCK 5B stages
    board_box = (796, 152, 1956, 1126)
    draw_card(d, board_box, fill="#FFFFFF", outline="#94A3B8", width=2, radius=20)
    draw_badge(d, (824, 178), "目标板 Radxa ROCK 5B (RK3588 + 16MB SPI + M.2 NVMe SSD)", cjk_bold(20), bg="#0F172A")

    stages = [
        (
            "阶段 ①  BootROM Maskrom 裸机救援态",
            "VID:PID 0x2207:0x350b",
            "主分区表 LBA 0 与 /boot 落入 0E 坏块导致启动崩溃（蓝绿灯常亮）。\n按住板载 MASKROM 键上电绕过全部损坏介质，完全在内存中注入定制引导链。",
            "#EFF6FF",
            "#2563EB",
        ),
        (
            "阶段 ②  内存 U-Boot #1：虚拟串口 + NVMe Admin 取证固件",
            "u-boot-acm-admin",
            "关闭 FUSB302 防止电脑 C 口断电；修复 part_efi.c 自动回退盘尾备份 GPT；\n扩展 nvme smart / check / format / wrtest 完成 0E 取证与底层安全擦除。",
            "#F0FDF4",
            "#16A34A",
        ),
        (
            "阶段 ③  内存 U-Boot #2：只读 + 坏块补零 UMS 虚拟硬盘盒",
            "u-boot-ums-ro",
            "将整块 1TB NVMe 映射为 USB 大容量存储：拦截全部写请求（100% 保护现场），\n遇到 0x2281 坏扇区秒填 0x00 返回，彻底消除宿主机操作系统读盘 I/O 死锁。",
            "#FFFBEB",
            "#D97706",
        ),
        (
            "阶段 ④  U-Boot #3/#4：64KB 高速刷机 + 板载 SPI 防掉电固件",
            "rockusb-fast / spi-c2c",
            "将 EP_BUFFER_SIZE 扩至 64KB，免 sudo 刷机提速至 29.6 MiB/s；同时升级板载\n16MB SPI NOR，内置 1.5s 非阻塞 ACM 救援窗口与电脑 C 口永久不断电支持。",
            "#FAF5FF",
            "#9333EA",
        ),
        (
            "阶段 ⑤  Linux 6.18 LTS：主线 Panthor GPU + 单线直连 + 智能风扇",
            "CDC-ACM + NCM + smart-fan",
            "修补 DTB 启用复合 Gadget：插线即出串口 + usb0 零网关 DHCP (10.55.0.2)；\n搭配 SoC + NVMe (+6°C) 双温域无级平滑 PWM 风扇与 Mali-G610 主线加速。",
            "#ECFEFF",
            "#0891B2",
        ),
    ]

    sy = 240
    badge_font = mono(15, bold=True)
    for idx, (stitle, sbadge, sdesc, sbg, saccent) in enumerate(stages):
        sbox = (824, sy, 1928, sy + 158)
        d.rounded_rectangle(sbox, radius=14, fill=sbg, outline=saccent, width=2)
        d.text((846, sy + 16), stitle, font=cjk_bold(20), fill="#0F172A")
        bw = d.textbbox((0, 0), sbadge, font=badge_font)[2] + 24
        draw_badge(d, (1908 - bw, sy + 14), sbadge, badge_font, bg=saccent, pad_x=12, pad_y=5, radius=8)
        d.multiline_text((846, sy + 60), sdesc, font=cjk(17), fill="#334155", spacing=9)

        # Horizontal arrows connecting Host <-> Spine <-> ROCK 5B
        mid_y = sy + 79
        draw_arrow_h(d, 444, 500, mid_y, color=saccent, width=4, bidirectional=True)
        draw_arrow_h(d, 760, 820, mid_y, color=saccent, width=4, bidirectional=True)
        sy += 174

    out = OUT_DIR / "01_c2c_lifeline_arch.png"
    img.save(out, "PNG")
    return out


# ==============================================================================
# Diagram 2: 1TB NVMe SSD Pre-Format vs Post-Format 478-Cell Matrix & Forensics
# ==============================================================================
def gen_02_ssd_0e_matrix() -> Path:
    W, H = 2040, 1260
    img = Image.new("RGB", (W, H), "#F8FAFC")
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, 116), fill="#0F172A")
    d.text((48, 22), "1TB NVMe SSD (IG5220 + 4×128L TLC) 全盘 478 格表面扫描矩阵与 0E 硬件取证", font=cjk_bold(33), fill="#F8FAFC")
    d.text(
        (48, 70),
        "每格 = 2.0 GiB (32×15 矩阵, 共 478 格 = 953.87 GiB) · 对比 Format NVM (SES=1) 前后响应表现与 4 通道条带化坏块机理",
        font=cjk(20),
        fill="#94A3B8",
    )

    # Exact 478-cell status before format from real scan
    # 0=Normal Used (357), 1=Normal Free/BackupGPT (108), 2=Minor (6), 3=Warn (4), 4=Severe Bad (3)
    pre_cells = [0] * 478
    # Free unallocated region: row 11 col 15 (idx 367) .. 477, except backup metadata/GPT active cells 462,463,464
    for idx in range(367, 478):
        pre_cells[idx] = 1
    for idx in (462, 463, 464):
        pre_cells[idx] = 0
    # Severe bad (3 cells: 0, 1, 2 -> 0.0~4.5 GiB)
    for idx in (0, 1, 2):
        pre_cells[idx] = 4
    # Warn orange (4 cells: FlexBG 47->48, 75->76, 80->81, 103->104)
    for idx in (48, 76, 81, 104):
        pre_cells[idx] = 3
    # Minor yellow (6 cells: FlexBG 13->14, 55->56, 67->68, 181->182, 314->315, 332->333)
    for idx in (14, 56, 68, 182, 315, 333):
        pre_cells[idx] = 2

    palette = {
        0: ("#22C55E", "#15803D"),  # Normal used green
        1: ("#38BDF8", "#0284C7"),  # Normal free / tail GPT blue
        2: ("#FACC15", "#CA8A04"),  # Minor bad yellow
        3: ("#FB923C", "#C2410C"),  # Moderate bad orange
        4: ("#EF4444", "#991B1B"),  # Severe bad red
    }

    def render_matrix(
        panel_x: int,
        panel_y: int,
        title: str,
        subtitle: str,
        cells: list[int],
        badge_text: str,
        badge_bg: str,
        post_mode: bool = False,
    ) -> None:
        pw, ph = 948, 630
        draw_card(d, (panel_x, panel_y, panel_x + pw, panel_y + ph), fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
        d.text((panel_x + 26, panel_y + 20), title, font=cjk_bold(24), fill="#0F172A")
        draw_badge(d, (panel_x + pw - 235, panel_y + 18), badge_text, cjk_bold(17), bg=badge_bg, pad_x=14, pad_y=6)
        d.text((panel_x + 26, panel_y + 56), subtitle, font=cjk(17), fill="#475569")

        gx0 = panel_x + 116
        gy0 = panel_y + 106
        cell_s = 22
        gap = 3

        # Column headers
        for c in range(0, 32, 4):
            cx = gx0 + c * (cell_s + gap)
            d.text((cx, gy0 - 22), f"+{c*2}G", font=mono(13), fill="#64748B")

        for r in range(15):
            ry = gy0 + r * (cell_s + gap)
            start_gib = 0.0 if r == 0 else (r * 64.0 - 1.5)
            d.text((panel_x + 22, ry + 3), f"{start_gib:5.1f}G", font=mono(13), fill="#475569")
            for c in range(32):
                idx = r * 32 + c
                if idx >= 478:
                    continue
                cx = gx0 + c * (cell_s + gap)
                st = cells[idx]
                fill_c, border_c = palette[st]
                d.rounded_rectangle((cx, ry, cx + cell_s, ry + cell_s), radius=4, fill=fill_c, outline=border_c, width=1)
                if st == 4:
                    d.text((cx + 5, ry + 2), "X", font=mono(14, bold=True), fill="#FFFFFF")
                elif st == 3:
                    d.text((cx + 6, ry + 2), "!", font=mono(14, bold=True), fill="#FFFFFF")

        # Callout annotations below grid
        ay = gy0 + 15 * (cell_s + gap) + 18
        if not post_mode:
            d.rounded_rectangle((panel_x + 24, ay, panel_x + pw - 24, panel_y + ph - 20), radius=12, fill="#FEF2F2", outline="#FCA5A5", width=2)
            d.text((panel_x + 40, ay + 12), "盘头重灾区 (0.0~4.5 GiB)：LBA 0 主 GPT + /boot + rootfs 前 32 个块组报 0x2281", font=cjk_bold(17), fill="#991B1B")
            d.text(
                (panel_x + 40, ay + 42),
                "全盘 465/478 格 (97.28%) 完好 (含盘尾备份 GPT)；13 格检出不可恢复介质错误 (3 重度 / 4 中度 / 6 轻微)",
                font=cjk(16),
                fill="#7F1D1D",
            )
            d.text(
                (panel_x + 40, ay + 70),
                "异常特征：坏区在 231~304 us 内瞬时返回 0x2281 -> 无缓主控 FTL L2P 映射表元数据页亦发生 0E 掉表",
                font=cjk(16),
                fill="#991B1B",
            )
        else:
            d.rounded_rectangle((panel_x + 24, ay, panel_x + pw - 24, panel_y + ph - 20), radius=12, fill="#F0FDF4", outline="#86EFAC", width=2)
            d.text((panel_x + 40, ay + 12), "全盘 478/478 格 100% 绿盘 (< 1 ms) + 38×512KiB (19MiB) 不可压缩随机写读 0 报错", font=cjk_bold(17), fill="#166534")
            d.text(
                (panel_x + 40, ay + 42),
                "为什么坏块“凭空消失”且 Available Spare 仍为 100%？因为漏电 TLC 块通过了 Block Erase 电压擦除并退回空闲池！",
                font=cjk(16),
                fill="#14532D",
            )
            d.text(
                (panel_x + 40, ay + 70),
                "结论：属于“假性痊愈”（氧化层电荷保持力已衰退，静置后会复发），清空隐私后凭保留的 0E=1 记录直接走质保换新！",
                font=cjk_bold(16),
                fill="#B45309",
            )

    render_matrix(
        44,
        146,
        "格式化前 (Pre-Format 真实盘面)",
        "融合 LBA 0/盘尾 GPT、7627 个 ext4 块组与全盘网格延迟扫描",
        pre_cells,
        "检出 13 格 0x2281",
        "#DC2626",
        post_mode=False,
    )
    render_matrix(
        1048,
        146,
        "Format NVM (SES=1) 安全擦除后",
        "耗时 2,097 ms 重建 FTL L2P 映射表 + 突破 SRAM 物理 NAND 写读校验",
        [0] * 478,
        "478/478 全部 <1ms",
        "#16A34A",
        post_mode=True,
    )

    # Legend bar between top matrices and bottom forensics
    leg_y = 794
    d.rounded_rectangle((44, leg_y, 1996, leg_y + 52), radius=12, fill="#FFFFFF", outline="#CBD5E1", width=2)
    legend_items = [
        ("#22C55E", "正常已用/响应 <1ms"),
        ("#38BDF8", "正常未分配/盘尾备份 GPT 完好"),
        ("#FACC15", "轻微零星坏块 (>95% 完好)"),
        ("#FB923C", "局部中度坏块 (2~4 个块组受损)"),
        ("#EF4444", "严重坏块重灾区 (盘头主 GPT + /boot + FlexBG 0/1)"),
    ]
    lx = 70
    for col, label in legend_items:
        d.rounded_rectangle((lx, leg_y + 14, lx + 24, leg_y + 38), radius=4, fill=col)
        d.text((lx + 34, leg_y + 15), label, font=cjk(17), fill="#1E293B")
        lx += 378 if "严重" not in label else 440

    # Bottom Left: 4-Channel Superblock Interleaving Proof
    bl_box = (44, 866, 1084, 1224)
    draw_card(d, bl_box, fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
    d.text((70, 886), "硬件拓扑反推：为什么能断定 4 颗闪存颗粒全部存在漏电坏块？", font=cjk_bold(22), fill="#0F172A")
    d.text((70, 920), "主控 IG5220 (4 通道无缓) × 4 颗 256GiB 128L TLC = 按 16~32KiB 页轮流交错条带化 (RAID-0 Interleaving)", font=cjk(16), fill="#475569")

    # Case A: Single die bad hypothesis
    d.rounded_rectangle((70, 958, 1058, 1068), radius=12, fill="#F8FAFC", outline="#94A3B8", width=1)
    d.text((88, 970), "假设 A：若仅单颗颗粒物理损坏（其余 3 颗完好） -> 顺序读取必呈“每 64KiB 坏 16KiB、好 48KiB”的梳状断续分布：", font=cjk_bold(16), fill="#334155")
    sx = 88
    for i in range(16):
        is_bad = (i % 4 == 1)
        c_fill = "#EF4444" if is_bad else "#22C55E"
        lbl = f"P{i%4}"
        d.rounded_rectangle((sx + i * 58, 1006, sx + i * 58 + 50, 1050), radius=6, fill=c_fill)
        d.text((sx + i * 58 + 13, 1018), lbl, font=mono(15, bold=True), fill="#FFFFFF")

    # Case B: Actual measured 100% dead superblocks
    d.rounded_rectangle((70, 1084, 1058, 1204), radius=12, fill="#FEF2F2", outline="#F87171", width=2)
    d.text((88, 1096), "实测 B：检出连续 4.05 MiB / 20.21 MiB / 27.51 MiB (7,042 个连续 4KB 块) 100% 全灭（均为 4MiB 整数倍）：", font=cjk_bold(16), fill="#991B1B")
    for i in range(16):
        d.rounded_rectangle((sx + i * 58, 1132, sx + i * 58 + 50, 1174), radius=6, fill="#DC2626")
        d.text((sx + i * 58 + 13, 1143), f"P{i%4}", font=mono(15, bold=True), fill="#FFFFFF")
    d.text((88, 1179), "=> 横跨 Ch0~Ch3 全部 4 颗颗粒组成的 FTL Superblock 整体电荷保持退化，突破 LDPC 软解码极限！", font=cjk_bold(15), fill="#7F1D1D")

    # Bottom Right: SMART & OP Pool Forensics Table
    br_box = (1112, 866, 1996, 1224)
    draw_card(d, br_box, fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
    d.text((1138, 886), "NVMe SMART 售后取证与 OP 备用池拆解", font=cjk_bold(22), fill="#0F172A")
    draw_badge(d, (1710, 884), "SN: NVME************", mono(15, bold=True), bg="#334155", pad_x=12, pad_y=6)

    rows = [
        ("主控 / 固件版本", "InnoGrit IG5220 (DRAM-less)", "FW: 1.W.8.R (NVMe 1.4)", "#0F172A"),
        ("NAND 原始容量 / OP", "4 × 256 GiB = 1024.00 GiB", "预留 70.13 GiB (~20GiB 坏块池)", "#0369A1"),
        ("累计写入 / 已用寿命", "16.44 TBW (通电 1,704h)", "Percentage Used = 2% (极新)", "#15803D"),
        ("Available Spare", "格式化前 100% -> 后 100%", "擦除未失败，未扣减硬坏块配额", "#B45309"),
        ("0E 媒体完整性错误", "格式化前 1 -> 擦除后仍为 1", "永久保留！无争议质保换新铁证", "#DC2626"),
        ("Error Log (0x01)", "548 条 Status = 0x2281", "擦除后永久留存，隐私扇区全 0xFF", "#DC2626"),
    ]
    ry = 936
    for k, v1, v2, vc in rows:
        d.line((1138, ry - 4, 1970, ry - 4), fill="#E2E8F0", width=1)
        d.text((1138, ry + 4), k, font=cjk_bold(16), fill="#334155")
        d.text((1358, ry + 4), v1, font=cjk_bold(15), fill="#0F172A")
        d.text((1660, ry + 4), v2, font=cjk_bold(15), fill=vc)
        ry += 46

    out = OUT_DIR / "02_ssd_0e_matrix_compare.png"
    img.save(out, "PNG")
    return out


# ==============================================================================
# Diagram 3: ext4 Orphan Directory Tree Reconstruction Flow
# ==============================================================================
def gen_03_ext4_orphan_rescue() -> Path:
    W, H = 2000, 1080
    img = Image.new("RGB", (W, H), "#F8FAFC")
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, 114), fill="#0F172A")
    d.text((48, 22), "无硬盘盒绝境救数据：当 LBA 0、/boot 与根目录 / (Inode 2) 同时落入 0E 坏块", font=cjk_bold(33), fill="#F8FAFC")
    d.text(
        (48, 68),
        "改造开发板为硬件只读补零“硬盘盒” + 回退盘尾备份 GPT + GDT 避障扫描 + 借子目录 .. 父指针反向缝合整棵目录树",
        font=cjk(20),
        fill="#94A3B8",
    )

    # Top Section: Physical Disk Layout Bar
    top_box = (44, 144, 1956, 420)
    draw_card(d, top_box, fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
    d.text((74, 166), "1. 故障盘物理扇区损毁分布（为什么常规 mount / fsck / UMS 全部当场死锁？）", font=cjk_bold(23), fill="#0F172A")

    segments = [
        (74, 310, "LBA 0..33\n主 MBR / GPT", "0x2281 全毁\n分区表无法识别", "#FEE2E2", "#DC2626"),
        (318, 566, "Part 1: /boot\n(512 MiB)", "大面积 0E 坏块\n升级内核崩溃诱因", "#FEE2E2", "#DC2626"),
        (574, 790, "ext4 SB + GDT\n超级块与块组表", "奇迹幸存！\n掌握 7627 组坐标", "#DCFCE7", "#16A34A"),
        (798, 1126, "FlexBG 0..1 Inode 表\n(0.5 ~ 4.5 GiB)", "连续 24MiB+27MiB 阵亡\n/ (ino=2) 与 /home 蒸发", "#FEE2E2", "#DC2626"),
        (1134, 1690, "后方数据与活跃块组\n(4.5 ~ 953.8 GiB)", "754 / 784 活跃块组完好 (96.2%)\n数万核心文件与子目录静待救援", "#DCFCE7", "#16A34A"),
        (1698, 1926, "盘尾最后 33 扇区\nBackup GPT", "100% 完好！\n救命分区坐标备份", "#DBEAFE", "#2563EB"),
    ]
    for x0, x1, head, body, bg, col in segments:
        d.rounded_rectangle((x0, 214, x1, 352), radius=12, fill=bg, outline=col, width=2)
        d.multiline_text((x0 + 14, 226), head, font=cjk_bold(17), fill="#0F172A", spacing=4)
        d.multiline_text((x0 + 14, 286), body, font=cjk(15), fill=col, spacing=4)

    # Curved/stepped fallback line from LBA 0 -> Backup GPT
    d.line((192, 356, 192, 392, 1812, 392, 1812, 356), fill="#2563EB", width=3)
    draw_arrow_v(d, 1812, 392, 356, color="#2563EB", width=3)
    draw_badge(
        d,
        (650, 374),
        "U-Boot 补丁 ①：is_gpt_valid() 读 LBA 0 失败时不再直接放弃，自动跳转盘尾 Backup GPT 挂载分区",
        cjk_bold(15),
        bg="#1D4ED8",
        pad_x=14,
        pad_y=5,
    )

    # Bottom 4-Stage Pipeline Cards
    cards = [
        (
            "步骤 ① 硬件只读 + 坏块秒补零",
            "定制 u-boot-ums-ro 固件",
            [
                "• 拦截 UMS 写回调直接返回 0，杜绝",
                "  macOS/Linux 自动挂载污染现场",
                "• 遇 NVMe 0x2281 坏块不报错断连，",
                "  自动降级逐扇区抢救并将坏扇区",
                "  填 0x00 秒回，彻底消灭 I/O 死锁",
                "• 修复 num_sectors×512 32 位溢出",
            ],
            "#EFF6FF",
            "#2563EB",
        ),
        (
            "步骤 ② GDT 粗粒度避障秒扫",
            "scan_surviving_ext4.py",
            [
                "• 直接解析幸存的主 Superblock 与",
                "  7,627 项 64-bit 块组描述符 (GDT)",
                "• 跳过 UNINIT 空闲块组，仅探测",
                "  784 个有数据的活跃块组",
                "• 遇坏块组毫秒级跳过，几分钟内",
                "  锁定 754 个存活块组 Inode 表",
            ],
            "#F0FDF4",
            "#16A34A",
        ),
        (
            "步骤 ③ 借 .. 父指针反向拼树",
            "Bottom-Up 孤儿目录树缝合",
            [
                "• 根目录 / (ino=2) 已毁，正向遍历",
                "  路径彻底断绝",
                "• 逆向思维：每个存活子目录首块",
                "  都存有 '..' -> parent_ino 指针！",
                "• 自底向上拼接出 101,852 个目录",
                "  节点，自动挂载至 lost+found_<ino>",
            ],
            "#FFFBEB",
            "#D97706",
        ),
        (
            "步骤 ④ 128KB->4KB 退避提取",
            "rescue_extract.py (类 ddrescue)",
            [
                "• 解析 Inode 内嵌信息与多级深层",
                "  Extent 树 (eh_depth >= 1)",
                "• 健康连续块以 128 KiB 满速流式",
                "  读取（吃满 USB 2.0 带宽）",
                "• 撞上局部坏段立即退避为 4 KiB",
                "  逐块抠取，坏块填零并记入清单",
            ],
            "#FAF5FF",
            "#9333EA",
        ),
    ]

    cx = 44
    cw = 448
    gap = 28
    for idx, (ctitle, csub, bullets, cbg, ccol) in enumerate(cards):
        cbox = (cx, 458, cx + cw, 826)
        draw_card(d, cbox, fill="#FFFFFF", outline=ccol, width=2, radius=18)
        d.rounded_rectangle((cx + 2, 460, cx + cw - 2, 536), radius=16, fill=cbg)
        d.text((cx + 22, 472), ctitle, font=cjk_bold(21), fill="#0F172A")
        d.text((cx + 22, 504), csub, font=cjk_bold(16), fill=ccol)
        by = 556
        for line in bullets:
            d.text((cx + 22, by), line, font=cjk(17), fill="#334155")
            by += 40
        if idx < 3:
            draw_arrow_h(d, cx + cw + 4, cx + cw + gap - 4, 642, color=ccol, width=4)
        cx += cw + gap

    # Bottom visual mini-diagram of `..` reverse tree stitching
    tree_box = (44, 858, 1956, 1044)
    draw_card(d, tree_box, fill="#0F172A", outline="#38BDF8", width=2, radius=18)
    d.text((74, 878), "反向拼树核心示意：即便顶层 / (ino=2) 与 /home/<user> 的 Inode 已落入 0E 坏块彻底消失：", font=cjk_bold(20), fill="#F8FAFC")

    nodes = [
        (74, 926, 414, 1018, "顶层 / (ino=2) & /home/<user>\n[Inode 表物理损毁 0x2281]", "#7F1D1D", "#F87171"),
        (494, 926, 874, 1018, "孤儿锚点 lost+found_<parent_ino>\n[由子目录 '..' 指针自动聚类归拢]", "#78350F", "#FBBF24"),
        (954, 926, 1404, 1018, "workspace/ (ino=524xxx, 存活!)\n目录项含 '..' -> parent_ino & 子项名", "#064E3B", "#34D399"),
        (1484, 926, 1924, 1018, "docs/ & scripts/ & *.db (存活!)\n完整文件名 + 权限 + 时间戳 + Extent", "#0C4A6E", "#38BDF8"),
    ]
    for x0, y0, x1, y1, txt, nbg, ncol in nodes:
        d.rounded_rectangle((x0, y0, x1, y1), radius=12, fill=nbg, outline=ncol, width=2)
        d.multiline_text((x0 + 18, y0 + 18), txt, font=cjk(17), fill="#F8FAFC", spacing=8)

    # Reverse arrows showing `..` parent pointers going right-to-left!
    draw_arrow_h(d, 1480, 1408, 972, color="#38BDF8", width=4)
    d.text((1418, 940), "'..'", font=mono(16, bold=True), fill="#38BDF8")
    draw_arrow_h(d, 950, 878, 972, color="#34D399", width=4)
    d.text((888, 940), "'..'", font=mono(16, bold=True), fill="#34D399")
    d.line((490, 972, 418, 972), fill="#F87171", width=3)
    d.text((436, 940), "断链兜底", font=cjk_bold(14), fill="#FCA5A5")

    out = OUT_DIR / "03_ext4_orphan_rescue.png"
    img.save(out, "PNG")
    return out


# ==============================================================================
# Diagram 4: C2C Power Pitfalls (FUSB302 + 5V UVLO) & Zero-Gateway Networking
# ==============================================================================
def gen_04_c2c_power_and_net() -> Path:
    W, H = 2000, 1140
    img = Image.new("RGB", (W, H), "#F8FAFC")
    d = ImageDraw.Draw(img)

    d.rectangle((0, 0, W, 114), fill="#0F172A")
    d.text((48, 22), "单根 C2C 线玩转无网线 ROCK 5B：两大掉电深坑破解与零网关跨平台直连网络", font=cjk_bold(33), fill="#F8FAFC")
    d.text(
        (48, 68),
        "根治 FUSB302 PD 硬重置断电与 5V 启动瞬态欠压 (UVLO) · 免驱复合 CDC-ACM + CDC-NCM · 插上任意 Mac / Win11 秒连 SSH",
        font=cjk(20),
        fill="#94A3B8",
    )

    # Left Column: Two Power Pitfalls & Hardware Register Diagnosis
    left_box = (44, 146, 982, 1098)
    draw_card(d, left_box, fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
    draw_badge(d, (72, 170), "左篇：单根 C2C 5V 供电的两大猝死深坑", cjk_bold(20), bg="#DC2626")

    # Pitfall 1
    p1 = (72, 232, 954, 608)
    d.rounded_rectangle(p1, radius=16, fill="#FEF2F2", outline="#F87171", width=2)
    d.text((96, 250), "深坑 ①：原厂 SPI U-Boot 触发电脑 C 口瞬间断电 (VBUS -> 0V)", font=cjk_bold(21), fill="#991B1B")
    d.multiline_text(
        (96, 290),
        "• 现象：不按 Maskrom 正常冷启动时，蓝绿灯闪一下立刻彻底熄灭。\n"
        "• 根因：主线/原厂 U-Boot 开启了 CONFIG_USB_TCPM + FUSB302 驱动；\n"
        "  启动时向宿主机发送 USB-PD HARD_RESET，电脑按 PD 规范切断 VBUS 5V 供电！",
        font=cjk(17),
        fill="#7F1D1D",
        spacing=8,
    )
    d.rounded_rectangle((96, 404, 930, 586), radius=12, fill="#FFFFFF", outline="#16A34A", width=2)
    d.text((116, 418), "根治方案：刷入定制板载 SPI 固件 (u-boot-spi-c2c.bin)", font=cjk_bold(19), fill="#15803D")
    d.multiline_text(
        (116, 454),
        "1. 彻底关闭 FUSB302/TCPM 握手，维持电脑 Type-C 稳定 5V 默认供电；\n"
        "2. 修复另一隐患：主线 f_acm.c 串口启动会死等宿主机打开终端 (DTR=1)，\n"
        "   若插 60W 充电器盲启会永久卡死在 U-Boot！我们将握手改为 1.5s 非阻塞\n"
        "   超时 —— 插电脑可进 U-Boot 救援，插充电器 1.5s 后自动引导进 Linux！",
        font=cjk(16),
        fill="#1E293B",
        spacing=7,
    )

    # Pitfall 2
    p2 = (72, 634, 954, 1070)
    d.rounded_rectangle(p2, radius=16, fill="#FFFBEB", outline="#F59E0B", width=2)
    d.text((96, 652), "深坑 ②：Linux 内核初始化期高频暗绿灯闪烁 (5V UVLO 欠压塌陷)", font=cjk_bold(21), fill="#92400E")
    d.multiline_text(
        (96, 692),
        "• 现象：U-Boot 正常移交内核几秒后掉线重连，板载绿灯微弱高频闪烁。\n"
        "• 寄存器铁证：进 U-Boot 读取复位状态寄存器 md.l 0xfd7c00d0 1 (CRU_GLB_RST_ST)\n"
        "  返回 0x00000000 —— 零看门狗/零软件热复位位，100% 锁定纯硬件供电欠压跌落！\n"
        "• 根因：8 核满频 + PCIe Gen3 x4 NVMe + PWM 风扇满转涌流叠加突破 C 口 5V 极限。",
        font=cjk(17),
        fill="#78350F",
        spacing=7,
    )
    d.rounded_rectangle((96, 842, 930, 1048), radius=12, fill="#FFFFFF", outline="#0284C7", width=2)
    d.text((116, 856), "根治方案：启动削峰软限流 + rock5b-power 一键双模式切换", font=cjk_bold(19), fill="#0369A1")
    d.multiline_text(
        (116, 892),
        "• 内核参数削峰：maxcpus=4 + powersave 调速器 + NVMe APST 省电 + PCIe ASPM；\n"
        "• 风扇防涌流：smart-fan 守护进程采用 22%->34%->46% 四阶软启动消除电流尖峰；\n"
        "• 弹性满血：接电脑 C 口稳跑 4 核无头服务；换接 60W PD 电源后执行\n"
        "  sudo rock5b-power full 即可在线热唤醒 cpu4~cpu7 跑满 8 核 2.40GHz！",
        font=cjk(16),
        fill="#1E293B",
        spacing=7,
    )

    # Right Column: Driverless Composite USB Gadget + Zero-Gateway DHCP
    right_box = (1018, 146, 1956, 1098)
    draw_card(d, right_box, fill="#FFFFFF", outline="#CBD5E1", width=2, radius=18)
    draw_badge(d, (1046, 170), "右篇：免网线、免驱动、不抢 Wi-Fi 的单线网络架构", cjk_bold(20), bg="#0891B2")

    # Architecture boxes inside Right Column
    host_net = (1048, 236, 1926, 444)
    d.rounded_rectangle(host_net, radius=16, fill="#F8FAFC", outline="#64748B", width=2)
    d.text((1072, 254), "宿主机 (macOS / Windows 11 / Linux) —— 原生内置驱动，零软件安装", font=cjk_bold(20), fill="#0F172A")

    d.rounded_rectangle((1072, 298, 1474, 422), radius=12, fill="#EFF6FF", outline="#3B82F6", width=2)
    d.text((1092, 312), "USB 虚拟串口 (CDC-ACM)", font=cjk_bold(18), fill="#1D4ED8")
    d.multiline_text(
        (1092, 344),
        "• Mac: /dev/cu.usbmodemROCK5B_*\n• Win11: 设备管理器 COMx 端口\n• 随时 screen / putty 底层急救登录",
        font=cjk(15),
        fill="#1E293B",
        spacing=5,
    )

    d.rounded_rectangle((1500, 298, 1902, 422), radius=12, fill="#ECFEFF", outline="#06B6D4", width=2)
    d.text((1520, 312), "USB 虚拟高速网卡 (CDC-NCM)", font=cjk_bold(18), fill="#0E7490")
    d.multiline_text(
        (1520, 344),
        "• 自动获配 IP: 10.55.0.10/24\n• 无默认网关 -> 绝不抢宿主 Wi-Fi 外网！\n• 插线 2 秒直连: ssh root@10.55.0.2",
        font=cjk(15),
        fill="#1E293B",
        spacing=5,
    )

    # Bidirectional USB cable connector in middle
    draw_arrow_v(d, 1210, 520, 448, color="#3B82F6", width=4)
    draw_arrow_v(d, 1210, 448, 520, color="#3B82F6", width=4)
    draw_arrow_v(d, 1775, 520, 448, color="#06B6D4", width=4)
    draw_arrow_v(d, 1775, 448, 520, color="#06B6D4", width=4)
    draw_badge(
        d,
        (1265, 466),
        "单根 C2C 线复合传输 (USB 2.0 High-Speed 480Mbps)",
        cjk_bold(16),
        bg="#0F172A",
        pad_x=16,
        pad_y=7,
    )

    # ROCK 5B Linux 6.18 USB Gadget stack
    rk_net = (1048, 524, 1926, 868)
    d.rounded_rectangle(rk_net, radius=16, fill="#F0FDFA", outline="#0D9488", width=2)
    d.text((1072, 542), "ROCK 5B (Armbian Ubuntu 26.04 · Mainline Linux 6.18.65 LTS)", font=cjk_bold(20), fill="#0F172A")

    d.rounded_rectangle((1072, 582, 1902, 678), radius=12, fill="#FFFFFF", outline="#0D9488", width=2)
    d.text((1092, 594), "1. 设备树修补 (patch_dtb_c2c.py -> rk3588-rock-5b.dtb)", font=cjk_bold(17), fill="#0F766E")
    d.multiline_text(
        (1092, 624),
        "将 usb@fc000000 (DWC3 OTG) 设为 dr_mode = \"peripheral\" + maximum-speed = \"high-speed\"，\n"
        "无需依赖板上 TCPM 协商即可在任何电脑 C 口上稳定枚举复合设备。",
        font=cjk(15),
        fill="#334155",
        spacing=5,
    )

    d.rounded_rectangle((1072, 692, 1474, 848), radius=12, fill="#FFFFFF", outline="#3B82F6", width=2)
    d.text((1092, 706), "2. ConfigFS 复合设备 + Getty", font=cjk_bold(17), fill="#1D4ED8")
    d.multiline_text(
        (1092, 740),
        "• functions/acm.usb0\n  -> serial-getty@ttyGS0.service\n• 网络配错时仍可串口直登救场",
        font=cjk(15),
        fill="#334155",
        spacing=7,
    )

    d.rounded_rectangle((1500, 692, 1902, 848), radius=12, fill="#FFFFFF", outline="#0891B2", width=2)
    d.text((1520, 706), "3. 零网关 DHCP (usb0-dhcpd.py)", font=cjk_bold(17), fill="#0E7490")
    d.multiline_text(
        (1520, 740),
        "• functions/ncm.usb0 (10.55.0.2/24)\n• 仅下发子网掩码，刻意不下发\n  Option 3 (网关) 与 Option 6 (DNS)！",
        font=cjk(15),
        fill="#334155",
        spacing=7,
    )

    # Bottom tip box: Why CDC-NCM + No Option 3 is magic
    tip_box = (1048, 888, 1926, 1074)
    d.rounded_rectangle(tip_box, radius=16, fill="#0F172A", outline="#38BDF8", width=2)
    d.text((1074, 906), "为什么放弃传统 RNDIS / 静态 IP，选择 CDC-NCM + 零网关 DHCP？", font=cjk_bold(19), fill="#38BDF8")
    d.multiline_text(
        (1074, 942),
        "• 跨平台真免驱：macOS 原生不支持 RNDIS，而 CDC-NCM 在 macOS、Win11、Linux 内核中均原生内置驱动；\n"
        "• 告别手动配 IP：换到任何新电脑插上一根 C2C 线，2 秒自动获配 10.55.0.10，直接 ssh root@10.55.0.2 (0.84ms)；\n"
        "• 外网不断流：不推送默认网关，宿主机仅 10.55.0.0/24 走 C2C，正常上网继续走 Wi-Fi（也可一键开 NAT 共享上网）。",
        font=cjk(15),
        fill="#E2E8F0",
        spacing=8,
    )

    out = OUT_DIR / "04_c2c_power_and_network.png"
    img.save(out, "PNG")
    return out


# ==============================================================================
# Diagram 5: Smart Dual-Domain Smoothstep PWM Fan Curve & Transient Response
# ==============================================================================
def gen_05_smart_fan_curve() -> Path:
    cjk_prop = font_manager.FontProperties(fname=CJK_PATH)
    cjk_title_prop = font_manager.FontProperties(fname=CJK_PATH, size=18, weight="bold")
    cjk_sub_prop = font_manager.FontProperties(fname=CJK_PATH, size=13)
    cjk_lbl_prop = font_manager.FontProperties(fname=CJK_PATH, size=12)
    cjk_leg_prop = font_manager.FontProperties(fname=CJK_PATH, size=11)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(19.2, 9.6), dpi=110)
    fig.patch.set_facecolor("#F8FAFC")

    fig.suptitle(
        "smart-fan 双温域融合无级智能风扇：Hermite 平滑曲线 + dT/dt 升温预判 + 5V 防涌流软启动",
        fontproperties=font_manager.FontProperties(fname=CJK_PATH, size=21, weight="bold"),
        color="#0F172A",
        y=0.972,
    )
    fig.text(
        0.5,
        0.912,
        "对比传统 40~180s 慢轮询阶梯脚本：同时兼顾 RK3588 SoC 与背面无缓 NVMe 固态温度 (T_eff = max(T_SoC, T_NVMe + 6°C))",
        ha="center",
        fontproperties=font_manager.FontProperties(fname=CJK_PATH, size=13),
        color="#475569",
    )

    # ---------------- Panel 1: Static Duty Curve ----------------
    temps = np.linspace(30, 82, 500)

    # Old staircase curve (typical user script: <55 -> 0%, 55-64 -> 45%, 64-72 -> 75%, >=72 -> 100%)
    old_duty = np.piecewise(
        temps,
        [temps < 55, (temps >= 55) & (temps < 64), (temps >= 64) & (temps < 72), temps >= 72],
        [0.0, 45.0, 75.0, 100.0],
    )

    # Smart-fan Hermite smoothstep curve (temp_off=43, temp_start=46, min_duty=22%, temp_full=74, max_duty=100%)
    def hermite_curve(t_arr: np.ndarray, t_start: float = 46.0, t_full: float = 74.0, d_min: float = 22.0, d_max: float = 100.0) -> np.ndarray:
        out = np.zeros_like(t_arr)
        for i, t in enumerate(t_arr):
            if t < t_start:
                out[i] = 0.0
            elif t >= t_full:
                out[i] = d_max
            else:
                x = (t - t_start) / (t_full - t_start)
                s = x * x * (3.0 - 2.0 * x)
                out[i] = d_min + s * (d_max - d_min)
        return out

    smart_up = hermite_curve(temps, t_start=46.0)
    # Hysteresis keep-spinning tail down to 43°C
    smart_down = np.where((temps >= 43.0) & (temps < 46.0), 22.0, smart_up)

    ax1.set_facecolor("#FFFFFF")
    ax1.plot(temps, old_duty, linestyle="--", linewidth=2.4, color="#94A3B8", label="旧版阶梯脚本 (40~180s 轮询 / 仅看 CPU / 忽停忽满转)")
    ax1.plot(temps, smart_down, linestyle=":", linewidth=2.2, color="#38BDF8", label="smart-fan 降温迟滞保持线 (46°C -> 43°C 死区防频繁启停)")
    ax1.plot(temps, smart_up, linewidth=3.5, color="#0284C7", label="smart-fan Hermite 无级平滑曲线 (3x^2 - 2x^3, 1Hz 采样)")
    ax1.fill_between(temps, 0, smart_up, color="#BAE6FD", alpha=0.28)

    # Highlight actual measured operating point on ROCK 5B (NVMe 51°C -> T_eff 57°C -> ~51.5% duty)
    t_op = 57.0
    d_op = float(hermite_curve(np.array([t_op]))[0])
    ax1.scatter([t_op], [d_op], s=110, color="#DC2626", zorder=6)
    ax1.annotate(
        f"实测无头稳态工作点\nSoC 47°C / NVMe 51°C (+6°C 补偿)\n=> T_eff = 57°C, PWM = {d_op:.1f}%",
        xy=(t_op, d_op),
        xytext=(59.5, 34),
        arrowprops=dict(arrowstyle="->", color="#DC2626", lw=1.8),
        fontproperties=cjk_leg_prop,
        color="#991B1B",
        bbox=dict(boxstyle="round,pad=0.5", fc="#FEF2F2", ec="#F87171", lw=1.4),
    )

    ax1.axvspan(43, 46, color="#FEF3C7", alpha=0.55)
    ax1.text(43.2, 86, "3°C 启停\n迟滞死区", fontproperties=cjk_leg_prop, color="#92400E")

    ax1.set_title("① 静态调速曲线：双温域融合 + Hermite 无级变速", fontproperties=cjk_title_prop, pad=14, color="#0F172A")
    ax1.set_xlabel("融合有效温度 T_eff = max(T_SoC, T_NVMe + 6°C)  [°C]", fontproperties=cjk_sub_prop, color="#1E293B")
    ax1.set_ylabel("PWM 风扇占空比  [%]", fontproperties=cjk_sub_prop, color="#1E293B")
    ax1.set_xlim(32, 80)
    ax1.set_ylim(-4, 108)
    ax1.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")
    ax1.legend(loc="upper left", prop=cjk_leg_prop, frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1")

    # ---------------- Panel 2: Dynamic Soft-Start + dT/dt Pre-Boost ----------------
    t_sec = np.arange(0, 46, 1.0)
    # Simulated scenario:
    # t=0..3: idle cool 42°C (fan 0%)
    # t=4..12: NVMe + CPU burst workload rises rapidly from 44°C -> 64°C (+2.5°C/s)
    # t=13..30: stabilizes around 58°C as fan cools it down
    # t=31..45: load ends, cools smoothly to 52°C
    temp_trace = np.interp(
        t_sec,
        [0, 3, 5, 11, 18, 30, 45],
        [41.5, 42.5, 48.0, 64.0, 59.0, 56.0, 51.0],
    )

    # Simulate smart-fan daemon logic (4-step soft-start + dT/dt derivative boost + slew limiter)
    pwm_smart = np.zeros_like(t_sec)
    pwm_base_only = hermite_curve(temp_trace)
    soft_queue: list[float] = []
    cur_d = 0.0
    spinning = False

    for i in range(len(t_sec)):
        te = temp_trace[i]
        rate = (temp_trace[i] - temp_trace[max(0, i - 3)]) / 3.0 if i >= 1 else 0.0
        pre_boost = min(18.0, max(0.0, (rate - 0.5) * 8.0)) if rate > 0.5 else 0.0

        if not spinning and te >= 46.0:
            spinning = True
            target_now = min(100.0, float(pwm_base_only[i]) + pre_boost)
            # 4-step anti-inrush soft-start ramp
            soft_queue = [22.0, 34.0, 46.0, max(46.0, target_now)]

        if spinning:
            if soft_queue:
                cur_d = soft_queue.pop(0)
            else:
                tgt = min(100.0, float(pwm_base_only[i]) + pre_boost)
                delta = tgt - cur_d
                if delta > 8.0:
                    cur_d += 8.0
                elif delta < -4.0:
                    cur_d -= 4.0
                else:
                    cur_d = tgt
        pwm_smart[i] = cur_d

    ax2.set_facecolor("#FFFFFF")
    ax2_temp = ax2.twinx()

    p1_line = ax2.step(t_sec, pwm_smart, where="post", linewidth=3.2, color="#16A34A", label="smart-fan 实际输出 PWM (含 4 阶软启动 + dT/dt 预判)")
    p2_line = ax2.plot(t_sec, pwm_base_only, linestyle="--", linewidth=2.0, color="#94A3B8", label="无软启动/无导数预判的纯静态目标值")
    p3_line = ax2_temp.plot(t_sec, temp_trace, linewidth=2.6, color="#EA580C", alpha=0.88, label="有效温度 T_eff (°C, 右轴)")

    # Annotate 4-step soft-start
    ax2.axvspan(4, 8, color="#DCFCE7", alpha=0.6)
    ax2.annotate(
        "4 阶防涌流软启动\n(22% -> 34% -> 46% -> 目标)\n消除电机启动瞬间电流尖峰\n防止 5V C2C 口触发欠压重启",
        xy=(5.5, 34),
        xytext=(0.8, 76),
        arrowprops=dict(arrowstyle="->", color="#15803D", lw=1.8),
        fontproperties=cjk_leg_prop,
        color="#14532D",
        bbox=dict(boxstyle="round,pad=0.5", fc="#F0FDF4", ec="#86EFAC", lw=1.4),
    )

    # Annotate dT/dt pre-boost
    ax2.annotate(
        "dT/dt 升温导数前馈预判\n检测到陡升 (+2.5°C/s) 提前拉高风量\n压制散热器热惯性超调",
        xy=(10.0, pwm_smart[10]),
        xytext=(17.5, 86),
        arrowprops=dict(arrowstyle="->", color="#0369A1", lw=1.8),
        fontproperties=cjk_leg_prop,
        color="#0C4A6E",
        bbox=dict(boxstyle="round,pad=0.5", fc="#EFF6FF", ec="#93C5FD", lw=1.4),
    )

    ax2.set_title("② 动态瞬态响应：5V 防涌流软启动 & 陡升前馈加速", fontproperties=cjk_title_prop, pad=14, color="#0F172A")
    ax2.set_xlabel("时间  [秒]", fontproperties=cjk_sub_prop, color="#1E293B")
    ax2.set_ylabel("PWM 风扇占空比  [%]", fontproperties=cjk_sub_prop, color="#16A34A")
    ax2_temp.set_ylabel("有效温度 T_eff  [°C]", fontproperties=cjk_sub_prop, color="#EA580C")

    ax2.set_xlim(0, 45)
    ax2.set_ylim(-4, 108)
    ax2_temp.set_ylim(38, 76)
    ax2.grid(True, linestyle="--", alpha=0.35, color="#CBD5E1")

    lines = p1_line + p2_line + p3_line
    labels = [l.get_label() for l in lines]
    ax2.legend(lines, labels, loc="lower right", prop=cjk_leg_prop, frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1")

    plt.tight_layout(rect=[0.02, 0.02, 0.98, 0.88])
    out = OUT_DIR / "05_smart_fan_curve.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    return out


def main() -> None:
    paths = [
        gen_01_lifeline_arch(),
        gen_02_ssd_0e_matrix(),
        gen_03_ext4_orphan_rescue(),
        gen_04_c2c_power_and_net(),
        gen_05_smart_fan_curve(),
    ]
    for p in paths:
        print(f"[OK] Generated {p} ({p.stat().st_size / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
