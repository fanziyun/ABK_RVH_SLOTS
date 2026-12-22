/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _KERNEL_SCHED_WALT_COMPAT_H
#define _KERNEL_SCHED_WALT_COMPAT_H

#include <linux/types.h>

struct cpufreq_policy;
struct rq;
struct sched_entity;
struct task_struct;

typedef void (*mi_update_fravg_hooks)(
	struct task_struct *p,
	struct rq *rq,
	u32 fstat,
	u64 wallclock,
	u64 irqtime,
	int event);

typedef unsigned int (*walt_window_update_f)(int cpu);

typedef void (*oem_freq_f)(
	void *unused,
	unsigned long util,
	unsigned long max_freq,
	unsigned int max,
	unsigned long *next_freq,
	struct cpufreq_policy *policy,
	bool *need_freq_update,
	unsigned int adaptive_low_freq,
	unsigned int adaptive_high_freq);

void walt_compat_run_fravg_hook(struct task_struct *p, struct rq *rq,
				u32 fstat, u64 wallclock, u64 irqtime,
				int event);
void walt_compat_run_window_hook(int cpu);
void walt_compat_run_oem_freq_hook(unsigned long util,
				   unsigned long max_freq,
				   unsigned int max,
				   unsigned long *next_freq,
				   struct cpufreq_policy *policy,
				   bool *need_freq_update,
				   unsigned int adaptive_low_freq,
				   unsigned int adaptive_high_freq);

void walt_compat_metis_enqueue_task_fair(struct rq *rq, struct task_struct *p);
void walt_compat_metis_dequeue_task_fair(struct rq *rq, struct task_struct *p);
void walt_compat_metis_try_to_wake_up(struct task_struct *p);
void walt_compat_metis_wake_render(struct task_struct *p, bool *need_idle);
bool walt_compat_metis_get_indices(struct task_struct *p, int *order_index,
				   int *end_index, int num_clusters);
bool walt_compat_metis_update_top_task(struct task_struct *p, struct rq *rq,
				       bool flag, u64 wallclock, u64 mark_start);
bool walt_compat_metis_pkg_enable(void);
void walt_compat_metis_update_pkg_load(struct task_struct *p, int cpu, int flag,
				       u64 wallclock, u64 delta);
void walt_compat_metis_task_fork(struct task_struct *p);
void walt_compat_metis_select_task_rq_fair(struct task_struct *p, int prev_cpu,
					   int sd_flag, int wake_flags,
					   int *target_cpu);
bool walt_compat_metis_irq_balance(struct task_struct *p, int cpu);
bool walt_compat_metis_check_preempt_wakeup(
	struct rq *rq, struct task_struct *p, bool *preempt, bool *nopreempt,
	int wake_flags, struct sched_entity *se, struct sched_entity *pse,
	int next_buddy_marked, unsigned int granularity);
void walt_compat_metis_pick_next_fair(struct rq *rq, struct task_struct **p,
				      struct sched_entity **se, bool *repick,
				      bool simple, struct task_struct *prev);
void walt_compat_metis_schedule(struct task_struct *prev,
				struct task_struct *next, struct rq *rq);
void walt_compat_metis_scheduler_tick(struct rq *rq);
bool walt_compat_oem_wakeup_success(struct task_struct *p);
bool walt_compat_oem_should_update_freq(struct cpufreq_policy *policy,
					u64 time);

#endif /* _KERNEL_SCHED_WALT_COMPAT_H */
