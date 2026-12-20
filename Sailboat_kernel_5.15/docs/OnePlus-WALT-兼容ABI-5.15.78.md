# Xiaomi `sched-walt.ko` 5.15.78 兼容 ABI

分析对象来自当前 vermeer 设备的 `vendor_boot_b.img`，路径为
`lib/modules/sched-walt.ko`。原文件 SHA-256：

```text
0cc9ad94f5cfafdd428500f2aa45a7b90ea878dcb0049720fcd6473b0bd67aa2
```

模块元数据：

```text
name=sched_walt
vermagic=5.15.78 SMP preempt mod_unload modversions aarch64
scmversion=gff1f59f40528
```

## 分析方法

使用 REA 7.0.0 和 Ghidra 12.2 在 Linux 环境分析原始 AArch64 ELF。
REA 的 `decompile-all` 从 1303 个函数中写出 1092 个伪代码，跳过
211 个外部函数，失败 0 个。分析未执行、未修改原模块。

同时从原始模块的 ELF 符号表中读取 `__ksymtab`、函数地址、大小和
GPL 属性，从 `migt.ko`、`msm_performance.ko`、`qcom_lpm.ko`、
`thermal_pause.ko` 的 `__versions` 中读取消费者期待的反向符号 CRC。

## 被实际模块消费的接口

CRC 是消费者 `__versions` 中要求的 32 位值。新导出函数只有生成相同
CRC，预编译消费者才可通过 `CONFIG_MODVERSIONS` 校验。

| 导出符号 | CRC | 消费者 | REA 恢复的调用 ABI |
|---|---:|---|---|
| `cluster_head` | `0xfb078433` | `migt` | 16 字节 `struct list_head`，GPL 导出 |
| `core_ctl_set_boost` | `0xba4235f0` | `migt` | `int (bool boost)` |
| `cpu_is_waiting_on_io` | `0x54d2a84e` | `migt` | `int (struct rq *rq)`，读取 `rq` 的 IO wait 状态 |
| `get_scale_exec_time` | `0x106a615a` | `migt` | `u64 (u64 delta, int cpu)`，乘目标 CPU 的 `task_exec_scale` 后右移 10 位 |
| `is_new_task` | `0xe60545eb` | `migt` | `bool (struct task_struct *p)`，判断任务活跃时间是否小于 100 ms |
| `register_mi_update_fravg` | `0xdbe91f5a` | `migt` | `void (mi_update_fravg_hooks)` |
| `unregister_mi_update_fravg` | `0x35aa085b` | `migt` | `void (void)` |
| `register_walt_update_hooks` | `0x04069f92` | `migt` | `void (walt_window_update_f)` |
| `unregister_walt_update_hooks` | `0xa89d8d0f` | `migt` | `void (void)` |
| `register_oem_freq_hook` | `0x7a61514b` | `migt` | `void (oem_freq_f)`，空指针不替换已注册回调 |
| `unregister_oem_freq_hook` | `0x6072124f` | `migt` | `void (void)` |
| `walt_sched_clock` | `0x65f45b13` | `migt` | `u64 (void)`，暂停期间返回缓存的 `sched_clock_last` |
| `walt_update_task_ravg` | `0x7840e5d0` | `migt` | `void (task, rq, event, wallclock, irqtime)` |
| `waltgov_cb_data` | `0x275cc034` | `migt` | 每 CPU 的 `struct waltgov_cb *`，GPL 导出 |
| `core_ctl_notifier_register` | `0x68d6b22e` | `msm_performance` | `void (struct notifier_block *nb)` |
| `core_ctl_notifier_unregister` | `0xbfa9e450` | `msm_performance` | `void (struct notifier_block *nb)` |
| `sched_lpm_disallowed_time` | `0x1eba8f5f` | `qcom_lpm` | `int (int cpu, u64 *timeout)` |
| `walt_pause_cpus` | `0x9b0d45d8` | `thermal_pause` | `int (struct cpumask *cpus, enum pause_reason reason)` |
| `walt_resume_cpus` | `0x74003fdd` | `thermal_pause` | `int (struct cpumask *cpus, enum pause_reason reason)` |

## 回调 ABI

REA 在原模块内部找到以下真实间接调用。

### MI 帧负载回调

```c
typedef void (*mi_update_fravg_hooks)(
	struct task_struct *p,
	struct rq *rq,
	u32 fstat,
	u64 wallclock,
	u64 irqtime,
	int event);
```

`walt_update_task_ravg()` 在更新任务窗口统计时调用该回调。第六个参数
与原函数的 `event` 一致，前五个参数是当前任务、rq、帧状态、墙钟时间和
IRQ 时间。

### WALT 窗口更新回调

```c
typedef unsigned int (*walt_window_update_f)(int cpu);
```

该回调在窗口更新期间按 CPU 调用。返回非零时，原模块继续走该 CPU 的
WALT governor 更新路径。

### OEM 调频回调

REA 显示原模块以九个参数调用 `oem_set_freq_hook`：

```c
typedef void (*oem_freq_f)(
	void *unused,
	unsigned long util,
	unsigned int max_freq,
	unsigned int max,
	unsigned long *next_freq,
	struct cpufreq_policy *policy,
	bool *need_freq_update,
	unsigned int adaptive_low_freq,
	unsigned int adaptive_high_freq);
```

调用发生在 `get_next_freq()` 算出初始目标频率之后、调用
`cpufreq_driver_resolve_freq()` 之前。回调可修改 `*next_freq` 和
`*need_freq_update`。

### WALT governor 回调对象

`waltgov_cb_data` 是 per-CPU 指针，指向的对象首字段是回调函数指针。
原模块按以下形式调用：

```c
callback(callback_object, time, flags);
```

其中 `time` 来自 WALT 时钟，`flags` 是窗口和拓扑状态位集合。

## 原模块的其他导出

原模块还导出五个当前没有外部 `.ko` 直接引用的接口：

```text
cpufreq_walt_get_adaptive_freq
cpufreq_walt_reset_adaptive_freq
cpufreq_walt_set_adaptive_freq
sched_get_nr_running_avg
set_task_boost
```

REA 恢复的原型与 OnePlus 5.15 WALT 基本一致：

```c
int cpufreq_walt_set_adaptive_freq(
	unsigned int cpu, unsigned int adaptive_low_freq,
	unsigned int adaptive_high_freq);
int cpufreq_walt_get_adaptive_freq(
	unsigned int cpu, unsigned int *adaptive_low_freq,
	unsigned int *adaptive_high_freq);
int cpufreq_walt_reset_adaptive_freq(unsigned int cpu);
struct sched_avg_stats *sched_get_nr_running_avg(void);
int set_task_boost(int boost, u64 period_ms);
```

## 对 OnePlus WALT 的兼容修改点

1. 将 OnePlus WALT 中尚未导出的
   `is_new_task()`、`cpu_is_waiting_on_io()`、
   `walt_update_task_ravg()` 改为 GPL 导出。
2. 新增 `get_scale_exec_time(delta, cpu)` 外部适配器，读取目标 CPU
   的 OnePlus WALT rq 缩放系数。
3. 保留 `walt_pause_cpus`、`walt_resume_cpus` 的双参数导出 ABI。
   `thermal_pause` 反汇编中用 `x0` 传 `cpumask`、`w1=2` 传原因。
4. 实现 MI、窗口更新和 OEM 调频三个回调注册槽，在 OnePlus WALT
   对应算法位置调用。
5. 导出 `cluster_head` 与每 CPU 的 `waltgov_cb_data`。这与 OnePlus
   自身的 per-CPU governor 数据结构分开，避免两个结构共址。
6. 用相同的内核头文件、配置和 AArch64 编译器生成模块。当前实验产物中
   `walt_update_task_ravg`、`register_mi_update_fravg`、
   `register_oem_freq_hook`、`get_scale_exec_time`、`is_new_task` 和
   `cpu_is_waiting_on_io` 的 CRC 仍未全部匹配，不能视为最终替换版。

## REA 证据

完整函数伪代码在：

```text
D:\code\ABK\tmp\rea-sched-walt-all\
```

函数索引和运行统计在：

```text
D:\code\ABK\tmp\rea-sched-walt-all\decompile-index.json
D:\code\ABK\tmp\rea-evidence\all-functions.json
```

主要 REA Evidence ID：

```text
ev_ddec483e48ee6cd7040d69ea991d2f45a924d3eb17841b8eea296af90cd6305b
```
