# RVH 槽位与 K70 vendor 占用审计

## 结论

- ACK `android13-5.15` 5.15.227 基线在 `kernel/tracepoint.c` 中定义
  `ANDROID_RVH_NR_PROBES_MAX 2`；`rvh_func_add()` 在槽满时返回 `-EBUSY`，
  属于注册失败而不是覆盖，且限制只作用于 `android_rvh_*`（受限 hook）。
- 对 Redmi K70 HyperOS 3.0.307（内核 5.15.78）解包中的 626 个 `.ko`
  （vendor_boot 331 + vendor_dlkm 293 + system_dlkm 2）做 ELF 符号扫描：
  7 个模块导入了 `android_rvh_probe_register`，vendor 一共触碰 56 个
  `android_rvh_*` hook。
- 把这份 vendor 占用与我们的 payload（SchedAssist 20、FrameBoost 8、WALT 50）
  合并后，两种运行场景的最大 RVH 占用都是 2：
  - 场景 A：用我们的 `sched-walt.ko` 替换 vendor 的 `sched-walt.ko`，
    64 个 RVH hook，最大 2，超限 0；
  - 场景 B：保留 vendor `sched-walt.ko`，不加载我们的 WALT，
    59 个 RVH hook，最大 2，超限 0。
- 因此 **在 K70 这套基线上，`ANDROID_RVH_NR_PROBES_MAX` 从 2 扩到 3
  不是占用所必需的**；它来自 OnePlus/197 基线（197 的
  `android_rvh_wake_up_new_task` 有 3 个原生消费者，见下文对照）。
- 但与手机当前状态对齐后，建议**保留 2→3**：手机 `/proc/version` 的版本串
  `5.15.227-android13-8-gcb2c70971551 ... Sun Dec 01 08:10:00 UTC 2024`
  与 ABK run 50582133912 的输出逐字一致，而该 run 的构建模块里包含旧的
  `abk_rvh_slots`（1 个补丁步骤 = tracepoint 2→3）。如果手机刷的是这个 run
  的 boot，当前内核已经是 3 槽；保留补丁可保持与当前内核一致，删掉则只是
  回到 2 槽（按本审计仍然是够用的）。版本串本身不能证明补丁内容
  （补丁不改 localversion），但 run 日志与用户提供的链接吻合。
- 数据边界：这份 vendor 数据来自 `K70 3.0.307` 的 5.15.78 解包，手机当前是
  ColorOS 17 / 5.15.227。`/proc/modules` 的模块集合与依赖一致，但 227 的
  vendor `.ko` 本体尚未拉取复扫，删除扩容补丁前必须先做这一步。

## 限制机制

- `DECLARE_RESTRICTED_HOOK(android_rvh_*)` → `register_trace_android_rvh_*()` →
  `android_rvh_probe_register()` → `rvh_func_add()`，每个 hook 最多保存
  `ANDROID_RVH_NR_PROBES_MAX` 个回调。
- `DECLARE_HOOK(android_vh_*)` → 普通 tracepoint（`tracepoint_probe_register`），
  没有槽位上限。
- SchedAssist 的 `REGISTER_TRACE_RVH` 检查注册返回值并在失败时中止初始化；
  WALT 忽略 `register_trace_*` 的返回值，槽满时该 hook 会静默缺失。

## K70 vendor 的 RVH 注册者（5.15.78 解包）

| 模块 | RVH hook |
|---|---|
| `metis.ko` | `android_rvh_check_preempt_tick`、`android_rvh_cpuset_fork`、`android_rvh_dequeue_entity`、`android_rvh_enqueue_entity`、`android_rvh_enqueue_task`、`android_rvh_set_cpus_allowed_comm` |
| `sched-walt.ko` | 40 个 `android_rvh_*`（含 `schedule`、`wake_up_new_task`、`try_to_wake_up`、`flush_task`、`new_task_stats`、`can_migrate_task`、`cpu_cgroup_online`、`after_enqueue_task`、`after_dequeue_task` 等） |
| `migt.ko` | `android_rvh_cpufreq_transition` |
| `mem-hooks.ko` | `set_balance_anon_file_reclaim`、`set_gfp_zone_flags`、`set_readahead_gfp_mask`、`set_skip_swapcache_flags` |
| `qcom_cpu_vendor_hooks.ko` | `do_ptrauth_fault`、`do_undefinstr` |
| `qcom_iommu_util.ko` | `iommu_setup_dma_ops` |
| `snd-usb-audio-qmi.ko` | `audio_usb_offload_disconnect` |

我们的 WALT 注册 45 个 `android_rvh_*`：与 vendor `sched-walt.ko` 相同的
40 个，加上 vendor 没有的 5 个（`irqs_disable`、`irqs_enable`、
`preempt_disable`、`preempt_enable`、`schedule_bug`），这 5 个没有其他
vendor 消费者。

## 合并占用达到 2 的 RVH hook

| hook | 场景 A：我们的 WALT 替换 vendor WALT | 场景 B：保留 vendor WALT，不加载我们的 WALT |
|---|---|---|
| `android_rvh_can_migrate_task` | SchedAssist + WALT | SchedAssist + `sched-walt.ko` |
| `android_rvh_check_preempt_tick` | SchedAssist + `metis.ko` | SchedAssist + `metis.ko` |
| `android_rvh_cpu_cgroup_online` | SchedAssist + WALT | SchedAssist + `sched-walt.ko` |
| `android_rvh_dequeue_entity` | SchedAssist + `metis.ko` | SchedAssist + `metis.ko` |
| `android_rvh_enqueue_entity` | SchedAssist + `metis.ko` | SchedAssist + `metis.ko` |
| `android_rvh_enqueue_task` | SchedAssist + `metis.ko` | SchedAssist + `metis.ko` |
| `android_rvh_flush_task` | FrameBoost + WALT | FrameBoost + `sched-walt.ko` |
| `android_rvh_new_task_stats` | FrameBoost + WALT | FrameBoost + `sched-walt.ko` |
| `android_rvh_schedule` | SchedAssist + WALT | SchedAssist + `sched-walt.ko` |
| `android_rvh_set_cpus_allowed_comm` | SchedAssist + `metis.ko` | SchedAssist + `metis.ko` |
| `android_rvh_try_to_wake_up` | FrameBoost + WALT | FrameBoost + `sched-walt.ko` |
| `android_rvh_wake_up_new_task` | SchedAssist + WALT | SchedAssist + `sched-walt.ko` |

其余 RVH hook 占用为 1。`android_vh_*` 不在上表：例如
`android_vh_binder_restore_priority` 合并后是 FrameBoost + WALT + `metis.ko`
三个消费者，但它走普通 tracepoint，不受 RVH 槽位限制。

## 2→3 扩容的来源：OnePlus 12（197）对照

用同一个扫描器扫 `F:/镜像解包/一加12` 的 836 个 vendor 模块（vendor_boot +
vendor_dlkm，14 个 RVH 注册者）：

- `android_rvh_wake_up_new_task` 有 3 个原生消费者：
  `oplus_bsp_qos_sched.ko`、`oplus_bsp_sched_assist.ko`、`sched-walt.ko`。
  2 槽内核装不下这 3 个回调，这是当初 2→3 扩容的合理来源。
- `android_rvh_enqueue_task` 只有 `oplus_bsp_sched_assist.ko` 一个原生消费者。
- 一加12 解包里没有 `metis.ko`。

`d5f8f4e` 的 README 把扩容理由写成 `android_rvh_enqueue_task` 与
`android_rvh_wake_up_new_task` 各有 metis + vendor WALT + SchedAssist 三个
消费者；逐符号核对后这个例子并不准确（3 消费者的是 OnePlus 的
`oplus_bsp_qos_sched.ko`，不是 metis，而且只有 `wake_up_new_task` 这一个）。

另外，我们 WALT 里函数名虽然叫 `android_rvh_enqueue_task`，实际注册点是
`register_trace_android_rvh_after_enqueue_task`（另一个函数注册
`after_dequeue_task`），并不占用 `android_rvh_enqueue_task`。K70 的
`metis.ko` 只注册 `android_rvh_enqueue_task`，不注册
`android_rvh_wake_up_new_task`。所以 K70 上这两个 hook 的实际占用分别是
SchedAssist + metis（2）和 SchedAssist + sched-walt（2）。

> 注意：不要把“我们的 payload + 一加12 原厂模块”直接合并来算。一加12 原厂
> 已经加载了 `oplus_bsp_sched_assist.ko`、`oplus_bsp_frame_boost.ko` 等，
> 与我们的 SA/FB 叠加时会到 3～4 个（见 `research/op12-197-occupancy-scenarioA.txt`），
> 那是两套 OPlus 调度同场，不是 K70 的情况。

## 复现命令

```powershell
python tools/vendor_hook_owners.py `
  "F:/镜像解包/K70 3.0.307/vendor_boot/ramdisk/lib/modules" `
  "F:/镜像解包/K70 3.0.307/vendor_dlkm/lib/modules" `
  "F:/镜像解包/K70 3.0.307/system_dlkm/lib/modules" `
  --out research/k70-3.0.307-vendor-hooks.json

# 场景 A
python tools/hook_census.py --vendor-hooks research/k70-3.0.307-vendor-hooks.json `
  --exclude-vendor-module sched-walt.ko

# 场景 B
python tools/hook_census.py --vendor-hooks research/k70-3.0.307-vendor-hooks.json `
  --skip-component WALT
```

工具在存在超限 RVH hook 时退出码为 1；上面的场景 A/B 均为 0。
测试夹具 `tests/data/k70-3.0.307-rvh-hooks.json` 保存了这 56 个 RVH hook
的 vendor 归属，`tests/test_hook_census.py` 锁定最大占用为 2。

## 还差什么

- 手机连上 ADB 后，从 `/vendor/lib/modules/` 拉取当前 5.15.227 的
  `sched-walt.ko`、`metis.ko`、`migt.ko`、`mi_schedule.ko` 以及
  `modules.dep`/`modules.load`，用同一工具复扫，替换 5.15.78 的解包数据。
- 同一模块是否对同一 RVH hook 重复注册（会占 2 个槽）目前只按“模块级去重”
  统计；真机复扫时如发现某 hook 仅两个模块却注册失败，再用
  `android_rvh_probe_register` 调用点反汇编确认。
- 保留 3 槽只多一个数组项，不改变回调行为；手机当前内核（若为 run
  50582133912 的 boot）已经是 3 槽。若后续真机复扫发现占用到 3，更应保留。
- 若最终决定删除 2→3 扩容，需要同步改
  `scripts/patch_tracepoint.py`、`patchpack.json`、测试与文档，并重新构建
  boot 才能生效（只删模块侧 patch 不会改变已经刷入的 3 槽内核）。
