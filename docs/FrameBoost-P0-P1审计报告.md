# Redmi K70 FrameBoost 移植审计

## 结论

根目录现在是独立 ABK 外置模块，目标为 Redmi K70 / SM8550 / 5.15.227。错误导入的 Sailboat kernel module 已移除，不再是源码或构建依赖。SchedAssist/FrameBoost/UAD 对齐 OnePlusOSS SM8550 Android 16 commit cf0f11f042c5270d0ea2f9488954843fb62abb81。

WALT 基线为 Redmi K70 官方开源 bsp-vermeer-t-oss（5.15.78）的 kernel/sched/walt（23 个同名文件 + 自加 walt_compat.c/h），已在其上打入 FrameBoost 18 处接入点和 SchedAssist/task_overload/task_sched 接入点。实机 5.15.227 已加载 vendor sched_walt（[permanent]，引用 7），同名模块冲突和加载/替换顺序是 P0 阻断，不得并行 insmod，也不得加入持久加载表。

## 源码闭包

- SchedAssist：files/kernel/oplus_cpu/sched/sched_assist/
- FrameBoost V1 与 multi-RTG：files/kernel/oplus_cpu/sched/frame_boost/
- UAD ioctl：files/kernel/oplus_cpu/uad/ua_ioctl/
- boost 套件：files/kernel/oplus_cpu/ipc/（binder_strategy）、oplus_overload/（task_overload）、sched/eas_opt/、sched/qos_sched/、sched/task_sched/、uad/cpufreq_uag*
- WALT：files/kernel/sched/walt/
- WALT/QCOM 头文件：files/include/linux/
- 根 Kconfig/Kbuild：files/kernel/oplus_cpu/、sched/、uad/

## ABI 结论

原厂 197 KO 不能直接加载到 227：版本号、结构体布局、OEM 数据槽位、Module.symvers CRC、Clang CFI 和 hook 消费者都可能不同。源码移植必须在 227 的同一次 ABK 构建中重建，禁止空导出或强制加载不匹配 KO。

当前源码仍需通过 227 构建确认：get_oplus_rq、OTS/ORQ 生命周期、FrameBoost callback、WALT 调频回调、RVH 槽容量、UAD proc/ioctl 节点和签名/加载链。

## 当前门禁

- 根 patchpack/source 闭包：已通过。
- Python 语法和根模块针对性测试：已通过（含 tools/hook_census.py）。
- RVH 上限 2、槽满返回 -EBUSY 已在 ACK android13-5.15（5.15.227）核实；实机 kheaders 的 588 个 hook 覆盖 payload 注册的全部 hook。
- ABK 产物：工作流只上传 boot/AnyKernel3 bundle，不导出 .ko / Module.symvers / System.map（P0 阻断）。
- 227 远程编译、modpost/CRC/CFI：未完成（本轮新增的 WALT SA 接入点、vermeer WALT、5 个 boost 套件模块与 stage 枚举均未编译验证）。
- 手机诊断 `insmod`：已完成。SchedAssist 的 proc 写接口与 FrameBoost 的 `SET_FPS`/`BOOST_HIT` ioctl 均已被 ColorOS 17 实际调用；UA 必须与 SchedAssist 使用同一个 `OTS_IDX=5` 重建，否则会解引用 `mi_schedule` 的槽 0 哨兵并 panic。
- App 动画收益：未完成。当前 `BOOST_HIT` 绝大多数返回 `-ERR_GROUP`，没有任务进入 frame group；ColorOS 17 期望的 `oplus_frame_boost_async/async_perf_ctrl` 节点也尚未提供。
- 正式模块加载：未完成。实机只用同 GKI 临时 CRC 的诊断 KO 验证了调用链，最终 CRC/CFI 必须来自远程 ABK 的 5.15.227 同次构建。
