# SchedAssist OEM data 冲突与槽位迁移

## 结论

- 目标 5.15.227 的 `task_struct->android_oem_data1` 是 6 个 `u64` 槽，反汇编基线
  偏移为 `0xd40`。
- K70 的 `mi_schedule.ko` 明确占用槽 0 和 1：槽 0 保存魔数
  `0xabcdabcdacbdadbc`，槽 1 保存 `mi_task_struct` 指针。
- OnePlus 源码用 `OTS_IDX=0` 保存 `struct oplus_task_struct *`，与
  `mi_schedule` 是数据 ABI 硬冲突，不是 hook 数量问题。
- 已将 `OTS_IDX` 迁到槽 5（`task+0xd68`）。扫描 K70 3.0.307 的 626 个
  vendor KO 后，只有 `mi_schedule.ko` 按调度任务语义访问槽 0/1；其他模块对槽 5
  的命中位于相机、显示、网络等无关结构体偏移，没有发现调度模块使用槽 5。
- `struct rq->android_oem_data1` 有 16 个槽，基线偏移 `0x1110`。没有发现
  `mi_schedule`、`metis`、`migt` 或 `sched-walt` 直接占用槽 0，因此暂保持
  `ORQ_IDX=0`，不作无证据修改。

## Panic 证据

`/data/vendor/diag/last_kmsg` 显示：

```text
pc : dequeue_ux_thread+0x48/0x2a0 [oplus_bsp_sched_assist]
Unable to handle kernel paging request at virtual address abcdabcdacbdae14
dequeue_ux_thread
android_rvh_dequeue_task_handler
dequeue_task
__schedule
nocb_gp_wait
rcu_nocb_gp_kthread
Kernel panic - not syncing: Oops: Fatal exception
```

反汇编中 `dequeue_ux_thread+0x48` 是从任务槽取得对象后写
`enqueue_time`，写入地址为对象地址加 `0x58`。原 `OTS_IDX=0` 把
`mi_schedule` 的魔数当成指针，因此：

```text
0xabcdabcdacbdadbc + 0x58 = 0xabcdabcdacbdae14
```

`IS_ERR_OR_NULL()` 只筛选 `ERR_PTR` 和 NULL，不会拒绝这个厂商魔数。
`mi_schedule` 的 `get_mi_task_struct()` 反汇编同时明确比较槽 0 的上述魔数并读取槽 1
指针，因此该冲突不是推测。

## 修改

`files/kernel/oplus_cpu/sched/sched_assist/sa_common.h`：

```c
#define OTS_IDX 5
#define ORQ_IDX 0
```

重新编译后的 `dequeue_ux_thread` 已确认从 `task+0xd68` 读取，不再访问
`mi_schedule` 的 `task+0xd40`。`tests/test_oem_data_slots.py` 锁定任务槽不得为
0/1 且必须位于 6 槽数组内，当前为 5。

## 验证边界

- 本地 227 准备树曾用测试专用的 4 个 CRC 覆盖值绕过模组加载检查；这些值来自同
  GKI 基线的一加原厂 SchedAssist KO，只用于暴露运行时冲突，不属于生产修复。
- 在槽 0 的测试加载中，模块完成初始化并进入调度回调后发生了上述 panic。
- 槽 5 版本已经完成模块编译、反汇编核对和静态门禁，但设备随后离线，尚未再次
  `insmod`；不能宣称实机稳定。
- 生产产物必须由远程 ABK 的同一次 5.15.227 内核构建生成 CRCs，不能提交测试
  CRC 表或强制加载。
- 本次扫描覆盖 K70 3.0.307 固件 KO，并通过实机 panic 证明了槽 0/1 占用。后续
  仍需复核当前 227 启动镜像中的 vendor 模块以及 `rq` 动态索引访问。
