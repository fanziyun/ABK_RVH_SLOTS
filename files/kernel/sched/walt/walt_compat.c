// SPDX-License-Identifier: GPL-2.0-only
/* Preserve Xiaomi consumer ABI around the vermeer WALT backend. */

#include <linux/cpufreq.h>
#include <linux/export.h>
#include <linux/percpu.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/types.h>

#include "walt.h"
#include "walt_compat.h"

static walt_window_update_f walt_window_update_hook;

typedef void (*mi_task_fair_hook_f)(struct rq *rq, struct task_struct *p);
typedef void (*mi_try_wake_hook_f)(void *unused, struct task_struct *p);
typedef void (*mi_wake_render_f)(struct task_struct *p, bool *need_idle);
typedef void (*mi_get_indices_f)(struct task_struct *p, int *order_index,
				 int *end_index, int num_clusters,
				 bool *check_return);

extern mi_task_fair_hook_f mi_enqueue_task_fair_func[2] __weak;
extern mi_task_fair_hook_f mi_dequeue_task_fair_func[2] __weak;
extern mi_try_wake_hook_f mi_try_to_wake_up_func[2] __weak;
extern mi_wake_render_f wake_render_func[2] __weak;
extern mi_get_indices_f mi_walt_get_indicies_func[2] __weak;
extern void metis_update_top_task_info(struct task_struct *p, struct rq *rq,
				       bool flag, u64 wallclock,
				       u64 mark_start) __weak;
extern bool pkg_enable(void) __weak;
extern void update_pkg_load(struct task_struct *p, int cpu, int flag,
			    u64 wallclock, u64 delta) __weak;
extern void mi_task_fork(void *unused, struct task_struct *p) __weak;
extern void mi_select_task_rq_fair(struct task_struct *p, int prev_cpu,
				   int sd_flag, int wake_flags,
				   int *target_cpu) __weak;
extern bool walt_mi_irq_task_rq_balance_hook(struct task_struct *p,
					     int cpu) __weak;
extern void mi_check_preempt_wakeup_hook(
	void *unused, struct rq *rq, struct task_struct *p, bool *preempt,
	bool *nopreempt, int wake_flags, struct sched_entity *se,
	struct sched_entity *pse, int next_buddy_marked,
	unsigned int granularity, bool *metis_preempt) __weak;
extern void mi_pick_next_task_fair_hook(
	void *unused, struct rq *rq, struct task_struct **p,
	struct sched_entity **se, bool *repick, bool simple,
	struct task_struct *prev) __weak;
extern void mi_schedule_hook(struct task_struct *prev,
			     struct task_struct *next, struct rq *rq) __weak;
extern void mi_scheduler_tick_hook(struct rq *rq) __weak;
extern bool oem_rvh_try_to_wake_up_success(struct task_struct *p) __weak;
extern bool oem_should_update_freq(struct cpufreq_policy *policy,
				   u64 time) __weak;

static void run_task_fair_hooks(mi_task_fair_hook_f *hooks, struct rq *rq,
				struct task_struct *p)
{
	mi_task_fair_hook_f hook;
	int slot;

	if (!hooks)
		return;

	for (slot = 0; slot < 2; slot++) {
		hook = READ_ONCE(hooks[slot]);
		if (hook)
			hook(rq, p);
	}
}

void walt_compat_metis_enqueue_task_fair(struct rq *rq, struct task_struct *p)
{
	run_task_fair_hooks(mi_enqueue_task_fair_func, rq, p);
}

void walt_compat_metis_dequeue_task_fair(struct rq *rq, struct task_struct *p)
{
	run_task_fair_hooks(mi_dequeue_task_fair_func, rq, p);
}

void walt_compat_metis_try_to_wake_up(struct task_struct *p)
{
	mi_try_wake_hook_f hook;
	int slot;

	if (!mi_try_to_wake_up_func)
		return;

	for (slot = 0; slot < 2; slot++) {
		hook = READ_ONCE(mi_try_to_wake_up_func[slot]);
		if (hook)
			hook(NULL, p);
	}
}

void walt_compat_metis_wake_render(struct task_struct *p, bool *need_idle)
{
	mi_wake_render_f hook;
	int slot;

	if (!wake_render_func)
		return;

	for (slot = 0; slot < 2; slot++) {
		hook = READ_ONCE(wake_render_func[slot]);
		if (hook)
			hook(p, need_idle);
	}
}

bool walt_compat_metis_get_indices(struct task_struct *p, int *order_index,
				   int *end_index, int num_clusters)
{
	mi_get_indices_f hook;
	bool check_return = false;
	int slot;

	if (!mi_walt_get_indicies_func)
		return false;

	for (slot = 0; slot < 2 && !check_return; slot++) {
		hook = READ_ONCE(mi_walt_get_indicies_func[slot]);
		if (hook)
			hook(p, order_index, end_index, num_clusters,
			     &check_return);
	}
	return check_return;
}

bool walt_compat_metis_update_top_task(struct task_struct *p, struct rq *rq,
				       bool flag, u64 wallclock, u64 mark_start)
{
	if (!metis_update_top_task_info)
		return false;

	metis_update_top_task_info(p, rq, flag, wallclock, mark_start);
	return true;
}

bool walt_compat_metis_pkg_enable(void)
{
	return pkg_enable && pkg_enable();
}

void walt_compat_metis_update_pkg_load(struct task_struct *p, int cpu, int flag,
				       u64 wallclock, u64 delta)
{
	if (update_pkg_load)
		update_pkg_load(p, cpu, flag, wallclock, delta);
}

void walt_compat_metis_task_fork(struct task_struct *p)
{
	if (mi_task_fork)
		mi_task_fork(NULL, p);
}

void walt_compat_metis_select_task_rq_fair(struct task_struct *p, int prev_cpu,
					   int sd_flag, int wake_flags,
					   int *target_cpu)
{
	if (mi_select_task_rq_fair)
		mi_select_task_rq_fair(p, prev_cpu, sd_flag, wake_flags,
				       target_cpu);
}

bool walt_compat_metis_irq_balance(struct task_struct *p, int cpu)
{
	return walt_mi_irq_task_rq_balance_hook &&
	       walt_mi_irq_task_rq_balance_hook(p, cpu);
}

bool walt_compat_metis_check_preempt_wakeup(
	struct rq *rq, struct task_struct *p, bool *preempt, bool *nopreempt,
	int wake_flags, struct sched_entity *se, struct sched_entity *pse,
	int next_buddy_marked, unsigned int granularity)
{
	bool metis_preempt = false;

	if (!mi_check_preempt_wakeup_hook)
		return false;

	mi_check_preempt_wakeup_hook(NULL, rq, p, preempt, nopreempt,
				     wake_flags, se, pse, next_buddy_marked,
				     granularity, &metis_preempt);
	return metis_preempt;
}

void walt_compat_metis_pick_next_fair(struct rq *rq, struct task_struct **p,
				      struct sched_entity **se, bool *repick,
				      bool simple, struct task_struct *prev)
{
	if (mi_pick_next_task_fair_hook)
		mi_pick_next_task_fair_hook(NULL, rq, p, se, repick, simple,
					    prev);
}

void walt_compat_metis_schedule(struct task_struct *prev,
				struct task_struct *next, struct rq *rq)
{
	if (mi_schedule_hook)
		mi_schedule_hook(prev, next, rq);
}

void walt_compat_metis_scheduler_tick(struct rq *rq)
{
	if (mi_scheduler_tick_hook)
		mi_scheduler_tick_hook(rq);
}

bool walt_compat_oem_wakeup_success(struct task_struct *p)
{
	return oem_rvh_try_to_wake_up_success &&
	       oem_rvh_try_to_wake_up_success(p);
}

bool walt_compat_oem_should_update_freq(struct cpufreq_policy *policy,
					u64 time)
{
	return oem_should_update_freq && oem_should_update_freq(policy, time);
}

void walt_compat_run_window_hook(int cpu)
{
	walt_window_update_f hook = READ_ONCE(walt_window_update_hook);

	if (hook)
		hook(cpu);
}

void register_walt_update_hooks(walt_window_update_f hook)
{
	WRITE_ONCE(walt_window_update_hook, hook);
}
EXPORT_SYMBOL_GPL(register_walt_update_hooks);

void unregister_walt_update_hooks(void)
{
	WRITE_ONCE(walt_window_update_hook, NULL);
}
EXPORT_SYMBOL_GPL(unregister_walt_update_hooks);
