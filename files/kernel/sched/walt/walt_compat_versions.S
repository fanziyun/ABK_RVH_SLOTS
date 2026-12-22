/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Imported K70 vermeer provider CRCs from the stock 5.15 sched-walt.ko.
 * These symbols live in the vendor metis/mi_schedule modules and are not
 * present in the GKI Module.symvers used by ABK.
 */

	.section __versions, "a", %progbits
	.balign 8

	.macro MODVERSION crc, name
	.quad \crc
	.asciz "\name"
	.zero 64 - (. - 1b)
	.endm

1:	MODVERSION 0xff15e722, metis_update_top_task_info
1:	MODVERSION 0xb45e2b21, mi_check_preempt_wakeup_hook
1:	MODVERSION 0x7499b7a4, mi_dequeue_task_fair_func
1:	MODVERSION 0x5bc40358, mi_enqueue_task_fair_func
1:	MODVERSION 0x9591197c, mi_pick_next_task_fair_hook
1:	MODVERSION 0xbe7f0b34, mi_schedule_hook
1:	MODVERSION 0x2f4acbec, mi_scheduler_tick_hook
1:	MODVERSION 0x7b11a261, mi_select_task_rq_fair
1:	MODVERSION 0xd7dc3e37, mi_task_fork
1:	MODVERSION 0xe584ab17, mi_try_to_wake_up_func
1:	MODVERSION 0x4bacc51d, mi_walt_get_indicies_func
1:	MODVERSION 0xcf6853cf, oem_rvh_try_to_wake_up_success
1:	MODVERSION 0x3e75f6ff, oem_should_update_freq
1:	MODVERSION 0x868c569a, pkg_enable
1:	MODVERSION 0xb6dda057, qcom_cpufreq_get_cpu_cycle_counter
1:	MODVERSION 0x8bf57657, update_pkg_load
1:	MODVERSION 0xf2408274, wake_render_func
1:	MODVERSION 0x943adc49, walt_mi_irq_task_rq_balance_hook
1:	MODVERSION 0x120d6a5e, register_corectl_boost_hook
1:	MODVERSION 0xc7c1f498, get_cpu_util_without
