# Redmi K70 / SM8550 UX 调度移植状态

## 当前目标

- 设备：Redmi K70，SM8550 / qcom,kalama（Xiaomi 开源代号 vermeer；manet 是 K70 Pro）。
- 内核：ABK 当前 5.15.227 LTS 构建线（Android 13 GKI）。
- 形态：根目录独立 ABK 外置模块，不依赖其他内核模块仓库。
- 来源：SchedAssist/FrameBoost/UAD/boost 套件来自 OnePlusOSS SM8550 Android 16 modules commit cf0f11f042c5270d0ea2f9488954843fb62abb81；WALT 基线为 MiCode vermeer 官方源码 bsp-vermeer-t-oss（53ef33e），在其上打 FrameBoost/SchedAssist/task_overload 接入点并保留 walt_compat.c/h。

## 已完成

- 提取 SchedAssist、FrameBoost V1/multi-RTG、UAD ioctl、WALT 和必要头文件到根目录 files/。
- 采用官方 sched/sched_assist 与 sched/frame_boost 的目录关系，并修正 WALT 交叉引用。
- 增加根模块 Kconfig/Kbuild 包装和 WALT 接线。
- 根 patchpack 声明源码 copy、Kconfig/Kbuild append、defconfig 配置和 RVH callback 槽扩容。
- setup.sh 改为调用根模块安装脚本，不再依赖错误导入的模块。
- payload 闭包为 152 个文件（含原厂 provider CRC 表、异步 FrameBoost 实现、WALT `/dev/sched_boost` 接入和 per-thread `ux_state` procfs），patchpack 由生成器保持一一对应；Python 单元测试覆盖闭包与 ABI 守卫。
- 新增 tools/hook_census.py：按 Kconfig 条件编译求值后统计各 hook 的占用组件，并可对照目标 kheaders 校验 hook 是否存在。

## 已验证证据

- 基线 RVH：ACK android13-5.15 HEAD 为 5.15.227，kernel/tracepoint.c 中 ANDROID_RVH_NR_PROBES_MAX=2；槽满时 rvh_func_add() 返回 -EBUSY，是注册失败而不是覆盖。
- 实机 5.15.227 kheaders 共 588 个 vendor hook；payload 注册的全部 hook 在实机 kheaders 中均存在（hook_census --hooks 报告 0 missing）。
- 实机 /proc/modules（5.15.227 内核）：sched_walt 为 [permanent]，引用 7（qcom_lpm、migt、msm_performance、thermal_pause、metis、mi_schedule、qcom_cpufreq_hw），同时 metis、mi_schedule、migt 已加载。
- WALT 基线：Redmi K70 官方开源 bsp-vermeer-t-oss（5.15.78）自带 kernel/sched/walt/ 共 23 个文件，当前 payload 即这 23 个文件 + 自加 walt_compat.c/h；差异仅为我们打上的 FrameBoost、SchedAssist、task_overload、task_sched 接入点与 Xiaomi ABI 兼容层（walt_compat）。
- WALT 导出符号：实机 vendor sched_walt 共导出 24 个 __ksymtab_* 符号；我们原先缺 5 个（cpufreq_walt_set/get/reset_adaptive_freq、sched_get_nr_running_avg、set_task_boost，函数与签名都已存在但未导出），已补齐 EXPORT_SYMBOL，并由 tests/test_walt_abi.py 守住该集合。
- 上述 24 个导出符号的声明与 Redmi K70 官方 5.15.78 的 kernel/sched/walt 头文件逐条一致（规范化空白后无差异）。
- 符号闭包：四组 payload 共 182 个导出符号，组件间无重复；与 227 实机导出表对照，0 个与内核导出冲突（唯一的同名是 WALT 与 vendor sched_walt 的 24 个，属预期替换）。
- OEM data 槽：实机 panic 与反汇编确认 K70 `mi_schedule.ko` 占用 `task_struct->android_oem_data1[0]` 的魔数和槽 1 指针。SchedAssist 原 `OTS_IDX=0` 已迁至槽 5；626 个 K70 vendor KO 扫描未发现调度模块占用槽 5。详见 docs/SchedAssist-OEM-data冲突与槽位迁移.md。
- 模块编译：修正 `CONFIG_OPLUS_CPU_AUDIO_PERF=m` 下裸 `#ifdef` 导致 `sa_audio.o` 被跳过的问题，四个 KO 在 227 准备树完成模块级编译和 modpost。该结果不替代远程 ABK 同次内核构建。
- 原厂 OnePlus 197 FrameBoost KO 的 93 个未解析符号里，仅 3 个（fbg_android_rvh_schedule_callback、fbg_migrate_task_callback、get_oplus_rq）不在 227 实机导出表，三者都由我们的 SchedAssist payload 定义并导出（sa_common.c、sa_fair.c）。
- 原厂 OnePlus 197 SchedAssist KO 缺的 5 个符号（eas_opt_debug_enable、fake_cap_multiple、get_grp_adinfo、group_adjust、sa_adjust_group_enable）在本模块候选配置下均处于未启用的 #if 分支（静态活动行扫描为 0 引用）。
- 头文件闭包：payload 的 #include 对照 227 实机 kheaders，仅 4 个可选的 Oplus 头（cpufreq_effiency.h、cpufreq_health.h、cpufreq_bouncing.h、oplus_omrg.h）缺失，且都位于未启用的 CONFIG 分支内。
- 候选配置下注册 hook 数：SchedAssist 20、FrameBoost 8、WALT 52；合并去重后共 71 个 hook，三组件共享的 hook 共 9 个。WALT 注册 after_enqueue_task/after_dequeue_task，SchedAssist 注册 enqueue_task/dequeue_task，两者不是同一个 tracepoint。
- K70 vendor hook 占用（HyperOS 3.0.307 / 5.15.78 解包，626 个 .ko）：仅 7 个模块导入 `android_rvh_probe_register`，vendor 共触碰 56 个 `android_rvh_*` hook。与 payload 合并后，场景 A（我们的 WALT 替换 vendor `sched-walt.ko`）64 个 RVH hook、场景 B（保留 vendor WALT 且不加载我们的 WALT）59 个 RVH hook，最大占用均为 2，无超限。详见 docs/RVH槽位与vendor占用审计.md。
- `android_rvh_*` 才走受限槽位；`android_vh_*` 走普通 tracepoint，不受槽位限制（如 `android_vh_binder_restore_priority` 合并后为 FrameBoost + WALT + metis.ko 三个消费者）。
- WALT→SchedAssist 跨模块符号：旧 227 `sched-walt.ko` 引用的 `test_task_ux`、`should_ux_task_skip_cpu`、`should_ux_task_skip_eas`、`set_ux_task_to_prefer_cpu`、`oplus_check_preempt_wakeup`、`android_rvh_replace_next_task_fair_handler`、`task_tpd_mask`、`task_tpd_check`、`adjust_rt_lowest_mask`、`sa_skip_rt_sync` 在当前 OnePlusOSS SA 源码中全部有定义且 `EXPORT_SYMBOL`；`qcom_cpufreq_get_cpu_cycle_counter` 仅在 `CONFIG_ARM_QCOM_CPUFREQ_HW` 或 `CONFIG_OPLUS_WALT_QCOM_CPUFREQ_COMPAT` 启用时为 extern，ACK 227 的 gki_defconfig 两者都未启用，走 `U64_MAX` 静态内联。
- 旧快照曾用 NyaSU SDK 真实 `patchpack.plan()` 干跑 106 步，并在 ACK 5.15.227 的 tracepoint.c、kernel/Makefile、kernel/sched/Makefile、init/Kconfig、gki_defconfig 五个真实锚点上逐条成功。当前 `patchpack.json` 为 160 步（152 copy、4 append、3 replace、1 config）；新增文件均为纯 copy，procfs 接入使用 5.15.227 的真实 `tid_base_stuff` 与 `fs/proc/Makefile` 锚点。ACK 树中不存在会被 copy 撞上的 `include/linux/qcom-cpufreq-hw.h`、`include/linux/sched/walt.h`、`kernel/sched/walt/`、`kernel/oplus_cpu/`。
- ABK 工作流只上传 *.bundle.zip 与 license 文本（.github/workflows/build.yml 的 upload-artifact 段）；run 50582133912 的产物只有 boot/AnyKernel3 bundle，没有 .ko、Module.symvers、System.map。

### 2026-12-22 实机诊断结果

- 测试对象为 Redmi K70 vermeer（ColorOS 17 `V17.0.0`，5.15.227-android13-8-gcb2c70971551）。测试 KO 仅为本地诊断构建，CRC 来自同 GKI 符号表覆盖，不能作为正式产物。
- `oplus_bsp_sched_assist -> oplus_bsp_frame_boost -> ua_cpu_ioctl` 依次 `insmod` 成功并稳定运行。SchedAssist 创建完整 proc 节点；`dequeue_ux_thread` 在 5 秒内命中 82,837 次。性能 HAL 和 OplusUIFirst 实际写入 `sched_assist_scene`、`im_flag`、`im_flag_app`、`sched_impt_task`，证明 ColorOS 17 会调用移植后的原厂 SchedAssist ABI。
- 首轮 FrameBoost 测试崩溃在 `ua_cpu_ioctl` 的 `ofb_ioctl+0x114`，地址为 `abcdabcdacbdae2c`。反汇编确认原因是 UA KO 早于槽位迁移构建，仍内联 `OTS_IDX=0`，把 `mi_schedule` 写入槽 0 的 `0xabcdabcdacbdadbc` 当成 `struct oplus_task_struct` 并读取 `im_flag`。用 `OTS_IDX=5` 重建 UA 后，同一 `android.settings` 启动场景不再崩溃。
- 重建后的 ColorOS 调用已实测进入原厂 ioctl：4 次设置启动命中 `ofb_ioctl` 396 次、`ofb_ctrl_open` 2 次；命令分布中观察到 `CMD_ID_SET_FPS (0xc030de01)` 和 `CMD_ID_BOOST_HIT (0xc030de02)`。另一次 kretprobe 共 244 次，243 次返回 `-ERR_GROUP`，仅 1 次返回 0；`/proc/oplus_frame_boost/info` 仍没有活动 frame group。
- 这证明 ColorOS 17 自身能够调用 FrameBoost/UAD 的同步 ABI，且 ABI 入口兼容；但该轮尚未证明 boost 生效。多数 hint 因任务未进入 frame group 被内核按原逻辑拒绝。ColorOS 17 的 `libSchedAssistExtImpl.so` 还包含 `/proc/oplus_frame_boost_async/async_perf_ctrl` 和 `ofbAsyncOpen()`；当时 payload 未提供该节点，第五轮已按反编译协议补齐。

### 2026-12-22 第二轮：WALT 后端重建与 boost 套件补齐

- WALT 23 个同名文件整体替换为 MiCode vermeer 官方源码（bsp-vermeer-t-oss 53ef33e），保留自加 walt_compat.c/h 提供 Xiaomi migt 所需的 8 个导出与调用点。
- 在 vermeer WALT 上打入 FrameBoost 接入点：cpufreq_walt（SCHED_CPUFREQ_DEF_FRAMEBOOST flags 透传、fbg_freq_policy_util、fbg_add_update_freq_hook、waltgov_cb_data 导出）、walt.c（update_wake_up、fbg_game_ed）、walt_cfs（FRAME_BOOST_SELECT、set_frame_group_task_to_perfer_cpu）、walt_lb（fbg_skip_migration、fbg_need_up_migration、fbg_rt_task_fits_capacity）、walt_rt（order_index=0、fbg_rt_task_fits_capacity）、walt_halt（init_fbg_halt_mask）。
- 补回替换 WALT 后丢失的 SchedAssist 接入点：walt_cfs（task_tpd_check、should_ux_task_skip_eas、task_tpd_mask + sched_assist_spread_tasks + NR_WAKEUP_SELECT、should_ux_task_skip_cpu、set_ux_task_to_prefer_cpu、oplus_check_preempt_wakeup、android_rvh_replace_next_task_fair_handler 委托、SCHED_ASSIST 下 WALT MVP 降级为 NOT_MVP）；walt_lb（task_tpd_check/should_ux_task_skip_cpu）、walt_rt（adjust_rt_lowest_mask、test_task_ux、sa_skip_rt_sync、overutil 重试）、walt_halt（init_ux_halt_mask，随 CONFIG_OPLUS_ADD_CORE_CTRL_MASK 开关）。
- 接入 task_overload/task_sched：walt_lb_tick 调 get_ux_state_type + test_task_overload；walt.c update_all_clusters_stats 调 walt_update_cluster_id；walt_halt 的 halt/start 调 update_cpus_isolate_info。
- 官方 boost 套件进入 payload 并接线：ipc/（oplus_binder_strategy）、oplus_overload/（task_overload）、sched/eas_opt/、sched/qos_sched/、sched/task_sched/、uad/cpufreq_uag*（UAG 源码就位，配置暂未启用）。
- 反编译 `H:\K70内核模块反编译\source\migt.pdg.c`/migt.ko 核对：migt 的 WALT 依赖（cluster_head、core_ctl_set_boost、cpu_is_waiting_on_io、get_scale_exec_time、is_new_task、walt_sched_clock、walt_update_task_ravg、waltgov_cb_data、register/unregister_mi_update_fravg、register/unregister_walt_update_hooks、register/unregister_oem_freq_hook 等）全部落在保留的 24 个 vendor sched_walt 导出集合内；其余（cpu_to_cluster、fas_sched_clock、mi_*、register_mi_walt_get_indicies 等）由 Xiaomi 内核补丁或 metis 提供，不归 WALT。
- 新增 tests/test_walt_frame_boost_integration.py（6 项）与 tests/test_walt_sched_assist_integration.py（4 项）锁住上述接入点。

### 2026-12-22 第三轮：原厂 WALT provider 调用链闭合

- 对比原厂 K70 `sched-walt.ko` 与 227 候选模块的 ELF 未解析符号后，补齐此前遗漏的反向 provider 调用：`metis_update_top_task_info`、`mi_check_preempt_wakeup_hook`、`mi_dequeue_task_fair_func`、`mi_enqueue_task_fair_func`、`mi_pick_next_task_fair_hook`、`mi_schedule_hook`、`mi_scheduler_tick_hook`、`mi_select_task_rq_fair`、`mi_task_fork`、`mi_try_to_wake_up_func`、`mi_walt_get_indicies_func`、`oem_rvh_try_to_wake_up_success`、`oem_should_update_freq`、`pkg_enable`、`update_pkg_load`、`wake_render_func`、`walt_mi_irq_task_rq_balance_hook`、`register_corectl_boost_hook` 和 `get_cpu_util_without`。
- `walt_compat.c/h` 保留原厂两槽调度回调的短路语义，并用 weak 函数/变量保护缺失 provider；`mi_check_preempt_wakeup_hook` 按 K70 ABI 使用 11 参 bridge，而 227 WALT hook 为 10 参，不能直接强转。
- 原厂 WALT 的 provider CRC 共 20 条写入 `walt_compat_versions.S`，包括 metis/mi_schedule 的 18 个入口、`register_corectl_boost_hook=0x120d6a5e` 与 `get_cpu_util_without=0xc7c1f498`；这些是导入校验，不是新增导出。
- `core_ctl_init()` 在原厂位置向 metis 注册 `oem_corectl_boost_cpu(index, boost)`。非零 boost 将指定簇的有效 `min_cpus` 拉到全簇；清零恢复 sysfs 配置的 `user_min_cpus`，随后按原厂顺序调用 `eval_need`/`eval_need_32bit` 并唤醒 `core_ctl_thread`。
- `get_cpu_util_without` 在 K70 是 metis 导出的函数指针对象，不是函数。WALT 初始化时检测 provider 是否存在，再把原厂 `cpu_util_without` 填回该指针；provider 未加载时保持弱引用为零，不调用无效地址。
- `android_kmalloc_64_create` 在 227 是 KMI 保留布尔量；binder transaction 的 OEM 附加数据按原厂逻辑在其为真时走 64 字节缓存、否则走 96 字节缓存，必须清零后再写 pid/tid/时间。
- 已修正并回读 `qcom_cpufreq_get_cpu_cycle_counter`：不再因 227 配置关闭而编译成恒定 `U64_MAX`，改为 weak provider；K70 `qcom_cpufreq_hw` 存在时走原厂 cycle counter，缺失时才离线回退。
- 227 本地模块级构建通过（`make ARCH=arm64 LLVM=1 -j12 modules`），产物 `kernel/sched/walt/sched-walt.ko` 成功完成 LTO、modpost、CRC/`__versions` 和 BTF。回读确认上述 provider CRC 与原厂一致，回调地址检查和 11 参 bridge 均已生成。
- 与原厂导入表规范化比较，当前唯一未导入的原厂符号是 `set_next_entity`。这是有意差异：SchedAssist 启用时由 `android_rvh_replace_next_task_fair_handler` 接管选核，WALT 的 MVP/simple 分支不执行，因此不能重复调用；在 `CONFIG_OPLUS_FEATURE_SCHED_ASSIST=n` 时该调用仍保留。其余多出的 23 个导入来自已接线的 SchedAssist/FrameBoost 组件，不是遗漏。
- 以上只证明 provider ABI/CFI/CRC 与 227 目标构建闭合，尚未在已连接设备上加载验证；WALT 仍为内核 permanent 模块，不能把候选 KO 当作可并存模块直接 `insmod`。

### 2026-12-22 第四轮：FrameBoost frame_step 状态机补齐

- 按 SM8850 v16 multi-RTG 原厂实现补齐 501–507 stage 所需的 `FRAME_STEP_VSYNC` 到 `FRAME_STEP_DO_FRAME_END` 状态机：`do_frame_step_hint()` 根据阶段启动/停止 step timer 与 half-vsync timer，超时后按原厂顺序调用 `set_frame_util_min(..., true)` 与 `default_group_update_cpufreq()`。
- `frame_info` 保存对应 `frame_group` 与 timer 指针；`frame_info_init()` 与 `frame_group_init()` 按原厂双重初始化顺序关联对象，`frame_timer_init()` 初始化全部 multi frame 的 monotonic hrtimer 和锁。
- multi-RTG UAD ioctl 增加原厂 `stage_mapping_step()`；只有 `/proc/fbg/frame_boost_stage_enabled` 开启且 group 为 active multi frame 时，501–505 才写入 step 并驱动状态机，`FRAME_BOOST_END` 映射到结束步骤。默认关闭以保持现有行为。
- 增加 `/proc/fbg/frame_boost_fps_data`，支持原厂 `60,3,4,4,400,500` 参数格式及范围校验；写入先由 `proc_dostring` 复制到内核缓冲再解析，修正上游样本将 `void __user *` 直接交给 `sscanf` 的兼容性问题。
- 227 模块级构建通过：`oplus_bsp_frame_boost.ko` 导出/包含 step timer 与 hint 实现，`ua_cpu_ioctl.ko` 正确导入 `do_frame_step_hint`、`set_frame_step_by_grp`、active group 查询和 stage switch；LTO、modpost、CRC 与 BTF 均生成成功。45 项 Python 单测通过。
- 以上是代码和模块级构建证据，尚未实机验证动画 stage 到达、timer 命中、CPU 频率变化和帧耗时收益。当前一加 12 原厂包与 K70 反编译目录均未提供 `/proc/oplus_frame_boost_async/async_perf_ctrl` 的实现，async 调用者协议仍缺证据，不能以空节点或盲目转发替代。

### 2026-12-22 第五轮：UAG governor 与原厂 cpufreq_health provider

- 启用 UAG 后逐层修正了原厂源码的 K70/227 集成缺口：`uag_trace.h` 从依赖当前编译目录的 `.` 改为 `kernel/oplus_cpu/uad`，保证外置模块能在 227 树中生成 trace header。
- 对照一加 12 原厂 `cpufreq_uag.ko` 的导出符号，确认原厂并非只启用 `OPLUS_CPU_FREQ_GOV_UAG`，还启用了 `UAG_NONLINEAR_FREQ_CTL`、`OPLUS_UAG_USE_TL`、`OPLUS_UAG_AMU_AWARE`、`OPLUS_MULTI_LV_TL` 与 `OPLUS_UAG_SOFT_LIMIT`。默认关闭这些选项时原厂源码自身也会因 `uag_gov_policy::len`、slab 属性和非线性 OPP 接口缺失而无法编译。
- 补齐原厂 `cpufreq_health.ko` provider 及 `include/linux/cpufreq_health.h`：由 PM-OPP 读取频点电压并导出 `freq_to_voltage`，同时提供 `cpufreq_health_register`、统计与 WALT 状态接口。K70 5.15 没有 `topology_cluster_id()`，按其配频簇 ABI 使用 `topology_physical_package_id()` 并增加负簇号边界检查。
- WALT 对 UAG 补齐原厂需要的 `sched_ravg_window` 与 `cpu_util_freq_walt` 两个导出。它们是 WALT 已存在的真实对象/函数，不是伪造常量；K70 vendor WALT 原来没有导出，因此这是为 UAG 增加的兼容导出。
- 在 227 准备树完成 `cpufreq_uag.ko` 与 `cpufreq_health.ko` 的 LLVM/LTO 编译、modpost、CRC 和 BTF。UAG 的三个此前缺失导入 `sched_ravg_window`、`cpu_util_freq_walt`、`freq_to_voltage` 均由本次 payload 的真实 provider 解析。
- 加载顺序必须是 `sched-walt` 可用后加载 `cpufreq_health.ko`，再加载 `cpufreq_uag.ko`。UAG 真正切换为 `uag` governor 仍需 ColorOS/性能 HAL 写 `scaling_governor` 或 sysfs；仅加载模块不会替代当前 governor。尚未实机验证 governor 切换、频率收益和温度/功耗。

## 共享 hook（候选配置）

- android_rvh_can_migrate_task：SchedAssist、WALT
- android_rvh_cpu_cgroup_online：SchedAssist、WALT
- android_rvh_flush_task：FrameBoost、WALT
- android_rvh_new_task_stats：FrameBoost、WALT
- android_rvh_schedule：SchedAssist、WALT
- android_rvh_try_to_wake_up：FrameBoost、WALT
- android_rvh_wake_up_new_task：SchedAssist、WALT
- android_vh_binder_restore_priority：FrameBoost、WALT
- android_vh_scheduler_tick：SchedAssist、WALT

## 配置与限制

- 当前 ABK 构建将 SchedAssist、FrameBoost、multi-FBG、音频调度、UAD ioctl 和 Binder strategy 内建，CONFIG_SCHED_WALT=y 保持 ROM permanent vendor sched_walt.ko。
- OPLUS_SYSTEM_KERNEL_QCOM=y 时 SchedAssist 走 QCOM 分支：注册 enqueue_task/dequeue_task，关闭 check_preempt_wakeup、replace_next_task_fair、find_lowest_rq、post_init_entity_util_avg（WALT 自己仍注册其中一部分）。
- OPLUS_SCHED_GROUP_OPT 为 bool 默认 y，依赖 =m 的 SchedAssist；Kconfig 会把 bool 的 mod 提升为 yes，所以该组 hook 会启用，除非显式关闭。
- FrameBoost 选择官方 multi-RTG 版本，并与对应 UAD multi-RTG ioctl 配对；仍需 227 编译验证。
- 已纳入并启用：OPLUS_BINDER_STRATEGY=m、OPLUS_FEATURE_ABNORMAL_FLAG=m（task_overload）、OPLUS_FEATURE_TASK_SCHED=m、OPLUS_FEATURE_EAS_OPT=m、OPLUS_FEATURE_QOS_SCHED=m；对应源码/头文件来自 OnePlusOSS SM8550 v16。
- 已启用并完成模块级构建：OPLUS_CPU_FREQ_GOV_UAG=m、OPLUS_FEATURE_OCH=m，以及原厂 UAG 所需的 nonlinear/target-load/AMU/multi-level/soft-limit 子选项。`touch_boost.c` 仍未启用；一加 12 原厂 `cpufreq_uag.ko` 未发现其 `touch_boost_init` 符号，因此当前保持与目标原厂 KO 一致。
- OPLUS_FEATURE_SCHED_SPREAD：WALT 侧接入分支已保留（与 OnePlus 官方 WALT 一致），但 v16 payload 无 `sched_assist_spread_tasks` 实现（旧版在 oem_fair.c）；该 bool 选项保持默认 n，避免链接缺失。
- 频率聚合差异：OnePlus WALT 把 `walt_enable_frequency_aggregation()` 改成空函数（注释：已启用 FrameBoost），vermeer WALT 仍保留原实现（置 `sched_freq_aggr_en`）。当前未改动，避免擅改小米 `sched_boost` 行为；若 ABK 实测发现 FBG 调频被聚合削弱，再按 OnePlus 方式在该函数内关闭聚合。
- 目标一加 12 原厂模块没有启用证据的项继续不纳入：`oplus_bsp_frame_boost.ko` 无 VT-cap 接入，`cpufreq_uag.ko` 无 `touch_boost_init`/touch-boost 符号，原厂模块集合也没有独立 sched-tune 模块；为避免扩大 ABI/行为面，保持关闭。`/dev/sched_boost` 已在第五轮后按 ColorOS 17 调用协议补入 WALT。
- ColorOS 17 客户端发送的 stage 218/219、501–507 已补入 frame_ioctl.h 枚举；multi-RTG 版本的 frame_step 定时器状态机与 FPS 参数节点已 backport。V1 路径不宣称具备该状态机，目标配置仍选择 multi-RTG。
- 实机 vendor sched_walt 已加载且为 permanent，本模块候选也生成同名 sched-walt.ko；不能在运行时卸载/替换，也不能并行加载或加入持久加载表。
- 替换 vendor sched_walt 还需要导出符号 CRC 与 vendor 消费者一致（实机 CONFIG_MODVERSIONS=y）；名字补齐不等于 CRC 匹配，须在 227 构建后校验。
- RVH 扩容保留 2→3：按 K70 5.15.78 vendor 占用最大 2 槽已足够，2→3 不是占用必需；但手机当前内核版本串与 ABK run 50582133912 的输出一致，该 run 带旧 `abk_rvh_slots` 的 2→3 补丁，保留与当前运行内核一致（版本串不能单独证明补丁内容）。SchedAssist 的注册宏检查返回值并在失败时中止初始化，WALT 忽略 register_trace_* 返回值（槽满时该 hook 会静默缺失）。
- 不使用原厂 197 KO；必须在同一 5.15.227 构建中生成 Module.symvers、KO、CRC/CFI 结果。
- 当前 App 动画卡顿尚无 Redmi K70 同 App FrameTimeline 基线，暂不能归因于 FrameBoost。
- 本地准备树的 cgroup 符号 CRC 与实机不一致，普通加载被内核拒绝；测试专用覆盖值曾让 SchedAssist 进入运行时并暴露槽 0 panic。该覆盖不可作为交付物，必须由 ABK 同次构建生成正确 CRCs。

### 不替换 vendor WALT 的 /dev/sched_boost 调度路径

移植版 WALT 的原始共享页实现由 walt_module_init() 初始化，并在 per_task_boost() 中把活跃 hint 变成严格最大 task boost。当前设备的 permanent sched_walt.ko 由 ROM 提供，因此 built-in sidecar 单独注册同 ABI 的三槽共享页，等待 vendor WALT 完成初始化后注册 android_rvh_select_task_rq_fair。活跃 hint TID 的唤醒选核会在该线程允许的在线 CPU 集合内选择最高 capacity CPU，从而产生实际的 CPU placement boost。

这个兼容路径保留厂商 WALT，当前实现的调度效果是 wake placement，不复刻移植版 WALT 的严格最大 util boost。运行时验收需要确认 KSU 策略给 /dev/sched_boost 正确打标签、ColorOS 成功 mmap 共享页，并在日志中观察到 tid=... moved from cpu... to cpu...。

## 下一步门禁

1. ABK 侧补产物收集（所有 .ko、Module.symvers、System.map），否则成功 run 也无法手动 insmod。
2. 用 ABK 227 远程 workflow 生成同次构建的模块和 Module.symvers，复核候选 WALT 的原厂 provider CRC/CFI、导入闭包及全部依赖；本地模块级构建不能替代 ABK 同次内核产物。
3. 用正确 CRC 的 ABK 产物复测槽 5 版 SchedAssist，再按依赖顺序测试 FrameBoost、UAD。WALT 必须先解决旧 vendor sched_walt 的替换方案与 vendor 消费者符号 ABI（24 个导出名已对齐，CRC 未验证）；每一步读取 dmesg、proc 节点和符号命中情况。
4. KSU/模块加载必须走 `post-fs-data`（zygote/system_server 之前）早加载：system_server 的 libSchedAssistExtImpl 在构造函数里一次性 open `ctrl`/`sys_ctrl` 并缓存 fd，失败即 `-1` 且不重试；开机后 insmod 会导致 ColorOS 永远发不出 stage 201/400、frame group 永远为空。`service.sh` 太晚。
5. 手机连上 ADB 后拉取当前 5.15.227 的 `/vendor/lib/modules` 模块，用 `tools/vendor_hook_owners.py` + `tools/hook_census.py --vendor-hooks` 复扫，确认最大占用仍为 2（当前决定保留 2→3 扩容，与已刷入内核一致）。
6. 以同一 App 的冷/热启动 FrameTimeline 做 A/B，对比动画卡顿是否改善。
7. 实机按依赖顺序验证 `cpufreq_health.ko -> cpufreq_uag.ko`，确认 governor 是否被性能 HAL 选择及实际频率收益；验证已 backport 的 frame_step 状态机。加载本版 `ua_cpu_ioctl.ko` 前必须位于 zygote/system_server 之前，确认 ColorOS 17 的 `libSchedAssistExtImpl` 能打开并持续调用 `oplus_frame_boost_async/async_perf_ctrl`，再以 FrameTimeline 验证收益；`/dev/sched_boost` 等剩余项继续按原厂调用链补齐。

## 2026-12-22 第五轮：补齐 ColorOS 17 异步 FrameBoost 节点

- 新增 `files/kernel/oplus_cpu/uad/ua_ioctl/frame_boost/async_perf_ctrl.[ch]`，在现有 `ua_cpu_ioctl.ko` 内创建原厂路径 `/proc/oplus_frame_boost_async/async_perf_ctrl`。不是新建旁路模块，也不引入 Sailboat 源码。
- 协议来自 ColorOS 17 `libSchedAssistExtImpl.so` 的 `ofbNotifyMsg` 反编译：消息固定 48 字节，8 条命令固定为 `_IOWR(0xfb, 1..8, struct ofb_async_msg)`，即 `0xc030fb01` 到 `0xc030fb08`；实现提供普通与 compat ioctl。
- 场景开始/结束通知通过现有 multi-RTG 真接口建组、绑定 UI/Render 线程、设置 `FRAME_START`/`FRAME_END`、滚动窗口、刷新调频并回收本节点拥有的组。热启动和 applet 走同一生命周期；fling 使用 hrtimer，超时钳制到 1–2000 ms（缺省 500 ms）后结束本轮 boost。
- `enqueue/dequeue` 中客户端未暴露完整语义的 `arg3/arg4` 不臆造用途；当前只对任务所在的活动 multi-RTG 刷新调频，不修改逐帧状态，避免与现有 `BOOST_FRAME_START`/`FRAME_BOOST_END` 状态机冲突。
- 修改 legacy `BOOST_MOVE_FG(group_id=-1)`：先查该 pid 是否已在活动 multi-RTG 中，存在则复用，不再重复分配；对应组已有相同 UI pid 时不重复调用 `set_ui_thread`，避免触发清空全部任务。`BOOST_MOVE_FG` 与异步节点共用模块内部 `ofb_group_setup_lock`，串行化建组/复用/释放，未新增对外导出符号。
- 以上实现只调用 `task_get_frame_group_id`、`alloc_multi_fbg`、`release_multi_fbg`、`set_ui_thread`、`set_render_thread`、`set_frame_state`、`rollover_frame_group_window`、`default_group_update_cpufreq` 等现有原厂导出符号，未改变这些符号的签名、CRC 或模块对外 ABI。
- 验证：在 227 准备树以 `ARCH=arm64 LLVM=1` 完成完整 `make modules`，`ua_cpu_ioctl.ko` 通过 LTO、modpost、CRC 与 BTF；产物中只读确认包含 `oplus_frame_boost_async`、`async_perf_ctrl` 及相关未解析导入。Python 全量 55 项测试通过，新增 6 项固定 48 字节布局、ioctl 数值、命令覆盖、生命周期接线和 legacy 组复用。
- 未验证：当前无 ADB 设备，尚未实机 `insmod`，因此不宣称 ColorOS 已成功打开节点或卡顿已经改善。仍需确认 SELinux 对原厂路径的放行、system_server 构造期 open 是否成功、`/proc/oplus_frame_boost/info` 是否出现活动 multi-RTG，以及同一 App 的 FrameTimeline A/B。

## 2026-12-22 第六轮：补齐 `/dev/sched_boost` 共享页调用

- ColorOS 17 `libSchedAssistExtImpl.so` 的原厂调用不是 ioctl：`initSchedBoost()` 以读写方式打开 `/dev/sched_boost`，随后 `mmap` 一页共享内存；`lockBoostHint(true/false)` 对 3 个槽做线程级引用计数，每槽依次为 `u32 active` 和 `s32 tid`。K70 反编译目录只有外部 `.ko`，小米 vermeer 开源源码只有 WALT 自身的 `sched_boost` sysctl，没有这个设备 consumer，不能把两者按同名误接。
- 在现有 `sched-walt.ko` 内新增 `sched_boost_hint.c/.h`，注册原厂设备名 `sched_boost`，仅允许从偏移 0 映射一页；页内 3×8 字节布局与 ColorOS 客户端一致。设备注册失败只记录 warning，不阻断 WALT 初始化，避免额外设备成为调度模块的硬依赖。
- 公开树缺少该设备的内核 consumer，因此补全实现复用本仓库从 vermeer 官方树重建的 WALT per-task boost：每次计算 `per_task_boost()` 时读取 3 个共享槽，对 active 且 tid 匹配的活动线程返回 `TASK_BOOST_STRICT_MAX`。这是原厂共享页协议与本仓库现有 WALT 调度能力的组合实现，不改 ABI、不新建模块、不伪造成功返回；也没有把 hint 持久写进 task 状态，关闭 hint 后下一次调度决策即失效。
- 227 准备树完成完整 `make modules`，`sched-walt.ko` 的普通对象、LTO、modpost、CRC 和 BTF 均通过。新导入的 4 个内核符号 CRC 为 `remap_pfn_range=0x8fecce95`、`__alloc_pages=0x58b04525`、`__free_pages=0x5157c749`、`misc_register=0x9f842df6`；没有新增 `__ksymtab_*` 导出。Python 全量 59 项测试通过；新增 4 项固定槽布局、映射边界、真实 TID 判定、WALT 接线以及“设备失败不阻断 WALT”。
- 未验证：仍需在 ColorOS 端确认 ueventd/SELinux 是否生成并放行该节点、`system_server` 是否能成功 mmap、3 个槽的活动 TID 是否出现在 WALT boost 路径，以及持锁临界区和打开 App 动画的实机收益。因为 system_server 缓存 fd，最终必须早于 system_server 加载；开机的后置手动 `insmod` 不足以让已经失败的 open 恢复。

## 2026-12-22 第七轮：补齐 `/proc/<pid>/task/<tid>/ux_state`

- 对 ColorOS 17 `libSchedAssistExtImpl.so` 做完整路径审计后发现遗漏：`setThreadAsUx(pid, tid, state)` 直接写 `/proc/<pid>/task/<tid>/ux_state`，不需要 ioctl。现有 OnePlusOSS 5.15 模块源码只有全局 `ux_task`/`ux_task_app` 节点，公开 SM8550 内核树也没有该 per-thread 入口，因此按目标调用协议在 ABK 核心补丁中补回。
- 新增 `fs/proc/oplus_ux_state.c`，在 5.15 `tid_base_stuff[]` 注册任务目录下的 `ux_state`；写路径解析十进制状态后，通过 `symbol_get(write_task_ux)` 调用已由 SchedAssist 原厂源码导出的既有实现。核心不直接链接模块符号，模块未加载时返回 `-ENOENT`，不会让内核启动或模块加载产生硬依赖。
- 权限按原接口语义分流：真实 UID 为 root/1000 时以系统身份允许对目标线程写入；其他 App 使用同进程校验，只能写自己的线程。读路径通过 SchedAssist 新增的只读导出 `oplus_proc_thread_ux_state_get` 返回静态 `ux_state`，同样使用 `symbol_get`，没有改变既有 `write_task_ux` 签名或行为。
- ABI 复核：一加 12 原厂 `oplus_bsp_sched_assist.ko` 的 `__crc_write_task_ux` 为 `0x075a4f9d`，227 重建模块保持完全相同的 `0x075a4f9d`；`get_ux_state_type` 与 `oplus_set_ux_state_lock` 的 CRC 也分别保持 `0x86d411d3`、`0xf6aaa603`。新增读 helper 的 CRC 为 `0xaea95e14`，只供本内核 proc 补丁动态取得，不替换原导出。
- 同步更新根目录 ABK `patchpack.json` 和传统安装脚本：总步数 160，payload 152。227 准备树完成普通对象、vmlinux LTO、modpost、CRC、BTF 以及 `sched_assist.ko`/`sched-walt.ko` 等全部已配置模块构建；Python 全量 63 项测试通过。
- 这轮本地构建只是验证补丁能编译进 227 树，不等于最终构建完成；按约束仍需把当前 160 步版本提交到远程 ABK 执行目标构建。当前无 ADB，尚未实机验证 ColorOS SELinux 对该 proc 项的放行、system_server 写入目标 App 线程的返回值，以及 `ux_state` 是否进入 SchedAssist 调度状态机。

## 2026-12-22 第八轮：准备原厂调用只读验收

- 新增 `tools/adb_coloros_frame_boost_probe.py`，用于模块在 `zygote/system_server` 之前加载后，采集原厂调用证据。工具只读节点、原厂进程 fd/mmap、`/proc/modules`、`/proc/oplus_frame_boost/info` 和限量的 dmesg/logcat，不写调度节点、不发送 ioctl、不加载模块，也不模拟 boost。
- 验收重点是 `system_server` 是否已经持有 `oplus_frame_boost`、`oplus_frame_boost_async`、`oplus_binder`、`sched_assist` 或 `/dev/sched_boost` 的 fd/mapping，以及目标 App 线程的 `ux_state` 是否由 ColorOS 原厂客户端写入。只有这些证据出现且 `frame_boost/info` 出现活动组，才进入 FrameTimeline A/B。
- 当前仍无 ADB 设备；工具已通过 Python 语法检查，无设备时明确失败，未把“无法连接”误报为验收通过。全量 63 项现有单元测试仍通过。
