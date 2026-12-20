# ColorOS / OnePlus UX 调度移植状态

状态日期：2026-12-20

测试设备：`PYB110`，代号 `vermeer`，当前槽位 `_b`

测试内核：

```text
5.15.227-android13-8-gcb2c70971551
SMP preempt mod_unload modversions aarch64
```

## 结论摘要

| 项目 | 状态 | 说明 |
|---|---|---|
| RVH 槽位扩容 | 已实现并验证 | 内核上限从 2 扩为 3，可容纳 metis、原厂 WALT 和 SchedAssist |
| SchedAssist 核心 | 已实现并验证 | 默认启用调度 hooks，模块常驻，不可卸载 |
| `wake_up_new_task` | 已恢复并验证 | 新任务可从父任务继承 UX 状态 |
| 任务退出 notifier | 已修复并验证 | 只依赖 `profile_event_register`，已观测到真实调用 |
| Binder strategy | 已实现并验证 | 新版默认启用 Binder hooks |
| 原厂 ColorOS 调用链 | 已验证可以接入 | system_server、performance HAL 和应用线程均成功访问 proc 节点 |
| FrameBoost | **未实现** | 没有编译或加载 FrameBoost，也没有创建对应 proc 节点 |
| TPD、DDL、音频调度 | **未实现完整接口** | 当前模块没有创建原厂客户端会访问的全部节点 |
| OnePlus WALT 替换栈 | 实验状态 | 仍有关键 CRC 未匹配，当前继续使用原厂小米 WALT |

## 仓库组成

本仓库根目录是独立的 `ABK_RVH_SLOTS` 外部模块，负责在 ABK 原生编译内核前修改
`kernel/tracepoint.c`。

`Sailboat_kernel_5.15/` 是 OnePlus UX 调度源码快照，模块集版本为 `0.89.0`。

关键路径：

```text
patchpack.json
scripts/patch_tracepoint.py
Sailboat_kernel_5.15/files/kernel/oplus_cpu/sched_assist/
Sailboat_kernel_5.15/files/kernel/oplus_cpu/ipc/
Sailboat_kernel_5.15/files/kernel/sched/walt/
```

## RVH 槽位扩容

原 Android 13 / 5.15 内核定义：

```c
#define ANDROID_RVH_NR_PROBES_MAX 2
```

当前目标栈需要同时注册三个 restricted vendor hook：

| Tracepoint | 调用者 |
|---|---|
| `android_rvh_enqueue_task` | metis、SchedAssist 及原有调度栈 |
| `android_rvh_wake_up_new_task` | metis、小米 WALT、SchedAssist |

`ABK_RVH_SLOTS` 将该值改为 3。原分配器已经按
`ANDROID_RVH_NR_PROBES_MAX + 1` 分配，包括末尾的 NULL 哨兵，因此不需要改动
其他注册逻辑。

ABK 构建日志已确认执行 `abk_rvh_slots: 1 个补丁步骤`。当前测试内核包含该补丁。

相关文件：

```text
patchpack.json
scripts/patch_tracepoint.py
setup.sh
```

## 已实现的 SchedAssist

### 模块属性

```text
name=oplus_bsp_sched_assist
vermagic=5.15.227-android13-8-gcb2c70971551 SMP preempt mod_unload modversions aarch64
```

当前测试模块 SHA-256：

```text
32fd504d1a1f376788b838bb7b1f2a07d5aa7c70a01e728692853e99bcd058fd
```

编译配置：

```text
CONFIG_OPLUS_SYSTEM_KERNEL_QCOM=y
CONFIG_OPLUS_FEATURE_SCHED_ASSIST=m
```

`enable_sched_hooks` 默认值为 `true`，sysfs 权限为只读。模块初始化会注册完整的
Qualcomm 路径调度 hooks，包括 `android_rvh_enqueue_task` 和
`android_rvh_dequeue_task`。

已实现以下兼容性修改：

- OTS 指针保存在 `task_struct::android_oem_data1[3]`，避开厂商其他模块占用的槽位。
- `get_oplus_task_struct()` 增加地址有效性和对象归属校验。
- OTS 使用独立链表跟踪，重复或并发释放不会再次归还同一个 slab 对象。
- 初始化失败时释放 OTS、slab cache 和已经创建的 proc 节点。
- 支持 OTS 清点的 deinit 路径，但最终模块不提供卸载入口。
- `enable_sched_hooks` 注册失败会记录明确日志，初始化不会因某个 hook 返回
  `-EBUSY` 而卸载已经注册 restricted hook 的代码。

### Restricted hook 限制

SchedAssist 会注册 Android restricted vendor hook。该 hook 类型没有可用的运行时
注销机制，`UNREGISTER_TRACE_RVH` 在此内核中为空。

因此 `oplus_bsp_sched_assist.ko` 被设计成永久模块，源码中没有
`module_exit()`、`cleanup_module()` 或 `oplus_sched_assist_exit()`。

**严禁在当前启动中执行 `rmmod oplus_bsp_sched_assist`。** 卸载模块会让已注册的
RVH 表继续指向失效地址并触发内核 panic。

### 已创建的 proc 节点

```text
/proc/oplus_scheduler/sched_assist/debug_enabled
/proc/oplus_scheduler/sched_assist/sched_assist_enabled
/proc/oplus_scheduler/sched_assist/sched_assist_scene
/proc/oplus_scheduler/sched_assist/ux_task
/proc/oplus_scheduler/sched_assist/ux_task_app
/proc/oplus_scheduler/sched_assist/im_flag
/proc/oplus_scheduler/sched_assist/im_flag_app
/proc/oplus_scheduler/sched_assist/sched_impt_task
/proc/oplus_scheduler/sched_assist/lowend_plat_opt
```

`ux_task` 接受 `p <pid> <value>` 和 `r <pid>` 控制格式。ColorOS performance HAL
已经实际写入 `p <pid> 132`，内核返回完整写入长度，表明格式和状态更新成功。

`ux_task_app` 与 `im_flag_app` 已由原厂应用侧 native 接口实际访问。

### `wake_up_new_task` 状态继承

已恢复 OnePlus 原始 handler：

- 读取新进程的用户态栈顶。
- 当栈顶标记满足 `HI_MASK` 和 `HI_FLAG` 条件时，继承父任务组长的 UX 状态。
- 通过 `android_rvh_wake_up_new_task` 注册到第三个 RVH 槽位。

实测新进程结果为：

```text
ux_state=0x2 ux_prio=0 ux_nice=7
```

### 任务退出 notifier

原实现只需要查找 `profile_event_register`。此前为模块清理增加的
`profile_event_unregister` kprobe 在该内核上失败，导致整个 notifier 被跳过。

最新版已经移除该额外依赖，并恢复以下条件：

```c
if (enable_sched_hooks && !detect_symbol() && _profile_event_register)
```

最新版日志不再包含 `profile_event_unregister lookup failed`。kprobe 实测
`process_exit_notifier` 在 22 秒内命中 187 次。

## 已实现的 Binder strategy

### 模块属性

```text
name=oplus_binder_strategy
vermagic=5.15.227-android13-8-gcb2c70971551 SMP preempt mod_unload modversions aarch64
```

当前测试模块 SHA-256：

```text
1894eafc7dda3540e5bc50f67e770045f803e3ad3f45b07e79e01c140a597f67
```

`enable_binder_hooks` 默认值为 `true`。最新版无需再手动传入
`enable_binder_hooks=1`。

Binder transaction 的 OPlus 私有状态通过模块自己的 hash table 管理，没有占用
`millet_binder` 等现有厂商模块使用的 transaction vendor data。

模块提供正常卸载路径，包括：

- 注销所有 Binder vendor hooks。
- 清理 `/proc/oplus_binder`。
- 销毁 `oplus_binder_struct` slab cache。

它依赖 SchedAssist 导出的任务状态接口，因此加载顺序必须是先生成
SchedAssist，再加载 Binder strategy。

### 已创建的 proc 节点

```text
/proc/oplus_binder/async_ux_enable
/proc/oplus_binder/set_last_async_ux
/proc/oplus_binder/set_async_ux_after_pending
/proc/oplus_binder/ux_flag
/proc/oplus_binder/all_tasks_ux_sts
/proc/oplus_binder/sched_debug
/proc/oplus_binder/use_t_vendordata
/proc/oplus_binder/unset_async_ux_inrestore
```

`ux_flag` 接受 `p <pid> <flag>`。当 `pid=-1` 时表示调用者当前线程。
`system_server` 实测会写入 `p -1 1` 和 `p -1 0` 控制当前 Binder 线程状态。

## 原厂 ColorOS 接入情况

原厂没有单独的 SchedAssist 常驻守护进程。调用由以下进程直接发起：

- `/system/framework/oplus-services.jar` 中的 `system_server` 扩展。
- `/system/framework/oplus-framework.jar` 中的
  `com.oplus.uifirst.OplusUIFirstManager`。
- `/system_ext/lib64/libSchedAssistJni.so` 和
  `/system_ext/lib64/libSchedAssistExtImpl.so`。
- `/odm/bin/hw/vendor-oplus-hardware-performance-V1-service`。

`zygote64` 已预加载 JNI 和 ExtImpl 库。实测原厂调用如下：

| 调用进程 | 线程 | 访问接口 | 结果 |
|---|---|---|---|
| OPPO performance HAL，PID 2349 | `binder:2349_*` | `proc_ux_task_write` | 写入 `p 6291 132`，返回 10 |
| `system_server`，PID 4805 | `OplusUIFirst` | `proc_im_flag_write` | 写入成功 |
| `system_server`、Launcher 等 | Binder/主线程 | `proc_async_ux_flag_write` | 写入并返回成功 |
| 设置、键盘等应用线程 | 应用线程 | `proc_im_flag_app_write` | 写入成功 |

界面启动、滑动和返回测试期间，原厂模块共调用：

- `proc_ux_task_write` 10 次。
- `proc_im_flag_write` 4 次。
- `proc_im_flag_app_write` 9 次。

这证明原厂 ColorOS 调度客户端已经能够直接驱动本移植的核心 UX 接口。

## 未实现部分

### FrameBoost：明确未实现

当前没有导入、编译或加载 FrameBoost 内核实现，也没有启用：

```text
CONFIG_OPLUS_FEATURE_FRAME_BOOST
```

以下 FrameBoost 接口均未创建：

```text
/proc/oplus_frame_boost/ctrl
/proc/oplus_frame_boost/sys_ctrl
/proc/oplus_frame_boost_async/async_perf_ctrl
/proc/sys/fbg/
```

因此以下功能当前不可用：

- FrameGroup 和按帧划分的调度组。
- MFB / OFB 帧提示和 boost 请求。
- FrameBoost 的 per-CPU 调频与调度回调。
- Cluster boost 和 multi-RTG 相关路径。
- 异步 FrameBoost。

原厂 `OplusUIFirstManager` 中的 MFB/OFB native 调用和 OPPO performance HAL
对 `/proc/oplus_frame_boost/*` 的访问会缺少对应实现。该缺口不会阻止已经验证的
SchedAssist 核心、UX 状态设置和 Binder UX 传播，但意味着当前不能称为完整
ColorOS FrameBoost 调度栈。

公开上游源码中的 `vendor/oplus/kernel/cpu/sched/frame_boost/` 可以作为后续移植
起点。移植时需要选择与当前 ColorOS 17 用户态匹配的 FrameBoost V1、multi-RTG
或 FBG 实现，并保留原有 CONFIG 开关。

### 其他尚未提供的原厂接口

以下接口被原厂 HAL、native 库或 JNI 扩展访问，但当前模块尚未提供：

```text
/proc/oplus_scheduler/sched_assist/disable_setting
/proc/oplus_scheduler/sched_assist/sched_prop
/proc/oplus_scheduler/sched_assist/tpd_cmds
/proc/oplus_scheduler/sched_assist/tpd_id
/proc/oplus_scheduler/sched_assist/ddl_task
/proc/oplus_scheduler/sched_assist/audio/enable
/proc/oplus_scheduler/sched_assist/audio/status
```

对应缺口如下：

- `disable_setting` 被 OPPO performance HAL 和
  `libosensenativeproxy_client.so` 查询。
- `tpd_cmds`、`tpd_id` 被 OPPO performance HAL 的音高/线程优先级控制路径使用。
- `ddl_task` 由 `libSchedAssistExtImpl.so` 的 DDL 接口使用。
- `audio/enable` 和 `audio/status` 用于音频线程调度控制。
- `sched_prop` 被 OPPO performance HAL 查询。
- `libSchedAssistExtImpl.so` 还会探测 `/dev/sched_boost`，当前移植没有实现该设备。

这些接口缺失时，部分原厂 HAL 功能会打开失败、被跳过或降级。后续需要逐项实现，
不应只创建空 proc 节点返回成功，否则会掩盖真实的状态同步错误。

### OnePlus WALT 替换栈

当前启动仍使用原厂小米 `sched-walt.ko`，没有替换它。

`oplus_ux_walt` 与 `walt_compat.c` 是独立的实验移植项。目前仍有若干小米消费者
CRC 未与预编译模块完全匹配，因此没有作为默认内容加载。相关 ABI 和未完成状态
记录在：

```text
Sailboat_kernel_5.15/docs/OnePlus-WALT-兼容ABI-5.15.78.md
```

## 实测结果

### SchedAssist

- `sched_assist_enabled=1`。
- 没有 `failed to register_trace_android_rvh_*`。
- 没有 `profile_event_unregister lookup failed`。
- 3 秒采样：
  - `android_rvh_enqueue_task_handler` 25,779 次。
  - `android_rvh_wake_up_new_task_handler` 400 次。
- 新任务 UX 继承测试通过。
- 任务退出 notifier 命中 187 次。

### Binder strategy

- 不传参数加载后没有出现 `Binder vendor hooks disabled`。
- 界面操作测试中：
  - `alloc_oem_binder_struct` 12,916 次。
  - `transaction_received` 12,835 次。
  - `wait_for_work` 11,057 次。
  - `proc_transaction_finish` 7,829 次。
  - `set_priority` 7,749 次。
- 原厂线程共向 `proc_async_ux_flag_write` 写入 26 次，全部返回成功。

### 稳定性

最新版模块加载后连续运行超过 23 分钟，没有出现：

```text
BUG
Oops
kernel BUG
Unable to handle
Kernel panic
RVH registration failure
profile notifier lookup failure
```

测试结束后所有 kprobe 和 tracing 均已关闭，模块保持加载。

本机留档位于 `logs/`：

```text
logs/latest-schedassist-rvh-trace.log
logs/latest-schedassist-system-written.log
logs/latest-system-ux-writes.log
logs/latest-binder-trace.log
logs/latest-system-binder-writes.log
logs/latest-wake-inherit-result.txt
logs/dmesg-after-latest-v2.log
```

`logs/` 是本地测试证据，不纳入 Git。

## 当前构建产物

```text
boot-5.15.227-rvh-slots.img
SHA-256 1d36d724d43d4fbc816595fb873f355d13bbff622d58757dbca0072c9d058b8e

Image-5.15.227-rvh-slots
SHA-256 1c571a12c0546c2bf9367afbfac6b955e87bd483b86451a262a002c0f6515a73

oplus_bsp_sched_assist.ko
SHA-256 32fd504d1a1f376788b838bb7b1f2a07d5aa7c70a01e728692853e99bcd058fd

oplus_binder_strategy.ko
SHA-256 1894eafc7dda3540e5bc50f67e770045f803e3ad3f45b07e79e01c140a597f67
```

这些二进制当前被 Git 忽略。

## 加载顺序

每次重启后先加载 SchedAssist，再加载 Binder strategy：

```sh
insmod /data/local/tmp/ux-test-v2/oplus_bsp_sched_assist.ko
insmod /data/local/tmp/ux-test-v2/oplus_binder_strategy.ko
```

加载后不要对 SchedAssist 执行 `rmmod`。

## 后续工作

1. 选择与当前 ColorOS 用户态匹配的 FrameBoost 版本并移植完整实现。
2. 补齐 TPD、DDL、音频和性能 HAL 查询的缺失接口。
3. 对 OPPO performance HAL 的实时请求做逐项结果验证，确认没有静默降级。
4. 检查普通应用访问 `/proc/oplus_binder` 时的 SELinux 拒绝，只添加必要 allow。
5. 功能稳定后再把模块写入 vendor_boot 或正式加载脚本。
6. 若继续 OnePlus WALT 替换，先完成剩余消费者 CRC 和 ABI 验证。
