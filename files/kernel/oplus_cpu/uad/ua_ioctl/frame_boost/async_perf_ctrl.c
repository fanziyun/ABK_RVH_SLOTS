// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (C) 2026 Oplus. All rights reserved.
 */

#define pr_fmt(fmt) KBUILD_MODNAME ": " fmt

#include <linux/build_bug.h>
#include <linux/compat.h>
#include <linux/errno.h>
#include <linux/fs.h>
#include <linux/hrtimer.h>
#include <linux/ktime.h>
#include <linux/minmax.h>
#include <linux/mutex.h>
#include <linux/proc_fs.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/spinlock.h>
#include <linux/workqueue.h>
#include <trace/hooks/signal.h>
#include <linux/uaccess.h>

#include <kernel/oplus_cpu/sched/frame_boost/frame_boost.h>

#include "async_perf_ctrl.h"

#define OFB_ASYNC_PROC_DIR		"oplus_frame_boost_async"
#define OFB_ASYNC_PROC_FILE		"async_perf_ctrl"
#define OFB_ASYNC_FLING_DEFAULT_MS	500
#define OFB_ASYNC_FLING_MAX_MS		2000

enum ofb_async_scene_bit {
	OFB_ASYNC_SCENE_FOCUS		= (1U << 0),
	OFB_ASYNC_SCENE_ACTIVITY	= (1U << 1),
	OFB_ASYNC_SCENE_COLD_LAUNCH	= (1U << 2),
	OFB_ASYNC_SCENE_LAUNCH		= (1U << 3),
	OFB_ASYNC_SCENE_APPLET		= (1U << 4),
};

static_assert(sizeof(struct ofb_async_msg) == OFB_ASYNC_MSG_SIZE);

#define OFB_ASYNC_STATIC_IOC(nr)					\
	_IOC(_IOC_READ | _IOC_WRITE, OFB_ASYNC_MAGIC, (nr),		\
	     OFB_ASYNC_MSG_SIZE)

static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_ENQUEUE) == 0xc030fb01);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_DEQUEUE) == 0xc030fb02);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_FOCUS_CHANGE) == 0xc030fb03);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_ACTIVITY_CHANGE) == 0xc030fb04);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_COLD_LAUNCH) == 0xc030fb05);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_LAUNCH) == 0xc030fb06);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_FLING) == 0xc030fb07);
static_assert(OFB_ASYNC_STATIC_IOC(OFB_ASYNC_APPLET) == 0xc030fb08);

#undef OFB_ASYNC_STATIC_IOC

extern struct mutex ofb_group_setup_lock;

static DEFINE_MUTEX(ofb_async_ioctl_lock);
static DEFINE_SPINLOCK(ofb_async_state_lock);

static struct proc_dir_entry *ofb_async_proc_dir;
static struct proc_dir_entry *ofb_async_proc_entry;
static bool ofb_async_exiting;

static int ofb_async_owner[MULTI_FBG_NUM];
static unsigned int ofb_async_scene_mask[MULTI_FBG_NUM];
static int ofb_async_last_grp = -1;
static int ofb_async_last_pid = -1;
static int ofb_async_fling_grp = -1;
static struct hrtimer ofb_async_fling_timer;
static bool ofb_async_exit_hook_registered;
static atomic_t ofb_async_exit_pid[MULTI_FBG_NUM];
static void ofb_async_exit_workfn(struct work_struct *work);
static DECLARE_WORK(ofb_async_exit_work, ofb_async_exit_workfn);

static void ofb_async_stop_frame(int grp_id);

static void ofb_async_task_exit(void *unused, struct task_struct *task)
{
	int grp_id;
	int slot;

	if (!task || task->pid != task->tgid)
		return;

	for (slot = 0; slot < MULTI_FBG_NUM; slot++) {
		grp_id = slot + MULTI_FBG_ID;
		if (is_active_multi_frame_fbg(grp_id) &&
		    get_frame_group_ui(grp_id) == task->pid) {
			atomic_set(&ofb_async_exit_pid[slot], task->pid);
			schedule_work(&ofb_async_exit_work);
		}
	}
}

static void ofb_async_exit_workfn(struct work_struct *work)
{
	unsigned long flags;
	int grp_id;
	int slot;
	int pid;
	int fling_grp;
	int pending;

	do {
		pending = 0;
		for (slot = 0; slot < MULTI_FBG_NUM; slot++) {
			pid = atomic_xchg(&ofb_async_exit_pid[slot], 0);
			if (pid <= 0)
				continue;
			pending++;
			grp_id = slot + MULTI_FBG_ID;

			mutex_lock(&ofb_async_ioctl_lock);
			if (ofb_async_exiting) {
				mutex_unlock(&ofb_async_ioctl_lock);
				continue;
			}

			mutex_lock(&ofb_group_setup_lock);
			if (!is_active_multi_frame_fbg(grp_id) ||
			    get_frame_group_ui(grp_id) != pid) {
				mutex_unlock(&ofb_group_setup_lock);
				mutex_unlock(&ofb_async_ioctl_lock);
				continue;
			}

			ofb_async_stop_frame(grp_id);
			clear_all_static_frame_task_lock(grp_id);
			release_multi_fbg(grp_id);

			spin_lock_irqsave(&ofb_async_state_lock, flags);
			ofb_async_owner[slot] = 0;
			ofb_async_scene_mask[slot] = 0;
			fling_grp = ofb_async_fling_grp;
			if (ofb_async_last_pid == pid) {
				ofb_async_last_grp = -1;
				ofb_async_last_pid = -1;
			}
			if (fling_grp == grp_id)
				ofb_async_fling_grp = -1;
			spin_unlock_irqrestore(&ofb_async_state_lock, flags);

			if (fling_grp == grp_id)
				hrtimer_cancel(&ofb_async_fling_timer);
			mutex_unlock(&ofb_group_setup_lock);
			mutex_unlock(&ofb_async_ioctl_lock);
		}
	} while (pending);
}

static int ofb_async_slot(int grp_id)
{
	if (!is_multi_frame_fbg(grp_id))
		return -1;

	return grp_id - MULTI_FBG_ID;
}

static int ofb_async_find_group(int pid)
{
	int grp_id;

	if (pid <= 0)
		return -EINVAL;

	rcu_read_lock();
	grp_id = task_get_frame_group_id(pid);
	rcu_read_unlock();

	if (!is_multi_frame_fbg(grp_id) ||
	    !is_active_multi_frame_fbg(grp_id))
		return -ERR_GROUP;

	return grp_id;
}

static void ofb_async_set_last(int grp_id, int pid)
{
	unsigned long flags;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_last_grp = grp_id;
	ofb_async_last_pid = pid;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);
}

static void ofb_async_clear_last(int grp_id)
{
	unsigned long flags;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	if (ofb_async_last_grp == grp_id) {
		ofb_async_last_grp = -1;
		ofb_async_last_pid = -1;
	}
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);
}

static void ofb_async_set_owner(int grp_id, int pid)
{
	unsigned long flags;
	int slot = ofb_async_slot(grp_id);

	if (slot < 0)
		return;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_owner[slot] = pid;
	ofb_async_scene_mask[slot] = 0;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);
}

static bool ofb_async_owns_group(int grp_id, int pid)
{
	unsigned long flags;
	bool owned = false;
	int slot = ofb_async_slot(grp_id);

	if (slot < 0 || pid <= 0 || !is_active_multi_frame_fbg(grp_id))
		return false;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	owned = ofb_async_owner[slot] == pid;
	if (owned && get_frame_group_ui(grp_id) > 0 &&
	    get_frame_group_ui(grp_id) != pid) {
		ofb_async_owner[slot] = 0;
		owned = false;
	}
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	return owned;
}

static void ofb_async_drop_owner(int grp_id, int pid)
{
	unsigned long flags;
	int slot = ofb_async_slot(grp_id);

	if (slot < 0)
		return;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	if (ofb_async_owner[slot] == pid ||
	    get_frame_group_ui(grp_id) != ofb_async_owner[slot])
		ofb_async_owner[slot] = 0;
	ofb_async_scene_mask[slot] = 0;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);
}

static void ofb_async_mark_scene(int grp_id, unsigned int scene)
{
	unsigned long flags;
	int slot = ofb_async_slot(grp_id);

	if (slot < 0)
		return;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_scene_mask[slot] |= scene;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);
}

static unsigned int ofb_async_unmark_scene(int grp_id, unsigned int scene)
{
	unsigned long flags;
	unsigned int remaining = 0;
	int slot = ofb_async_slot(grp_id);

	if (slot < 0)
		return 0;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_scene_mask[slot] &= ~(scene | OFB_ASYNC_SCENE_FOCUS);
	remaining = ofb_async_scene_mask[slot];
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	return remaining;
}

static int ofb_async_last_group(void)
{
	unsigned long flags;
	int grp_id;
	int pid;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	grp_id = ofb_async_last_grp;
	pid = ofb_async_last_pid;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	if (is_multi_frame_fbg(grp_id) &&
	    is_active_multi_frame_fbg(grp_id) &&
	    get_frame_group_ui(grp_id) == pid)
		return grp_id;

	if (pid > 0)
		return ofb_async_find_group(pid);

	return -ERR_GROUP;
}

static void ofb_async_cancel_fling(void)
{
	unsigned long flags;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_fling_grp = -1;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	hrtimer_cancel(&ofb_async_fling_timer);
}

static void ofb_async_cancel_fling_for_group(int grp_id)
{
	unsigned long flags;
	bool cancel = false;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	if (ofb_async_fling_grp == grp_id) {
		ofb_async_fling_grp = -1;
		cancel = true;
	}
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	if (cancel)
		hrtimer_cancel(&ofb_async_fling_timer);
}

static void ofb_async_stop_frame(int grp_id)
{
	if (!is_multi_frame_fbg(grp_id) ||
	    !is_active_multi_frame_fbg(grp_id))
		return;

	fbg_set_end_exec(grp_id);
	set_frame_state(grp_id, FRAME_END, -1, -1);
	default_group_update_cpufreq(grp_id);
}

static void ofb_async_release_group(int grp_id, int pid)
{
	if (!ofb_async_owns_group(grp_id, pid))
		return;

	ofb_async_drop_owner(grp_id, pid);
	clear_all_static_frame_task_lock(grp_id);
	release_multi_fbg(grp_id);
}

static void ofb_async_end_group(int grp_id, int pid, bool release)
{
	ofb_async_cancel_fling_for_group(grp_id);
	ofb_async_stop_frame(grp_id);

	if (release)
		ofb_async_release_group(grp_id, pid);

	ofb_async_clear_last(grp_id);
}

static enum hrtimer_restart ofb_async_fling_timeout(struct hrtimer *timer)
{
	unsigned long flags;
	int grp_id;

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	grp_id = ofb_async_fling_grp;
	ofb_async_fling_grp = -1;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	if (grp_id >= 0)
		ofb_async_stop_frame(grp_id);

	return HRTIMER_NORESTART;
}

static int ofb_async_scene_start(int pid, int render_tid,
				  unsigned int scene)
{
	unsigned long flags;
	int previous_grp;
	int previous_pid;
	int grp_id;
	bool allocated = false;

	if (!frame_boost_enabled() || pid <= 0)
		return 0;

	grp_id = ofb_async_find_group(pid);

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	previous_grp = ofb_async_last_grp;
	previous_pid = ofb_async_last_pid;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	if (grp_id < 0) {
		grp_id = alloc_multi_fbg();
		if (grp_id == -NO_FREE_MULTI_FBG && previous_grp >= 0 &&
		    ofb_async_owns_group(previous_grp, previous_pid)) {
			ofb_async_end_group(previous_grp, previous_pid, true);
			grp_id = alloc_multi_fbg();
		}
		if (grp_id < 0)
			return grp_id;

		allocated = true;
		ofb_async_set_owner(grp_id, pid);
	}

	if (get_frame_group_ui(grp_id) != pid) {
		set_ui_thread(grp_id, pid, pid);
		if (get_frame_group_ui(grp_id) != pid) {
			if (allocated) {
				ofb_async_drop_owner(grp_id, pid);
				release_multi_fbg(grp_id);
			}
			return -ERR_TASK;
		}
	}

	if (render_tid > 0 && render_tid != pid)
		set_render_thread(grp_id, pid, render_tid);

	set_frame_state(grp_id, FRAME_START, -1, -1);
	rollover_frame_group_window(grp_id);
	default_group_update_cpufreq(grp_id);
	ofb_async_mark_scene(grp_id, scene);
	ofb_async_set_last(grp_id, pid);

	return 0;
}

static int ofb_async_scene_end(int pid, unsigned int scene)
{
	int grp_id;
	int grp_ui;
	unsigned int remaining;

	if (pid <= 0)
		return 0;

	grp_id = ofb_async_find_group(pid);
	if (grp_id < 0) {
		unsigned long flags;
		int last_grp;
		int last_pid;

		spin_lock_irqsave(&ofb_async_state_lock, flags);
		last_grp = ofb_async_last_grp;
		last_pid = ofb_async_last_pid;
		spin_unlock_irqrestore(&ofb_async_state_lock, flags);

		if (last_pid != pid || !is_multi_frame_fbg(last_grp) ||
		    !is_active_multi_frame_fbg(last_grp))
			return 0;
		grp_id = last_grp;
	}

	grp_ui = get_frame_group_ui(grp_id);
	if (grp_ui > 0 && grp_ui != pid)
		return 0;

	remaining = ofb_async_unmark_scene(grp_id, scene);
	if (remaining)
		return 0;

	ofb_async_end_group(grp_id, pid, true);
	return 0;
}

static int ofb_async_refresh(int pid)
{
	int grp_id;

	grp_id = ofb_async_find_group(pid);
	if (grp_id >= 0)
		default_group_update_cpufreq(grp_id);

	return 0;
}

static int ofb_async_fling(bool start, s64 timeout_ms)
{
	unsigned long flags;
	int grp_id;

	ofb_async_cancel_fling();

	grp_id = ofb_async_last_group();
	if (grp_id < 0)
		return 0;

	if (!start) {
		ofb_async_stop_frame(grp_id);
		return 0;
	}

	if (timeout_ms <= 0)
		timeout_ms = OFB_ASYNC_FLING_DEFAULT_MS;
	timeout_ms = clamp_t(s64, timeout_ms, 1, OFB_ASYNC_FLING_MAX_MS);

	set_frame_state(grp_id, FRAME_START, -1, -1);
	rollover_frame_group_window(grp_id);
	default_group_update_cpufreq(grp_id);

	spin_lock_irqsave(&ofb_async_state_lock, flags);
	ofb_async_fling_grp = grp_id;
	spin_unlock_irqrestore(&ofb_async_state_lock, flags);

	hrtimer_start(&ofb_async_fling_timer, ms_to_ktime(timeout_ms),
		      HRTIMER_MODE_REL);

	return 0;
}

static int ofb_async_decode_toggle(s32 value, s32 start_id, s32 end_id)
{
	if (value == 1 || value == start_id)
		return 1;
	if (value == 0 || value == end_id)
		return 0;

	return -EINVAL;
}

static int ofb_async_dispatch(const struct ofb_async_msg *msg,
			      unsigned int cmd)
{
	int start;

	switch (cmd) {
	case OFB_ASYNC_ENQUEUE:
	case OFB_ASYNC_DEQUEUE:
		return ofb_async_refresh(msg->pid);
	case OFB_ASYNC_FOCUS_CHANGE:
		return ofb_async_scene_start(msg->pid, msg->tid,
					     OFB_ASYNC_SCENE_FOCUS);
	case OFB_ASYNC_ACTIVITY_CHANGE:
		start = ofb_async_decode_toggle(msg->arg1, 12, 13);
		if (start < 0)
			return start;
		if (start)
			return ofb_async_scene_start(msg->pid, msg->tid,
						     OFB_ASYNC_SCENE_ACTIVITY);
		return ofb_async_scene_end(msg->pid, OFB_ASYNC_SCENE_ACTIVITY);
	case OFB_ASYNC_COLD_LAUNCH:
		start = ofb_async_decode_toggle(msg->arg1, 14, 15);
		if (start < 0)
			return start;
		if (start)
			return ofb_async_scene_start(msg->pid, -1,
						     OFB_ASYNC_SCENE_COLD_LAUNCH);
		return ofb_async_scene_end(msg->pid,
					   OFB_ASYNC_SCENE_COLD_LAUNCH);
	case OFB_ASYNC_LAUNCH:
		start = ofb_async_decode_toggle(msg->arg1, 16, 17);
		if (start < 0)
			return start;
		if (start)
			return ofb_async_scene_start(msg->pid, -1,
						     OFB_ASYNC_SCENE_LAUNCH);
		return ofb_async_scene_end(msg->pid, OFB_ASYNC_SCENE_LAUNCH);
	case OFB_ASYNC_APPLET:
		start = ofb_async_decode_toggle(msg->arg1, 20, 21);
		if (start < 0)
			return start;
		if (start)
			return ofb_async_scene_start(msg->pid, -1,
						     OFB_ASYNC_SCENE_APPLET);
		return ofb_async_scene_end(msg->pid, OFB_ASYNC_SCENE_APPLET);
	case OFB_ASYNC_FLING:
		start = ofb_async_decode_toggle(msg->arg1, 1000, 1001);
		if (start < 0)
			return start;
		return ofb_async_fling(start, msg->arg2);
	default:
		return -EINVAL;
	}
}

static long ofb_async_ioctl(struct file *file, unsigned int cmd,
			    unsigned long arg)
{
	struct ofb_async_msg msg;
	unsigned int nr;
	long ret;

	if (_IOC_TYPE(cmd) != OFB_ASYNC_MAGIC ||
	    _IOC_SIZE(cmd) != sizeof(struct ofb_async_msg))
		return -EINVAL;

	nr = _IOC_NR(cmd);
	if (nr == 0 || nr >= OFB_ASYNC_CMD_MAX)
		return -EINVAL;

	if (!arg || copy_from_user(&msg, (void __user *)arg, sizeof(msg)))
		return -EFAULT;

	mutex_lock(&ofb_async_ioctl_lock);
	if (ofb_async_exiting) {
		ret = -ENODEV;
	} else {
		mutex_lock(&ofb_group_setup_lock);
		ret = ofb_async_dispatch(&msg, nr);
		mutex_unlock(&ofb_group_setup_lock);
	}
	mutex_unlock(&ofb_async_ioctl_lock);

	if (unlikely(sysctl_frame_boost_debug))
		ofb_debug("cmd=%u tid=%d pid=%d arg1=%d arg2=%lld ret=%ld\n",
			  nr, msg.tid, msg.pid, msg.arg1, msg.arg2, ret);

	return ret;
}

#ifdef CONFIG_COMPAT
static long ofb_async_compat_ioctl(struct file *file, unsigned int cmd,
				   unsigned long arg)
{
	return ofb_async_ioctl(file, cmd,
			       (unsigned long)(uintptr_t)compat_ptr(arg));
}
#endif

static int ofb_async_open(struct inode *inode, struct file *file)
{
	return 0;
}

static int ofb_async_release(struct inode *inode, struct file *file)
{
	return 0;
}

static const struct proc_ops ofb_async_fops = {
	.proc_ioctl		= ofb_async_ioctl,
	.proc_open		= ofb_async_open,
	.proc_release		= ofb_async_release,
#ifdef CONFIG_COMPAT
	.proc_compat_ioctl	= ofb_async_compat_ioctl,
#endif
	.proc_lseek		= default_llseek,
};

int ofb_async_perf_init(void)
{
	int ret;
	int i;

	mutex_lock(&ofb_async_ioctl_lock);
	ofb_async_exiting = false;
	mutex_unlock(&ofb_async_ioctl_lock);
	for (i = 0; i < MULTI_FBG_NUM; i++)
		atomic_set(&ofb_async_exit_pid[i], 0);

	ret = register_trace_android_vh_exit_signal(ofb_async_task_exit, NULL);
	if (ret)
		return ret;
	ofb_async_exit_hook_registered = true;

	hrtimer_init(&ofb_async_fling_timer, CLOCK_MONOTONIC,
		     HRTIMER_MODE_REL);
	ofb_async_fling_timer.function = ofb_async_fling_timeout;

	ofb_async_proc_dir = proc_mkdir(OFB_ASYNC_PROC_DIR, NULL);
	if (!ofb_async_proc_dir) {
		unregister_trace_android_vh_exit_signal(ofb_async_task_exit, NULL);
		ofb_async_exit_hook_registered = false;
		return -ENOMEM;
	}

	ofb_async_proc_entry = proc_create(OFB_ASYNC_PROC_FILE,
					  S_IRUSR | S_IWUSR |
					  S_IRGRP | S_IWGRP |
					  S_IROTH | S_IWOTH,
					  ofb_async_proc_dir,
					  &ofb_async_fops);
	if (!ofb_async_proc_entry) {
		unregister_trace_android_vh_exit_signal(ofb_async_task_exit, NULL);
		ofb_async_exit_hook_registered = false;
		remove_proc_entry(OFB_ASYNC_PROC_DIR, NULL);
		ofb_async_proc_dir = NULL;
		return -ENOMEM;
	}

	return 0;
}

void ofb_async_perf_exit(void)
{
	unsigned long flags;
	int i;

	mutex_lock(&ofb_async_ioctl_lock);
	ofb_async_exiting = true;
	mutex_unlock(&ofb_async_ioctl_lock);

	if (ofb_async_exit_hook_registered) {
		unregister_trace_android_vh_exit_signal(ofb_async_task_exit, NULL);
		ofb_async_exit_hook_registered = false;
	}
	flush_work(&ofb_async_exit_work);

	if (ofb_async_proc_dir != NULL) {
		remove_proc_entry(OFB_ASYNC_PROC_FILE, ofb_async_proc_dir);
		remove_proc_entry(OFB_ASYNC_PROC_DIR, NULL);
	}
	ofb_async_proc_entry = NULL;
	ofb_async_proc_dir = NULL;

	ofb_async_cancel_fling();

	mutex_lock(&ofb_async_ioctl_lock);
	mutex_lock(&ofb_group_setup_lock);
	for (i = 0; i < MULTI_FBG_NUM; i++) {
		int grp_id = i + MULTI_FBG_ID;
		int owner;

		spin_lock_irqsave(&ofb_async_state_lock, flags);
		owner = ofb_async_owner[i];
		ofb_async_owner[i] = 0;
		ofb_async_scene_mask[i] = 0;
		spin_unlock_irqrestore(&ofb_async_state_lock, flags);
		if (owner > 0 && is_active_multi_frame_fbg(grp_id) &&
		    get_frame_group_ui(grp_id) == owner) {
			clear_all_static_frame_task_lock(grp_id);
			release_multi_fbg(grp_id);
		}
	}
	mutex_unlock(&ofb_group_setup_lock);
	mutex_unlock(&ofb_async_ioctl_lock);
}
