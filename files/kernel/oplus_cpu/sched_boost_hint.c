// SPDX-License-Identifier: GPL-2.0-only

#include <linux/atomic.h>
#include <linux/cpu.h>
#include <linux/cpumask.h>
#include <linux/fs.h>
#include <linux/init.h>
#include <linux/miscdevice.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/notifier.h>
#include <linux/sched.h>
#include <linux/topology.h>
#include <linux/workqueue.h>
#include <trace/hooks/sched.h>

#define SCHED_BOOST_HINT_SLOTS 3

struct sched_boost_hint_slot {
	u32 active;
	s32 tid;
};

struct sched_boost_hint_page {
	struct sched_boost_hint_slot slots[SCHED_BOOST_HINT_SLOTS];
};

static struct page *sched_boost_hint_page;
static struct delayed_work sched_boost_hint_register_work;
static unsigned int sched_boost_hint_register_attempts;
static bool sched_boost_hint_hook_registered;
static atomic_t sched_boost_hint_redirect_count = ATOMIC_INIT(0);

static bool sched_boost_hint_active(pid_t tid)
{
	struct sched_boost_hint_page *hints;
	struct page *page;
	int slot;

	if (tid <= 0)
		return false;

	page = READ_ONCE(sched_boost_hint_page);
	if (!page)
		return false;

	hints = page_address(page);
	if (!hints)
		return false;

	for (slot = 0; slot < SCHED_BOOST_HINT_SLOTS; slot++) {
		u32 active_before = READ_ONCE(hints->slots[slot].active);
		s32 tid_before;
		u32 active_after;
		s32 tid_after;

		if (!active_before)
			continue;

		tid_before = READ_ONCE(hints->slots[slot].tid);
		smp_rmb();
		active_after = READ_ONCE(hints->slots[slot].active);
		tid_after = READ_ONCE(hints->slots[slot].tid);

		if (active_before == active_after && tid_before == tid_after &&
		    tid_before == tid)
			return true;
	}

	return false;
}

static bool sched_boost_cpu_allowed(struct task_struct *p, int cpu)
{
	bool allowed = true;

	if (!cpu_active(cpu) || !cpumask_test_cpu(cpu, p->cpus_ptr))
		return false;

	/* Vendor WALT can pause a CPU without removing it from cpu_active_mask. */
	trace_android_rvh_is_cpu_allowed(p, cpu, &allowed);
	return allowed;
}

static void sched_boost_hint_select_task_rq_fair(void *unused,
		struct task_struct *p, int prev_cpu, int sd_flag, int wake_flags,
		int *new_cpu)
{
	unsigned long min_capacity = ~0UL;
	unsigned long max_capacity = 0;
	cpumask_t candidates;
	unsigned int selected_index;
	int selected_cpu = -1;
	int cpu;

	if (!new_cpu || !sched_boost_hint_active(task_pid_nr(p)))
		return;

	cpumask_clear(&candidates);
	for_each_possible_cpu(cpu) {
		unsigned long capacity = arch_scale_cpu_capacity(cpu);

		min_capacity = min(min_capacity, capacity);
		if (capacity < max_capacity || !sched_boost_cpu_allowed(p, cpu))
			continue;

		if (capacity > max_capacity) {
			max_capacity = capacity;
			cpumask_clear(&candidates);
		}
		cpumask_set_cpu(cpu, &candidates);
	}

	/* Leave placement to WALT when only the lowest tier is available. */
	if (max_capacity <= min_capacity)
		return;
	if (*new_cpu >= 0 && *new_cpu < nr_cpu_ids &&
	    cpumask_test_cpu(*new_cpu, &candidates))
		return;

	selected_index = task_pid_nr(p) % cpumask_weight(&candidates);
	for_each_cpu(cpu, &candidates) {
		if (!selected_index--) {
			selected_cpu = cpu;
			break;
		}
	}

	if (selected_cpu >= 0 && sched_boost_cpu_allowed(p, selected_cpu)) {
		*new_cpu = selected_cpu;
		if (atomic_inc_return(&sched_boost_hint_redirect_count) <= 8)
			pr_info("sched_boost_hint: tid=%d moved from cpu%d to cpu%d\n",
				 task_pid_nr(p), prev_cpu, selected_cpu);
	}
}

static int sched_boost_hint_mmap(struct file *file, struct vm_area_struct *vma)
{
	struct page *page = READ_ONCE(sched_boost_hint_page);
	unsigned long size = vma->vm_end - vma->vm_start;

	if (vma->vm_pgoff || size > PAGE_SIZE)
		return -EINVAL;
	if (!page)
		return -ENODEV;

	vma->vm_flags |= VM_DONTEXPAND | VM_DONTDUMP;
	return remap_pfn_range(vma, vma->vm_start, page_to_pfn(page),
			       size, vma->vm_page_prot);
}

static const struct file_operations sched_boost_hint_fops = {
	.owner = THIS_MODULE,
	.mmap = sched_boost_hint_mmap,
	.llseek = noop_llseek,
};

static struct miscdevice sched_boost_hint_dev = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "sched_boost",
	.fops = &sched_boost_hint_fops,
	.mode = 0666,
};

static void sched_boost_hint_register_workfn(struct work_struct *work)
{
	int ret;

	if (sched_boost_hint_hook_registered)
		return;

	ret = register_trace_android_rvh_select_task_rq_fair(
			sched_boost_hint_select_task_rq_fair, NULL);
	if (ret) {
		if (ret == -EBUSY && sched_boost_hint_register_attempts++ < 20) {
			schedule_delayed_work(&sched_boost_hint_register_work,
					      msecs_to_jiffies(100));
			return;
		}
		pr_err("sched_boost_hint: fair selection hook registration failed: %d\n", ret);
		return;
	}

	sched_boost_hint_hook_registered = true;
	pr_info("sched_boost_hint: registered after vendor WALT with CPU selection boost\n");
}

static int sched_boost_hint_module_event(struct notifier_block *block,
		unsigned long state, void *data)
{
	struct module *module = data;

	if (state == MODULE_STATE_LIVE && module &&
	    !strcmp(module->name, "sched_walt"))
		schedule_delayed_work(&sched_boost_hint_register_work,
				      msecs_to_jiffies(1000));

	return NOTIFY_DONE;
}

static struct notifier_block sched_boost_hint_module_notifier = {
	.notifier_call = sched_boost_hint_module_event,
};

static int __init sched_boost_hint_init(void)
{
	struct page *page;
	int ret;

	page = alloc_page(GFP_KERNEL | __GFP_ZERO);
	if (!page)
		return -ENOMEM;

	WRITE_ONCE(sched_boost_hint_page, page);
	INIT_DELAYED_WORK(&sched_boost_hint_register_work,
			  sched_boost_hint_register_workfn);
	ret = misc_register(&sched_boost_hint_dev);
	if (ret) {
		WRITE_ONCE(sched_boost_hint_page, NULL);
		__free_page(page);
		pr_err("sched_boost_hint: misc device registration failed: %d\n", ret);
		return ret;
	}

	ret = register_module_notifier(&sched_boost_hint_module_notifier);
	if (ret) {
		misc_deregister(&sched_boost_hint_dev);
		WRITE_ONCE(sched_boost_hint_page, NULL);
		__free_page(page);
		pr_err("sched_boost_hint: WALT load notifier registration failed: %d\n", ret);
		return ret;
	}
	/* sched_walt may already be live before this builtin initcall runs. */
	schedule_delayed_work(&sched_boost_hint_register_work,
			      msecs_to_jiffies(1000));
	pr_info("sched_boost_hint: attempting vendor WALT hook registration\n");
	return 0;
}
device_initcall(sched_boost_hint_init);
