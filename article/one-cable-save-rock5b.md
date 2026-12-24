# 前言

前阵子一直在 Radxa ROCK 5B（RK3588）上折腾内核编译和 Android GPU 虚拟化驱动，结果某次升级完内核重启之后，板子直接躺平了。

接上电，板载指示灯就只剩**蓝灯 + 绿灯常亮**，彻底失联。

更绝望的是盘点了一下手头的东西：

- **没有** USB 转 TTL 串口模块（看不到启动报错）；
- **没有** TF 卡，也**没有**板载 eMMC 模块；
- **没有** M.2 NVMe 硬盘盒（没法把 SSD 拆下来插电脑救数据）；
- **没有**外接显示器、**没有**网线，甚至连平时用的 60W PD 充电头都没在手边。

桌面上唯独只有一台笔记本电脑，外加**一根平时充电传数据用的普通 C2C（USB-C to USB-C）线**。

本以为这局只能老老实实下单等快递买硬盘盒和串口线了，没想到顺着这一根 C2C 线一路往下挖，居然牵出了一连串**环环相扣**的底层大戏：从 **Type-C PD 握手自杀式断电**、**国产无缓 SSD `0E` 掉表与 4 颗粒条带化坏块取证**、**根目录 `/` Inode 阵亡后的孤儿目录树反向拼图**，一直折腾到 **30 MiB/s 免 `sudo` 直刷 Linux 6.18 主线系统**、**一根 C2C 线免驱跨平台零网关直连 SSH**，最后还顺手写了一套**兼顾固态散热与 5V 防涌流的双温域无级智能风扇**。

![单根 C2C 线全链路架构总览](images/01_c2c_lifeline_arch.png)

整套过程中用到的 U-Boot 补丁、**开箱即用的 4 套预编译 `.bin` 固件**、免 `sudo` 高速刷机工具、C2C 免网线直连套件和智能风扇代码，我都已经打包整理到了开源仓库里，遇到类似情况或者想用一根线优雅把玩 ROCK 5B 的朋友可以直接自取：

- GitHub 仓库：**[SeeFlowerX/one-cable-rock5b](https://github.com/SeeFlowerX/one-cable-rock5b)**

下面按破案的时间线，把这一路踩过的坑和解法完整复盘一遍。

---

# 第一关：没有串口线，怎么“看见”板子死在哪了？

板子无法开机，第一步肯定是要看串口日志，确认到底是内核挂了、引导挂了，还是硬盘炸了。

没有物理 UART 串口模块怎么办？好在 RK3588 的 Type-C 口原生连接在芯片内置的 DWC3 OTG 控制器上，只要按住板子侧面的 **`MASKROM` 按键**再插上 C2C 数据线连电脑，等待两秒松手，蓝灯就会熄灭、只留绿灯常亮。

这时候在电脑上看 USB 设备，就能看到熟悉的瑞芯微 BootROM 救援设备 `0x2207:0x350b`。

---

## 纯内存注入 U-Boot 与第一个下马威：FUSB302 自杀式断电

既然盘里还有大量没备份的重要工程代码和文档，在搞清楚状况之前，**绝对不能往盘上写哪怕一个字节**。

最稳妥的思路是：**自己编译一个开启了 `USB CDC ACM`（USB 虚拟串口）的主线 U-Boot，通过 `rkusbboot` 直接推入板载 LPDDR5 内存里运行**。这样既不用碰 SSD 和板载 SPI，又能把同一根 C2C 线直接变成串口控制台！

说干就干，基于主线 U-Boot 打开 `CONFIG_USB_GADGET` 和 `CONFIG_USB_FUNCTION_ACM`，编译出 `idbloader`（471）和 `u-boot.itb`（472）推入内存：

```bash
./rkusbboot u-boot-acm-471.bin u-boot-acm-472.bin
```

当然接着就迎来了第一个大坑：**固件刚推完，板子上的绿灯“啪”地一下全灭了，电脑上的 USB 设备也瞬间蒸发，连 Maskrom 都没了！**

一开始还以为是电脑 C 口供电功率不够，去翻了主线 U-Boot 的 `rock5b-rk3588_defconfig` 才恍然大悟：

关键位置：**`CONFIG_USB_TCPM` + `CONFIG_TCPM_FUSB302`**。

ROCK 5B 的 Type-C 口上挂了一颗 `FUSB302` PD 协议芯片。主线 U-Boot 启动初始化这颗芯片时，会主动在 CC 线上向对端发送 **`USB-PD HARD_RESET`** 硬重置指令。

如果你接的是独立 PD 充电器，重置完重新握手升压到 12V/20V 没毛病；但现在对端是一台**笔记本电脑的 Type-C 口**！电脑严格遵守 USB-PD 规范，收到 `HARD_RESET` 的一瞬间直接切断 `VBUS` 降至 `0V`——板子相当于当场拔了自己的电源线。

解法非常干脆：在救援固件配置里彻底关掉 `CONFIG_USB_TCPM` 和 `CONFIG_TCPM_FUSB302`，让电脑老老实实维持默认的 `5V` 持续供电。

重新推入内存后，绿灯稳稳亮住，电脑上立刻弹出了虚拟串口设备 `/dev/cu.usbmodem*`！

> **小姿势**：主线 U-Boot 的 `f_acm.c` 虚拟串口有一个握手细节——宿主机串口工具打开端口时**必须显式置位 `DTR = True`（Data Terminal Ready）**，U-Boot 才会认为终端已就绪并吐出 `=>` 提示符。仓库里的 `tools/uboot_console.py` 已经自动处理好了这个握手。

---

# 第二关：主分区表、`/boot` 与根目录 `/` 集体阵亡，无硬盘盒怎么救数据？

拿到了 U-Boot 命令行，赶紧敲几行命令看看背面那块 M.2 NVMe SSD 的情况：

```text
=> pci enum
=> nvme scan
=> nvme info
Device 0: Vendor: 0x1dbe Rev: 1.W.8.R Prod: NVME************
            Type: Hard Disk
            Capacity: 953869.7 MB = 931.5 GB (2000409264 x 512)
```

盘还在！这是一块**某国产高性价比品牌的 1TB NVMe 固态硬盘**，主控是英韧科技 `InnoGrit IG5220`（PCI ID `0x1dbe:0x5220`），固件版本 `1.W.8.R`。

但下一秒敲下 `part list nvme 0`，心直接凉了半截：

```text
=> part list nvme 0
## Unknown partition table type 0
=> nvme read 0x10000000 0 1
nvme_blk_rw: read error lba=0 count=1 status=0x2281
```

关键位置：**`status = 0x2281`**！

拆解一下这个 NVMe 完成队列状态码：`DNR=1`（Do Not Retry，重试也没用）、`SCT=0x2`（Media and Data Integrity Errors）、`SC=0x81`（**Unrecovered Read Error，不可恢复读取错误**）。

简单来说，这就是固态硬盘玩家最怕见到的 **`0E` 介质坏块爆发**。而且非常致命的是，坏块偏偏砸中了 **`LBA 0`（主 MBR 与主 GPT 分区表）** 以及紧随其后的整个 **`/boot` 分区**！

这也完美解释了为什么“升级内核后突然开不了机”——并不是内核配置写错了，而是 `apt` 往 `/boot` 生成新 `initrd` 时恰好踩爆了盘头潜伏已久的坏块区，重启时连分区表都读不出来了。

---

## 连修 U-Boot 三个 Bug：把 ROCK 5B 改造成“硬件只读 + 坏块容错硬盘盒”

没有外置 M.2 硬盘盒，怎么在电脑上跑复杂的 `ddrescue` 或文件系统抢救脚本？

U-Boot 其实自带一个神器命令叫 **`ums`（USB Mass Storage）**——它可以通过同一根 C2C 线，把板子上的 NVMe 固态直接模拟成一个 USB 移动硬盘挂载到电脑上！

然而直接在原版 U-Boot 里敲 `ums 0 nvme 0`，当场连撞**三个致命 Bug**，一个都绕不过去：

1. **Bug 1：`LBA 0` 坏了就直接放弃，拒绝回退盘尾备份 GPT**
   GPT 规范明明在盘尾最后 33 个扇区存了一模一样的 Backup GPT，但主线 U-Boot `disk/part_efi.c` 的 `is_gpt_valid()` 一旦读 `LBA 0`（Protective MBR）返回 I/O 错误，直接 `return 0` 退出，压根不去尝试盘尾备份表！
2. **Bug 2：宿主机一读到 `0x2281` 坏块就死锁断连 + 误写风险**
   就算挂上了盘，macOS / Linux 内核一插上就会狂读 `LBA 0` 和分区头；原版 UMS 把底层读错误原样抛给 USB 总线，宿主机就会陷入“重试 -> 超时 -> USB 总线复位 -> 掉盘重连”的无限死循环。更危险的是，万一宿主机自动挂载触发日志回放写入，还会二次破坏现场。
3. **Bug 3：1TB 容量触发 32 位整数乘法溢出**
   `cmd/usb_mass_storage.c` 里有一处 `num_sectors * sector_size` 没强转 64 位，在 `2,000,409,264` 扇区的 1TB 盘上直接 32 位溢出截断。

既然源码在手，我们直接打补丁定制了一个专门救数据用的内存固件 **`u-boot-ums-ro`**：

- 修改 `part_efi.c`：主 GPT 读失败时自动跳转 `dev_desc->lba - 1` 读取盘尾 **Backup GPT**（一读果然 100% 完好，精准找回 `rootfs` 起始扇区 `LBA 1081344`！）；
- 修改 `usb_mass_storage.c`：**写回调直接 `return 0` 丢弃**（实现物理级只读写保护）；**读回调遇到批量读报错时自动降级为逐扇区抢救，确认报 `0x2281` 的坏扇区直接填 `0x00` 秒回**，绝不卡死 USB 总线；
- 修复 `(uint64_t)` 64 位容量计算。

推入 `u-boot-ums-ro` 后，电脑上瞬间稳稳识别出了一块 `1.0 TB` 的只读块设备 `/dev/rdiskX`，读到坏块再也不会掉线卡死了！

---

## 绝境逢生：当根目录 `/` (`Inode 2`) 都蒸发了，如何反向拼出整棵目录树？

本以为挂上只读块设备之后，用现成的 `ext4` 工具就能直接拷文件了，结果现实又给了重重一击。

![无硬盘盒 ext4 孤儿目录树反向重建流程](images/03_ext4_orphan_rescue.png)

用脚本探了一下 `rootfs`（起始于 `LBA 1081344`）的头部结构，情况喜忧参半：

- **好消息**：分区开头的 `ext4` 主 **Superblock** 和 **GDT（7,627 个块组描述符表）** 奇迹般地避开了坏块，100% 完好！后方 `784` 个存有数据的活跃块组里，有 **`754` 个（`96.17%`）** 完全健康！
- **坏消息**：盘头 `0.5 ~ 4.5 GiB`（`FlexBG 0` 和 `FlexBG 1`）的 Inode 表遭遇了连续二十多 MB 的毁灭性坏块——**根目录 `/`（`Inode 2`）以及 `/home/<user>` 顶层用户目录的 Inode 恰好全在这个区间里，直接人间蒸发了！**

要知道，所有常规的文件系统挂载、`debugfs` 甚至 `e2fsck`，都是从 `Inode 2`（`/`）出发自顶向下遍历目录树的。现在树根和主干全没了，正向遍历的路彻底断绝；而如果用 `PhotoRec` 那种按文件头特征暴力恢复的工具，救出来的全是 `f1234567.txt` 这种丢光了文件名和目录层级的碎片，几万个源码和配置文件根本没法用。

怎么破局？静下心来想一下 `ext4` 目录项的底层结构，其实藏着一条绝妙的逃生通道：

**正向从父找子的路断了，但每一个存活的子目录数据块里，前两条目录项永远是 `.`（自己）和 `..`（父目录的 Inode 编号）！**

于是我们用纯 Python 写了一套两阶段抢救流水线（见仓库 `tools/ext4_rescue/`）：

1. **第一阶段：GDT 粗粒度避障扫描（`scan_surviving_ext4.py`）**
   直接读取幸存的 GDT，跳过 `INODE_UNINIT` 的空白块组；扫描每个活跃块组的 Inode 表时，一旦撞上 `0E` 坏块段立刻按粗粒度跳过，短短几分钟就把全盘 **`754` 个存活块组**里的有效 Inode 全部索引到了本地内存。
2. **第二阶段：顺着 `..` 父指针自底向上缝合孤儿目录树 + 自适应退避提取（`rescue_extract.py`）**
   解析所有存活目录块：不仅拿到了它下面所有子文件的**真实文件名**，还通过读取它的 `..` 条目拿到了 `parent_ino`！
   哪怕顶层 `/home/<user>` 的 Inode 已经灰飞烟灭，它下面的各个项目子目录全都有 `..` 指向同一个 `parent_ino`——脚本自动在内存中自底向上拼接出 **`101,852` 个目录节点**，并把断在坏块处的顶层孤儿子树整齐归拢到 `/lost+found_<parent_ino>/` 下面，**子目录内部的所有层级、文件名、权限、软链接和修改时间分毫不差**！

提取文件数据时，脚本参考了 `ddrescue` 的退避思想：健康的连续 Extent 按 **`128 KiB`** 大块跑满 USB 2.0 带宽；一旦某块触发补零或校验异常，立刻降级到 **`4 KiB`** 逐块抠取。最终把盘上所有核心项目文档、脚本、环境配置与历史记录悉数抢救落盘！

---

# 第三关：深扒这块 SSD 的 `0E` 现场——几颗颗粒坏了？格式化为什么会“假性痊愈”？

重要数据全部安全落袋之后，手痒的探索欲就上来了：

- 不撕贴纸不拆盘，能不能从纯软件层面推断出这块 1TB SSD 上**到底有几颗闪存颗粒？是不是每颗颗粒都有坏块？**
- 它的 OP 预留备用空间到底有多少？
- **如果给它做一次彻底的 `nvme format` 底层安全擦除，坏块会被屏蔽修复吗？还能不能继续凑合用？**

U-Boot 默认的 `nvme` 命令非常简陋，连 SMART 健康度都看不了。于是我给 U-Boot 写了第二个大补丁（`02-nvme-admin-smart-format-surface-scan.patch`），直接加上了 4 条底层管理指令：

- `nvme smart`：读取 Admin `Log Page 0x02`（SMART 健康日志）与 `Log Page 0x01`（64 条详细错误环状日志）；
- `nvme check [count]`：全盘均匀采样 N 个区间绘制响应延迟与 `0x2281` 坏块矩阵；
- `nvme format [ses]`：下发 Admin Opcode `0x80`（`SES=1` 用户数据安全擦除）；
- `nvme wrtest`：跨全盘 38 个无重叠热点写入 `19 MiB` LBA 加盐不可压缩伪随机数据（突破无缓主控片上 SRAM 缓存，强制打入物理 NAND），刷盘后清缓存逐字节回读比对。

跑完格式化前后的全套扫描，画出来的 **478 格（每格 `2.0 GiB`，对应 `953.87 GiB` 全盘）HD Tune / DiskGenius 风格盘面矩阵**非常震撼：

![1TB NVMe SSD 格式化前后 478 格表面扫描矩阵与 0E 硬件取证](images/02_ssd_0e_matrix_compare.png)

---

## 硬件侦探时间：三个反直觉的底层真相

### 1. 为什么不拆盘就能断定 4 颗物理颗粒全都出现了漏电坏块？

通过 PCIe 寄存器和固件号可以确认，这款早期批次采用的是 **英韧 `IG5220`（原生 4 通道 DRAM-less 无缓主控） + 单面 4 颗 256GiB 第三方自封长江存储 128 层 TLC 颗粒**。

4 通道主控写连续数据时，是以闪存页/平面（`16 KiB ~ 32 KiB`）为粒度，像 RAID-0 一样**轮流横跨 4 颗颗粒做条带化交错（Interleaving）**的——每写 `64 KiB ~ 128 KiB` 就刚好把 4 颗颗粒轮完一圈。

我们可以做一个简单的反证：

- **假设只有其中 1 颗物理颗粒暴雷、其余 3 颗完好**：那么在顺序读取几 MB 的连续 LBA 时，必然观测到 **“每 64 KiB 固定坏 16 KiB、好 48 KiB（周期性坏 25% / 好 75%）”** 的梳状断续坏块；
- **实际测量结果**：在 `FlexBG 0/1` 等区域，我们测出了**连续 `4.05 MiB`、`20.21 MiB` 乃至 `27.51 MiB`（连续 `7,042` 个 4KB 块）存活率为 `0 / 7,042` 的 100% 全灭区**，且长度全都是 `4 MiB` 的整数倍！

长达 `4 MiB ~ 28 MiB` 的连续全灭段，恰好对应横跨 `Ch0 ~ Ch3` 全部 4 颗颗粒组成的 **FTL 超级块（Superblock）**。同时我们还抓到一个细节：除首个坏扇区耗时 `6.8 ms` 外，后续坏区居然在 **`231 ~ 304 us`（仅 0.23 毫秒，远短于 TLC 多阶偏置电压重读耗时）** 内就瞬时返回了 `0x2281`——说明不仅是同批次 4 颗自封颗粒出现了共性电荷漏失，无缓主控 `IG5220` (`1.W.8.R`) 的 **FTL L2P 映射表元数据页本身也发生了 `0E` 掉表**！

---

### 2. 明明爆了 548 条 `0x2281` 错误，为什么 `Available Spare` 还是 `100%`，格式化后甚至瞬间“全盘变绿”？

先算一下这块盘的隐藏空间（OP，Over-Provisioning）：

- 4 颗 `256 GiB` 颗粒的 NAND 原始物理容量是 **`1,024.00 GiB`**；
- 开放给用户的可见容量是 `2,000,409,264` 扇区 = **`953.87 GiB`**（即十进制标称 `1,000.20 GB`）；
- 中间差出来的 **`70.13 GiB`（约 `6.85%`）** 就是隐藏区。扣除出厂先天坏块冗余、主控固件区、FTL 映射表与 Superblock XOR 校验开销后，真正留给主控动态替换后天坏块的备用池大约在 **`16 ~ 24 GiB`** 左右。

最神奇的一幕发生在执行 `nvme format 1`（`SES=1 User Data Erase`）之后：

仅仅耗时 **`2,097 ms`**，整盘扇区全部变成干净的 `0xFF`。紧接着重跑全盘扫描和 `19 MiB` 不可压缩随机实写校验——**刚才报错的所有红格、橙格、黄格“凭空消失”，`478 / 478` 格 100% `< 1 ms` 秒过，`38 / 38` 物理闪存读写比对 `0` 错误，而且 SMART 里的 `Available Spare` 居然还是 `100%`！**

难道格式化真的能把坏盘“修好”？**千万别信，这是最典型的 TLC 电荷漏失“假性痊愈”陷阱！**

原因其实很透彻：主控只有遇到 **`Program Fail`（编程写失败）** 或 **`Erase Fail`（块擦除失败）** 的物理击穿硬坏块时，才会把它永久拉黑进增长坏块表（Grown Bad Block Table）并扣减 `Available Spare` 备用池。

而 `0E` 颗粒的核心毛病是**氧化层绝缘退化导致静态电荷保持力下降（漏电）**。执行 `nvme format` 时，主控对全盘块施加高电压做 `Block Erase` 擦除，漏电块是可以顺利通过擦除电压校验的！主控一看“擦干净了”，直接把它当成好块放回了空闲池（所以备用空间一分没扣，维持 `100%`），刚写进去的新测试数据又优先落在抗干扰极强的 **pSLC 缓存模式**上，测起来自然一片翠绿。

但只要继续拿它当主力盘，一旦数据从 pSLC 折叠回高密度的 TLC 态，断电静置几个星期或者夏天温度一高，电荷飘出阈值窗口，**`0E` 就会再次大面积爆发**。

---

### 3. 保修换新的完美姿势：隐私彻底清零，铁证永久保留

这里额外提一下 `Format NVM (SES=1)` 最妙的一点：

- **个人隐私 100% 安全**：全盘物理擦除加映射重置后，任意扇区回读全是 `0xFF`，再也不用担心盘里的 SSH 密钥或私人代码泄露；
- **售后换新铁证纹丝不动**：`Format NVM` **不会清零 SMART 健康日志**！擦除后再跑 `nvme smart`，可以看到 `Percentage Used = 2%`（累计写入仅 `16.44 TBW`，极新），而最核心的 **`Media and Data Integrity Errors (0E) = 1`** 以及 Error Log 里的 **`548` 条 `Status=0x2281` 记录**完完整整地保留在主控里，属于售后上机即认的无争议保内换新故障。

当然，在把这块盘寄去售后换新之前，正好拿这块已经清空的盘把新系统选型、单线无头网络和智能风扇彻底调通，等新盘回来一行命令就能 3 分钟无损平移！

---

# 第四关：2026 年的 RK3588 系统选型 & 免 `sudo` `30 MiB/s` 高速直刷

以前玩 RK3588 的朋友基本都刷过 `Joshua-Riek/ubuntu-rockchip`，不过这个仓库在 **2026 年 4 月已经正式归档停更**了。站在现在的节点重新选系统，主要取决于你想跑哪条 Android / GPU 加速路线：

| 路线对比 | 6.1 Vendor 内核路线 | **Mainline 6.18 LTS 主线路线（本次选择）** |
| :--- | :--- | :--- |
| **代表镜像** | Armbian `vendor 6.1.x` | **Armbian `26.11` Ubuntu `26.04` (`current 6.18.65`)** |
| **Mali-G610 GPU 驱动** | 闭源 `libmali` / Bifrost `panfrost` | **内核原生 `Panthor 1.5` + Mesa 26 `PanVK` (Vulkan 1.4 认证 + `Kraid` 编译器)** |
| **Android 容器/虚拟化** | 适合 **Redroid**（依赖内核 `binder` + `MPP` 编解码） | 适合 **Cuttlefish / QEMU (`virtio-gpu Venus` / `Gfxstream`) / Waydroid** |

因为我平时不接显示器，主要折腾 QEMU / Cuttlefish 虚拟化下的主线开源 Vulkan (`Venus` / `Gfxstream`) 加速，**Armbian `26.11` Ubuntu `26.04` + `Linux 6.18 LTS`** 毫无疑问是眼下最香的组合。

> **踩坑小插曲**：挑镜像链接的时候顺手用 `curl -sI` 看了一眼文件大小，结果发现上游 CI 构建出来的 Ubuntu `26.04 minimal` 镜像 `Content-Length` 居然只有 **`820 KB`**（明显的构建残包）！反倒是 `kde-plasma` 桌面版镜像大小正常（`1.6 GB`）。
>
> 灵机一动：直接下桌面版镜像，刷进去之后把 systemd 默认 `default.target` 软链接切到 **`multi-user.target`（无头命令行模式）**——开机不启动 X11/Wayland 桌面，内存占用跟 Minimal 一样干净，却白嫖了镜像里预装配齐的全套 Mesa 26、`PanVK` Vulkan 驱动和 DRM 工具库，简直一举两得！

---

## 突破 4KB 瓶颈：把 `rockusb` 提速到 `29.6 MiB/s` 免 `sudo` 流式直刷

还是那根 C2C 线，没有硬盘盒怎么把解压后 `6.75 GiB` 的系统镜像刷进 NVMe？

这次轮到第三套内存固件 **`u-boot-rockusb-fast`** 登场了。主线 U-Boot 自带的 `rockusb` 刷机协议默认在 `f_rockusb.h` 里把 `EP_BUFFER_SIZE` 写死成了可怜的 `4096`（4KB），每传 4KB 就要走一轮 USB 请求回调，刷几个 GB 慢得让人怀疑人生。

我们只改了两行宏，把 `EP_BUFFER_SIZE` 扩大 16 倍到 **`65536`（64KB）**，再配合用 `libusb-1.0` 写的百行纯用户态刷机工具 `tools/rkflash`（在 macOS / Linux 下直接访问 Rockusb Vendor 接口，**全程不需要敲 `sudo`**！），直接一条管道边解压边刷入，刷完自动回读校验 5 处关键扇区（主 GPT、Loader、Superblock、中段数据、盘尾备份 GPT）：

```bash
xz -dc Armbian_26.11.3_Rock-5b_resolute_current_6.18.65_kde-plasma_desktop.img.xz \
  | ./tools/rkflash/rkflash flash 7079985152
```

实测输出：

```text
[rkflash] Connected to 0x2207:0x350b (if=0, ep_out=0x01, ep_in=0x81)
[rkflash] Streaming 6752.0 MiB (13828096 sectors) to LBA 0..13828095...
  [100.0%] 6752.0 / 6752.0 MiB | 29.61 MiB/s | ETA    0s
[rkflash] Write finished in 228.0s! Verifying 5 critical checkpoints from NVMe...
  [VERIFY OK] Primary GPT (LBA 0..63)
  [VERIFY OK] IDB Loader (LBA 64..127)
  [VERIFY OK] rootfs Superblock (LBA 32768..32831)
  [VERIFY OK] Mid-image 1GiB (LBA 2097152..2097215)
  [VERIFY OK] Backup GPT (End - 64)
FLASH_AND_VERIFY_SUCCESS (7079985152 bytes)
```

单根 USB 2.0 High-Speed 线稳稳跑到 **`29.61 MiB/s`**，不到 4 分钟就完成了 `6.75 GiB` 写入与逐字节校验！

> **又一个顺手填掉的底层小坑**：后面用 `rkflash writefile` 传一个 `2,186,752` 字节的 SPI 固件到临时扇区时，在刷写前习惯性跑了一遍 `crc32` 校验，结果敏锐地抓到末尾不足 128KB 的最后一包（`89,600` 字节）校验和不一致！定位发现开启 `64KB` 大缓冲后，DWC3 乒乓双缓冲在单笔 CBW 跨 `64KB` 且尾部非整倍对齐时会漏刷尾包。我们在开源仓库的 `rkflash.c` 中已经加入了 **`128` 扇区（`64 KiB`）对齐填充与自动拆包**，彻底根除了这个边界隐患。**刷 SPI 前必验 `crc32` 的习惯救了大命！**

---

# 第五关：不插网线、不接电源头，如何一根 C2C 线通杀 Mac / Win11？

镜像刷进去了，但好戏才刚刚到高潮：**ROCK 5B 板载没有 Wi-Fi 模块，我手边又没有网线、没有显示器，怎么连上去用？如果换一台 Windows 11 电脑插上这根 C2C 线，能不能也免装驱动直接一行命令 SSH 进去？**

要实现这个“插线即工作站”的终极形态，必须连续跨过四道坎。

![单根 C2C 线两大供电深坑破解与零网关跨平台直连架构](images/04_c2c_power_and_network.png)

---

## 第一道坎：升级板载 16MB SPI U-Boot，兼顾“电脑 C 口不断电”与“充电器独立盲启”

前面我们推入内存运行的救援 U-Boot 关掉了 `FUSB302`，所以插在电脑 C 口上稳如老狗；但一旦拔线重插不按 Maskrom 键，板子就会从板载 16MB SPI NOR Flash（`mx25u12835f`）里启动原厂旧版 U-Boot——结果刚上电一秒，旧固件又发出了 `PD HARD_RESET`，电脑瞬间断电熄灯！

同时我们还发现，Armbian 新镜像默认针对 UEFI/GRUB 分区布局，如果走板载 SPI U-Boot 标准 `bootflow` 扫描 NVMe，还需要在 GPT 第一分区补上 `legacy_boot` 标志位（`attr_flags = 0x04`）并生成 `/boot/extlinux/extlinux.conf`。

于是我们专门构建了第四套固件 **`u-boot-spi-c2c.bin`** 刷入板载 SPI Flash，除了关闭 `FUSB302` 以外，还特意解决了一个极易被忽略的**盲启死锁隐患**：

主线 U-Boot 开启 `console=ttyACM0`（USB 虚拟串口）后，`drivers/usb/gadget/f_acm.c` 里的 `acm_stdio_start()` 默认是一个**死循环**：

```c
/* 原版逻辑：如果没人打开串口置位 DTR，就永远卡死在这里！ */
while (!acm->connected) {
    usb_gadget_handle_interrupts(0);
}
```

你想想看：如果不改这段代码就刷进板载 SPI，插电脑打开终端确实爽了；但哪天你把板子插在 **60W 独立充电器**上（没有电脑给你发 `DTR=1`），板子岂不是永远卡死在 U-Boot 里进不去 Linux？！

所以我们在 `01-rk3588-c2c-rescue-and-nonblocking-acm.patch` 里给它加上了一个 **`1,500 ms` 的非阻塞超时窗口**：

- **插在电脑上**：1.5 秒内脚本打开虚拟串口，无缝接管 U-Boot 控制台；
- **插在独立充电器上**：等待 1.5 秒无宿主机握手自动放行，丝滑引导进入 Linux 系统！

刷入 SPI Flash 并用 `sf read` + `cmp.b` 逐字节比对 `2,186,752 bytes were the same` 后，彻底告别了电脑 C 口断电问题。

---

## 第二道坎：寄存器级破案——为什么进内核几秒后会暗绿灯高频闪烁？

冷启动终于成功跑完板载 SPI U-Boot 并加载了 `Linux 6.18.65` 内核！结果高兴了没三秒，电脑上的 USB 设备突然掉线，板子上的绿灯变成了**非常暗淡的高频闪烁**，紧接着又从头重启。

是内核 Panic 触发了看门狗复位，还是电脑 C 口 `5V` 供电被拉垮了？

不用猜，直接进 U-Boot 读一下 RK3588 的 **全局复位状态寄存器 `CRU_GLB_RST_ST`（物理地址 `0xfd7c00d0`）**：

```text
=> md.l 0xfd7c00d0 1
fd7c00d0: 00000000
```

关键位置：**`0x00000000`**！

如果发生过看门狗超时（WDT）、过温保护（TSADC）或者内核崩溃触发的软件热复位（Soft Reset），这个寄存器里对应的标志位一定会置 `1`；唯有**电源电压跌破 PMIC 欠压锁定阈值（UVLO）引发的彻底掉电冷重启（POR）**，该寄存器才会被硬件清零为 `0x00000000`！

破案了：Linux 内核初始化的一瞬间，**4 颗 A76 大核 + 4 颗 A55 小核同时拉满高频 + PCIe Gen3 x4 NVMe 枚举上电 + 散热风扇瞬间满转涌流**，三股电流尖峰叠在一起，直接冲破了笔记本电脑 Type-C 口默认 `5V` 的供电上限。

找到根因之后，削峰方案立竿见影：

1. 在 `/boot/extlinux/extlinux.conf` 启动参数里加入软限流组合拳：
   `maxcpus=4 cpufreq.default_governor=powersave nvme_core.default_ps_max_latency_us=500 pcie_aspm.policy=powersupersave`
2. 给风扇守护进程加上**四阶防涌流软启动**（错开并削平电机起转瞬间电流）；
3. 编写了一键功耗切换工具 **`rock5b-power`**（已收入 `c2c-headless-kit`）：平时插电脑一根 C2C 线时以 4 核省电态稳稳运行；当换接 60W PD 电源头需要跑重编译或 GPU 负载时，一行 `sudo rock5b-power full` 就能在线热上线 `cpu4 ~ cpu7` 并切回 `schedutil`，瞬间释放 8 核 `2.40 GHz` 满血算力！

改完重启，板子一次点亮稳稳进系统，再也没有出现过一次暗绿灯闪烁。

---

## 第三道坎：免驱动复合 `CDC-ACM + CDC-NCM` 与“不抢 Wi-Fi”的零网关自动 DHCP

要让这一根 C2C 线在 **macOS、Windows 11、Linux** 上都能做到“插上去不用装任何驱动、不用配任何静态 IP，等 2 秒直接 `ssh root@10.55.0.2`”，有三个关键设计：

1. **修补 Linux 6.18 DTB 开启外设模式**
   主线 `rk3588-rock-5b.dtb` 默认依赖 Type-C 角色切换才激活 `usb@fc000000`；我们的 `patch_dtb_c2c.py` 会自动将其修补为 `dr_mode = "peripheral"` + `maximum-speed = "high-speed"`，插在任何电脑口上都能 100% 稳定枚举。
2. **抛弃 RNDIS，采用 `CDC-ACM + CDC-NCM` 复合 Gadget**
   很多老教程喜欢开 `RNDIS` 虚拟网卡，但 **macOS 原生根本没有 RNDIS 驱动**！而 **`CDC-NCM`** 是 USB-IF 标准高速以太网协议，在 **macOS、Windows 11、Linux 三大平台内核里全部原生免驱内置**。同时我们在同一个 USB ConfigFS 设备里并联挂上 `CDC-ACM` 虚拟串口（绑定 `serial-getty@ttyGS0`）——哪怕哪天你手滑把 `iptables` 或网卡配挂了，照样能从同一根线的虚拟串口直接登进去救场！
3. **点睛之笔：不发 `Option 3` 的零网关微秒级 DHCP（`usb0-dhcpd.py`）**
   如果板子不发 DHCP，每次换台新电脑插线都要去系统设置里手填静态 IP，太不优雅；但如果随便跑个标准 DHCP 服务下发了默认网关，你的电脑一插上板子就会以为“这根网线能上网”，导致**电脑原本连着的 Wi-Fi 瞬间断网**！
   为此我们写了一个零外部依赖的百行 `usb0-dhcpd.py` 监听在 `usb0`（固定 IP `10.55.0.2/24`）上，自动给宿主机分配 `10.55.0.10/24`，但**在 DHCP Offer / ACK 报文里刻意不携带 `Option 3 (Router)` 和 `Option 6 (DNS)`**！

实测效果极其丝滑——不管插在 Mac 还是换一台陌生的 Win11 电脑，插上一根 C2C 线等 2 秒钟：

- 电脑 Wi-Fi 正常刷网页看视频丝毫不受干扰；
- 终端里直接敲 `ping 10.55.0.2`，延迟 **`0.84 ms`**；
- 直接 `ssh root@10.55.0.2` 秒进系统，查看 `dmesg` 可以看到主线 **`panthor fb000000.gpu: [drm] Mali-G610 id 0xa867` (`Panthor 1.5.0`)** 已经完美就绪！

---

## 第四道坎：没有网线怎么让板子上外网装软件、挂 Tailscale？配合宿主机代理软件无痛破局

局域网 SSH 通了，但板子自己要跑 `apt install`、`git clone`、拉 Docker 镜像甚至挂上 **Tailscale** 异地组网时，外网从哪来？

传统做法是去开 macOS 的“互联网共享”或者 Windows 的“ICS 网络共享”，但实际用过都知道有多难受：不仅每次电脑重启经常失效、要在系统防火墙里改一堆参数，macOS 还会强制把网段改写成 `192.168.2.x`，而且板子访问 GitHub / Docker Hub 时还享受不到电脑上的分流加速。

其实有一个**零宿主机配置、零 `sudo`、跨 Mac / Win11 通用**的绝佳方案——**直接借道宿主机上现成的代理类软件（如 Clash / Mihomo / Surge / Sing-box / V2Ray）**！

只要在电脑的代理客户端里勾上 **“允许局域网连接（Allow LAN）”**（假设监听在常见的 `7890` 等端口，就会绑定到 `0.0.0.0:7890`），板子通过 C2C 虚拟网卡直接访问宿主机 `10.55.0.10:7890` 就能秒出外网！

为了做到**“插电脑 C2C 自动走代理，拔下来插路由器网线自动变回直连”**的彻底无感体验，我们在 `c2c-headless-kit` 里内置了一套动态探测脚本 `c2c-proxy-helper.sh`，顺手填平了三个极其隐蔽的实战深坑：

1. **深坑 A：板子没接纽扣电池（RTC），冷启动时间滞后导致 `apt` 证书全部报错！**
   ROCK 5B 默认没有接 RTC 电池，断电重插后系统时间会退回到镜像打包那天（比如滞后二十多天），而单靠 HTTP 代理没法跑基于 UDP 123 端口的传统 NTP 对时。这时候一跑 `apt update`，就会满屏爆出：
   `E: Release file for .../InRelease is not valid yet (invalid for another 27d ...)`
   **解法**：我们加了一个开机自启服务 `rock5b-c2c-timesync.service`，检测到 `10.55.0.10:<代理端口>` 在线时，直接通过代理发一笔轻量 `HTTP HEAD` 请求并提取响应头里的标准 **`Date:`** 字段，0.1 秒内就能把板子的 UTC 系统时钟精准对齐！
2. **深坑 B：让 `apt` 与终端命令在“有代理 / 无代理”之间自动无缝切换**
   如果把代理死写进配置里，哪天脱离电脑独立跑就断网了。我们利用了 APT 原生隐藏神器 **`Acquire::http/https::Proxy-Auto-Detect`**，每次执行 `apt` 时花几毫秒探测一次 `10.55.0.10` 的代理端口：在线就输出 `http://10.55.0.10:7890`，不在线就输出 `DIRECT` 直连；同时在 `/etc/profile.d/c2c-profile-proxy.sh` 中为交互式终端动态注入 `http_proxy / https_proxy / ALL_PROXY`，`curl`、`git`、`pip`、`uv` 开箱即飞。
3. **深坑 C：单根 C2C 线也能跑 `tailscaled`！绕开 `systemd` 环境变量加载顺序陷阱**
   Tailscale 的守护进程 `tailscaled` 原生支持读取 `HTTP_PROXY` / `HTTPS_PROXY` 穿透受限网络连接到控制面与 DERP 中继。但要注意一个经典的 `systemd` 陷阱：**`systemd` 会在执行 `ExecStartPre` 之前就提前解析 `EnvironmentFile`**！如果你在 `ExecStartPre` 里探测代理写环境文件，`tailscaled` 进程实际拿到的环境变量会是空的（日志里会狂报 `bootstrapDNS ... network is unreachable`）。
   **解法**：在 `/etc/systemd/system/tailscaled.service.d/c2c-proxy.conf` 中用轻量包装入口 `ExecStart=/usr/local/bin/c2c-proxy-helper.sh tailscaled-exec` 先完成宿主机代理端口探测并 `export HTTPS_PROXY=...`，最后直接 `exec /usr/sbin/tailscaled`——实测哪怕整块板子只有一根连在电脑上的 C2C 线，也能丝滑吐出登录链接并挂入 Tailscale 虚拟局域网！

---

# 第六关：告别“抽风式”散热——手搓双温域无级智能风扇 (`smart-fan`)

系统跑顺之后，最后一块心病就是散热风扇。

说实话，以前网上流传的那种简单风扇脚本用起来体验真不太好，主要有三个痛点：

1. **采样太慢 + 阶梯跳变吵人**：往往 `40 ~ 180 秒`才读一次温度，分几个死板的档位跳变，夜里安静的时候风扇“呼——停——呼——停”特别明显；
2. **完全无视板子背面的 NVMe 固态温度**：ROCK 5B 的 M.2 插槽在 PCB 背面，而像前面那块无缓 PCIe 4.0 SSD 待机读写时主控温度经常比 CPU 还高！如果 CPU 处于 `46°C` 空闲停转态，背面的固态闷在 `55°C+` 无风环境里，恰恰会大幅加速闪存颗粒的 `0E` 电荷漏失；
3. **满占空比硬起转冲击 5V 供电**：从静止 `0%` 直接拉高占空比时，风扇电机的瞬态启动涌流很容易给单根 C2C 供电添乱。

于是干脆重新设计了一套轻量级守护进程 **`smart-fan`**（纯 Python 标准库实现，零第三方依赖，配置见 `smart-fan/smart-fan.json`）：

![smart-fan 双温域融合无级智能风扇调速曲线与动态响应](images/05_smart_fan_curve.png)

核心做了四点升级：

1. **SoC + NVMe 双温域融合感知（1Hz 高频采样）**
   每秒读取 RK3588 全部 7 个 `thermal_zone` 的最高温 `T_SoC`，同时自动扫描 `hwmon` 读取 NVMe 固态温度 `T_NVMe` 并赋予 `+6°C` 权重补偿：

   ```text
   T_eff = max(T_SoC, T_NVMe + 6.0°C)
   ```

   比如在板子上实测无头待机时：CPU 只有 `47°C`，但背面 NVMe 有 `51°C`，融合后 `T_eff = 57°C`，风扇会自动维持在约 **`50%`** 的安静柔风持续带走固态热量！
2. **三次 Hermite Smoothstep（`3x² - 2x³`）无级变速 + `3°C` 启停迟滞死区**
   在起转温度（`46°C` -> `22%`）到满转温度（`74°C` -> `100%`）之间采用导数连续的 S 型平滑曲线过渡；降温时必须低于 `43°C` 才彻底停转，消灭临界点反复启停。
3. **`dT/dt` 升温导数前馈预判 + Slew-Rate 柔和变速限制**
   一旦检测到编译或推理负载引发温度陡升（升温斜率 `> 0.5°C/s`），不等绝对温度撞墙就提前叠加最高 `+18%` 的前馈风量压制热惯性；日常波动则限制每秒最大升速 `+8%/s`、降速 `-4%/s`，听感极其丝滑。
4. **4 阶防涌流软启动 + 异常退出 `70%` 安全兜底**
   每次从静止唤醒起转时，强制走 `22% -> 34% -> 46% -> 目标占空比` 四步软爬坡，完美保护电脑 C 口 `5V` 供电；万一服务被停止或异常退出，`SIGTERM/finally` 钩子会自动把硬件 PWM 锁在 `70%` 安全档，绝不留裸奔隐患。

装好之后随时敲一行 `smart-fan status` 就能直观看到双温域实时状态：

```text
Mode          : auto (spinning)
SoC Max Temp  : 47.2 °C
NVMe Temp     : 51.9 °C (+6.0°C offset -> 57.9 °C)
Effective Temp: 57.9 °C  (dT/dt = +0.00 °C/s)
PWM Fan Duty  : 53.6 %  (target 53.6 %, period 50000 ns)
```

---

# 小结与开源仓库食用指南

回头看整场抢救，最让人感叹的就是硬件底层每一环之间的严密咬合：

从一块 SSD 的 `0E` 漏电引起 `LBA 0` 损毁，到 U-Boot `FUSB302` 的一个 `HARD_RESET` 切断电脑供电；从利用子目录里的 `..` 指针逆向拼回断根的 `ext4` 文件树，到揭开 `nvme format` 之后 `478/478` 全绿盘假性痊愈的物理机理；再到读出 `0xfd7c00d0 == 0x0` 锁定 5V 欠压重启，最终只靠**一根普通的 C2C 数据线**把板子打造成了随插随连的主线 `Linux 6.18` 无头开发机。

如果你手头也有 ROCK 5B 或其他 RK3588 开发板，不管是遇到了系统崩溃急需无硬件救砖，还是想直接体验**单根 C2C 线免网线直连 + 双温域无级智能风扇**，文中涉及的所有代码、补丁、自动化构建脚本和预编译好的 `.bin` 固件都已经完整开源：

- **项目地址**：**[https://github.com/SeeFlowerX/one-cable-rock5b](https://github.com/SeeFlowerX/one-cable-rock5b)**

仓库开箱即用目录速览：

- `prebuilt/`：无需编译，直接可用 `rkusbboot` 推入内存或刷入 SPI 的 **4 套预编译 U-Boot 固件**（`acm-admin` 取证擦除版、`ums-ro` 只读救数据版、`rockusb-fast` 30MB/s 高速刷机版、`spi-c2c` 板载防掉电版）；
- `patches/` & `scripts/build_all_uboot.sh`：全部 U-Boot 源码补丁与支持 macOS Docker / Linux 的一键复现构建脚本；
- `tools/`：`uboot_console.py` 虚拟串口客户端、免 `sudo` 的 `rkflash` 高速流式刷机工具、`ext4_rescue` 孤儿目录树反向重建工具；
- `c2c-headless-kit/`：一键开启 `CDC-ACM + CDC-NCM` 复合设备、零网关 `usb0-dhcpd` 与 `rock5b-power` 功耗切换；
- `smart-fan/`：一键安装 `SoC + NVMe` 双温域融合无级平滑 PWM 智能风扇守护进程与 CLI。

希望这篇折腾实录和配套工具箱，能在某天你的板子突然亮起蓝绿灯时，也给你留下一根“一线生机”的 C2C 救命稻草嘿嘿～
