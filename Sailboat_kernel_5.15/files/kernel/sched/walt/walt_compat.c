// SPDX-License-Identifier: GPL-2.0-only
/* Preserve Xiaomi consumer ABI around the upstream OnePlus WALT backend. */

#include <linux/cpufreq.h>
#include <linux/export.h>
#include <linux/percpu.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/types.h>

#include "walt.h"
#include "walt_compat.h"

#define XIAOMI_NEW_TASK_ACTIVE_TIME (100ULL * NSEC_PER_MSEC)

static mi_update_fravg_hooks mi_update_fravg_hook;
static walt_window_update_f walt_window_update_hook;
static oem_freq_f oem_freq_hook;

void walt_compat_run_fravg_hook(struct task_struct *p, struct rq *rq,
				u32 fstat, u64 wallclock, u64 irqtime,
				int event)
{
	mi_update_fravg_hooks hook = READ_ONCE(mi_update_fravg_hook);

	if (hook)
		hook(p, rq, fstat, wallclock, irqtime, event);
}

void walt_compat_run_window_hook(int cpu)
{
	walt_window_update_f hook = READ_ONCE(walt_window_update_hook);

	if (hook)
		hook(cpu);
}

void walt_compat_run_oem_freq_hook(unsigned long util,
				   unsigned long max_freq,
				   unsigned int max,
				   unsigned long *next_freq,
				   struct cpufreq_policy *policy,
				   bool *need_freq_update,
				   unsigned int adaptive_low_freq,
				   unsigned int adaptive_high_freq)
{
	oem_freq_f hook = READ_ONCE(oem_freq_hook);

	if (hook)
		hook(NULL, util, max_freq, max, next_freq, policy,
		     need_freq_update, adaptive_low_freq, adaptive_high_freq);
}

void register_mi_update_fravg(mi_update_fravg_hooks hook)
{
	WRITE_ONCE(mi_update_fravg_hook, hook);
}
EXPORT_SYMBOL_GPL(register_mi_update_fravg);

void unregister_mi_update_fravg(void)
{
	WRITE_ONCE(mi_update_fravg_hook, NULL);
}
EXPORT_SYMBOL_GPL(unregister_mi_update_fravg);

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

void register_oem_freq_hook(oem_freq_f hook)
{
	if (hook)
		WRITE_ONCE(oem_freq_hook, hook);
}
EXPORT_SYMBOL_GPL(register_oem_freq_hook);

void unregister_oem_freq_hook(void)
{
	WRITE_ONCE(oem_freq_hook, NULL);
}
EXPORT_SYMBOL_GPL(unregister_oem_freq_hook);

u64 get_scale_exec_time(u64 delta, int cpu)
{
	struct rq *rq;
	struct walt_rq *wrq;

	if ((unsigned int)cpu >= nr_cpu_ids)
		return 0;

	rq = cpu_rq(cpu);
	wrq = (struct walt_rq *)rq->android_vendor_data1;
	if (!wrq)
		return 0;

	return (delta * wrq->task_exec_scale) >> SCHED_CAPACITY_SHIFT;
}
EXPORT_SYMBOL_GPL(get_scale_exec_time);

bool is_new_task(struct task_struct *p)
{
	struct walt_task_struct *wts;

	if (!p)
		return false;

	wts = (struct walt_task_struct *)p->android_vendor_data1;
	if (!wts)
		return false;

	return wts->active_time < XIAOMI_NEW_TASK_ACTIVE_TIME;
}
EXPORT_SYMBOL_GPL(is_new_task);

int cpu_is_waiting_on_io(struct rq *rq)
{
	if (!rq || !sched_io_is_busy)
		return 0;

	return atomic_read(&rq->nr_iowait);
}
EXPORT_SYMBOL_GPL(cpu_is_waiting_on_io);
