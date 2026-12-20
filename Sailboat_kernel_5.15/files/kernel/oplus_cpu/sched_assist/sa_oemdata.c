// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (C) 2022 Oplus. All rights reserved.
 */
#include <linux/slab.h>
#include <linux/sched/task.h>
#include <linux/minmax.h>
#include <linux/align.h>
#include <asm/cache.h>
#include <linux/topology.h>
#include <linux/vmalloc.h>
#include <linux/delay.h>
#include <linux/rcupdate.h>
#include <asm/barrier.h>
#include <uapi/linux/sched/types.h>
#include <kernel/sched/sched.h>
#include "sa_oemdata.h"
#include "sched_assist.h"
#include "sa_common.h"

#if IS_ENABLED(CONFIG_OPLUS_FEATURE_LOADBALANCE)
#include "sa_balance.h"
#endif

#include "sched_assist_locking.h"
struct kmem_cache *oplus_task_struct_cachep;
EXPORT_SYMBOL(oplus_task_struct_cachep);

static LIST_HEAD(oplus_ots_list);
static DEFINE_SPINLOCK(oplus_ots_lock);
static atomic_t oplus_ots_count = ATOMIC_INIT(0);

static inline struct oplus_task_struct *alloc_oplus_task_struct_node(int node)
{
	struct oplus_task_struct *ots;
	unsigned long flags;

	ots = kmem_cache_alloc(oplus_task_struct_cachep, GFP_ATOMIC);
	if (IS_ERR_OR_NULL(ots))
		return ots;

	spin_lock_irqsave(&oplus_ots_lock, flags);
	list_add_tail(&ots->ots_node, &oplus_ots_list);
	atomic_inc(&oplus_ots_count);
	spin_unlock_irqrestore(&oplus_ots_lock, flags);

	return ots;
}

static inline void free_oplus_task_struct(struct oplus_task_struct *ots)
{
	unsigned long flags;
	bool tracked = false;

	if (!ots)
		return;

	spin_lock_irqsave(&oplus_ots_lock, flags);
	if (!list_empty(&ots->ots_node)) {
		list_del_init(&ots->ots_node);
		atomic_dec(&oplus_ots_count);
		tracked = true;
	}
	spin_unlock_irqrestore(&oplus_ots_lock, flags);

	if (tracked)
		kmem_cache_free(oplus_task_struct_cachep, ots);
}

/* called from kernel_clone() to get node information for about to be created task */
static int oplus_tsk_fork_get_node(struct task_struct *tsk)
{
	return NUMA_NO_NODE;
}

void android_vh_dup_task_struct_handler(void *unused,
		struct task_struct *tsk, struct task_struct *orig)
{
	int node;
	struct oplus_task_struct *ots = NULL;

	if (!tsk || !orig)
		return;
	/* The required space has been allocated */
	if (!IS_ERR_OR_NULL((void *)tsk->android_oem_data1[OTS_IDX]))
		return;

	node = oplus_tsk_fork_get_node(orig);
	ots = alloc_oplus_task_struct_node(node);
	if (IS_ERR_OR_NULL(ots)) {
		ux_err("failed %s oplus_task_struc common:%s, pid:%d, tgid=%d\n", __func__, tsk->comm, tsk->pid, tsk->tgid);
		return;
	}

	ots->task = tsk;
#if IS_ENABLED(CONFIG_ARM64_AMU_EXTN) && IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
	ots->uid_struct = NULL;
#endif
	smp_mb();

	WRITE_ONCE(tsk->android_oem_data1[OTS_IDX], (u64) ots);
}

void android_vh_free_task_handler(void *unused, struct task_struct *tsk)
{
	struct oplus_task_struct *ots = NULL;

	if (!tsk)
		return;

	ots = (struct oplus_task_struct *) READ_ONCE(tsk->android_oem_data1[OTS_IDX]);
	if (IS_ERR_OR_NULL(ots))
		return;

#if IS_ENABLED(CONFIG_OPLUS_FEATURE_LOADBALANCE)
	/*
	 * NOTE:
	 * When the task is destroyed, the task needs to be removed from the
	 * rt_boost linked list, otherwise it may cause a crash due to access
	 * to an illegal address.
	 */
	remove_rt_boost_task(tsk);
#endif

	WRITE_ONCE(tsk->android_oem_data1[OTS_IDX], 0);
	barrier();

#ifdef CONFIG_LOCKING_PROTECT
	list_del_init(&ots->locking_entry);
#endif
	RB_CLEAR_NODE(&ots->ux_entry);
	RB_CLEAR_NODE(&ots->exec_time_node);
	list_del_init(&ots->fbg_list);
	ots->task = NULL;
#if IS_ENABLED(CONFIG_ARM64_AMU_EXTN) && IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
	ots->uid_struct = NULL;
#endif
	smp_mb();

	free_oplus_task_struct(ots);
}

static int register_oemdata_hooks(void)
{
	int ret;

	ret = register_trace_android_vh_dup_task_struct(
			android_vh_dup_task_struct_handler, NULL);
	if (ret) {
		ux_err("failed to register_trace_android_vh_dup_task_struct, ret=%d\n",
		       ret);
		return ret;
	}

	ret = register_trace_android_vh_free_task(android_vh_free_task_handler,
						 NULL);
	if (ret) {
		ux_err("failed to register_trace_android_vh_free_task, ret=%d\n",
		       ret);
		unregister_trace_android_vh_dup_task_struct(
				android_vh_dup_task_struct_handler, NULL);
	}

	return ret;
}

/*
 * NOTE:
 * Initialize the oplus_task_struct here.
 */
static void init_oplus_task_struct(void *ptr)
{
	struct oplus_task_struct *ots = ptr;

	memset(ots, 0, sizeof(struct oplus_task_struct));

	RB_CLEAR_NODE(&ots->ux_entry);
	RB_CLEAR_NODE(&ots->exec_time_node);
	INIT_LIST_HEAD(&ots->ots_node);
	INIT_LIST_HEAD(&ots->fbg_list);

	atomic64_set(&ots->inherit_ux, 0);
	ots->ux_priority = -1;
	ots->ux_nice = -1;
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG)
	ots->abnormal_flag = 0;
#endif
#ifdef CONFIG_OPLUS_FEATURE_SCHED_SPREAD
	ots->lb_state = 0;
	ots->ld_flag = 0;
#endif
	ots->target_process = -1;
	ots->update_running_start_time = false;
#if IS_ENABLED(CONFIG_OPLUS_LOCKING_STRATEGY)
	memset(&ots->lkinfo, 0, sizeof(struct locking_info));
#endif
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
	ots->block_start_time = 0;
#endif
#ifdef CONFIG_LOCKING_PROTECT
	INIT_LIST_HEAD(&ots->locking_entry);
	ots->locking_start_time = 0;
	ots->locking_depth = 0;
#endif
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_LOADBALANCE)
	/* for loadbalance */
	plist_node_init(&ots->rtb, MAX_IM_FLAG_PRIO);
#endif

#if IS_ENABLED(CONFIG_ARM64_AMU_EXTN) && IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
	ots->amu_cycle = 0;
	ots->amu_instruct = 0;
#endif

#if IS_ENABLED(CONFIG_OPLUS_FEATURE_PIPELINE)
	atomic_set(&ots->pipeline_cpu, -1);
#endif
	raw_spin_lock_init(&ots->fbg_list_entry_lock);
	ots->preferred_cluster_id = -1;
	ots->fbg_depth = -1;
}

static void alloc_ots_mem_for_all_threads(void)
{
	struct task_struct *p, *g;
	u32 iter_cpu;

	read_lock(&tasklist_lock);

	for_each_process_thread(g, p) {
		struct oplus_task_struct *ots = NULL;

		ots = (struct oplus_task_struct *) READ_ONCE(p->android_oem_data1[OTS_IDX]);
		if (IS_ERR_OR_NULL(ots)) {
			ots = alloc_oplus_task_struct_node(oplus_tsk_fork_get_node(p));

			if (!IS_ERR_OR_NULL(ots)) {
				ots->task = p;
#if IS_ENABLED(CONFIG_ARM64_AMU_EXTN) && IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
				ots->uid_struct = NULL;
#endif
				smp_mb();

				WRITE_ONCE(p->android_oem_data1[OTS_IDX], (u64) ots);
			}
		}
	}
	for_each_possible_cpu(iter_cpu) {
		struct oplus_task_struct *ots = NULL;

		p = cpu_rq(iter_cpu)->idle;
		ots = (struct oplus_task_struct *) READ_ONCE(p->android_oem_data1[OTS_IDX]);
		if (IS_ERR_OR_NULL(ots)) {
			ots = alloc_oplus_task_struct_node(oplus_tsk_fork_get_node(p));
			if (!IS_ERR_OR_NULL(ots)) {
				ots->task = p;
#if IS_ENABLED(CONFIG_ARM64_AMU_EXTN) && IS_ENABLED(CONFIG_OPLUS_FEATURE_CPU_JANKINFO)
				ots->uid_struct = NULL;
#endif
				smp_mb();

				WRITE_ONCE(p->android_oem_data1[OTS_IDX], (u64) ots);
			}
		}
	}
	read_unlock(&tasklist_lock);
}

int sa_oemdata_init(void)
{
	int ret;

	oplus_task_struct_cachep = kmem_cache_create("oplus_task_struct",
			sizeof(struct oplus_task_struct), 0,
			SLAB_PANIC|SLAB_ACCOUNT, init_oplus_task_struct);

	if (!oplus_task_struct_cachep)
		return -ENOMEM;

	alloc_ots_mem_for_all_threads();

	ret = register_oemdata_hooks();
	if (ret) {
		kmem_cache_destroy(oplus_task_struct_cachep);
		oplus_task_struct_cachep = NULL;
		return ret;
	}

	return 0;
}

static void free_ots_for_task(struct task_struct *p)
{
	struct oplus_task_struct *ots;

	ots = (struct oplus_task_struct *)READ_ONCE(p->android_oem_data1[OTS_IDX]);
	if (IS_ERR_OR_NULL(ots) || READ_ONCE(ots->task) != p)
		return;

	WRITE_ONCE(p->android_oem_data1[OTS_IDX], 0);
	WRITE_ONCE(ots->task, NULL);
	free_oplus_task_struct(ots);
}

static void free_ots_mem_for_all_threads(void)
{
	struct task_struct *p, *g;
	u32 cpu;

	read_lock(&tasklist_lock);
	for_each_process_thread(g, p)
		free_ots_for_task(p);
	read_unlock(&tasklist_lock);

	for_each_possible_cpu(cpu) {
		p = cpu_rq(cpu)->idle;
		if (p)
			free_ots_for_task(p);
	}
}

static void free_remaining_ots(void)
{
	LIST_HEAD(remaining);
	struct oplus_task_struct *ots, *tmp;
	unsigned long flags;

	spin_lock_irqsave(&oplus_ots_lock, flags);
	list_splice_init(&oplus_ots_list, &remaining);
	spin_unlock_irqrestore(&oplus_ots_lock, flags);

	list_for_each_entry_safe(ots, tmp, &remaining, ots_node) {
		list_del_init(&ots->ots_node);
		ots->task = NULL;
		atomic_dec(&oplus_ots_count);
		kmem_cache_free(oplus_task_struct_cachep, ots);
	}
}

void sa_oemdata_deinit(void)
{
	int retry;

	if (!oplus_task_struct_cachep)
		return;

	/* Stop new OTS allocations first; keep the free hook until copied tasks exit. */
	unregister_trace_android_vh_dup_task_struct(
			android_vh_dup_task_struct_handler, NULL);
	synchronize_rcu();

	for (retry = 0; retry < 500; retry++) {
		free_ots_mem_for_all_threads();
		if (!atomic_read(&oplus_ots_count))
			break;
		msleep(10);
	}

	unregister_trace_android_vh_free_task(android_vh_free_task_handler,
						NULL);
	synchronize_rcu();
	free_ots_mem_for_all_threads();
	if (atomic_read(&oplus_ots_count)) {
		pr_warn("releasing %d remaining oplus task objects\n",
			atomic_read(&oplus_ots_count));
		free_remaining_ots();
	}
	kmem_cache_destroy(oplus_task_struct_cachep);
	oplus_task_struct_cachep = NULL;
}

