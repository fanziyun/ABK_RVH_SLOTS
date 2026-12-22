// SPDX-License-Identifier: GPL-2.0-only

#include <linux/atomic.h>
#include <linux/fs.h>
#include <linux/miscdevice.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/sched.h>

#include "sched_boost_hint.h"

#define SCHED_BOOST_HINT_SLOTS	3

struct sched_boost_hint_slot {
	u32 active;
	s32 tid;
};

struct sched_boost_hint_page {
	struct sched_boost_hint_slot slots[SCHED_BOOST_HINT_SLOTS];
};

static struct page *sched_boost_hint_page;

bool sched_boost_hint_active(pid_t tid)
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
		u32 active_before;
		u32 active_after;
		s32 tid_before;
		s32 tid_after;

		active_before = READ_ONCE(hints->slots[slot].active);
		if (!active_before)
			continue;

		tid_before = READ_ONCE(hints->slots[slot].tid);
		smp_rmb();
		active_after = READ_ONCE(hints->slots[slot].active);
		tid_after = READ_ONCE(hints->slots[slot].tid);

		if (active_before == active_after &&
		    tid_before == tid_after && tid_before == tid)
			return true;
	}

	return false;
}

static int sched_boost_hint_mmap(struct file *file,
				 struct vm_area_struct *vma)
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

int sched_boost_hint_init(void)
{
	struct page *page;
	int ret;

	page = alloc_page(GFP_KERNEL | __GFP_ZERO);
	if (!page)
		return -ENOMEM;

	WRITE_ONCE(sched_boost_hint_page, page);
	ret = misc_register(&sched_boost_hint_dev);
	if (ret) {
		WRITE_ONCE(sched_boost_hint_page, NULL);
		__free_page(page);
		return ret;
	}

	return 0;
}
