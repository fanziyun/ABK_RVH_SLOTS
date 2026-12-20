/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _KERNEL_SCHED_WALT_COMPAT_H
#define _KERNEL_SCHED_WALT_COMPAT_H

#include <linux/types.h>

struct cpufreq_policy;
struct rq;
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

#endif /* _KERNEL_SCHED_WALT_COMPAT_H */
