// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (C) 2020 Oplus. All rights reserved.
 */

#include <linux/proc_fs.h>
#include <linux/kmemleak.h>
#include <linux/mutex.h>
#include <linux/sched.h>
#include <linux/string.h>

#include "frame_info.h"

unsigned int sysctl_frame_boost_enable;
unsigned int sysctl_frame_boost_debug;
EXPORT_SYMBOL_GPL(sysctl_frame_boost_debug);
unsigned int sysctl_slide_boost_enabled;
EXPORT_SYMBOL_GPL(sysctl_slide_boost_enabled);
unsigned int sysctl_input_boost_enabled;
EXPORT_SYMBOL_GPL(sysctl_input_boost_enabled);
unsigned int sysctl_frame_boost_stage_enabled;
EXPORT_SYMBOL_GPL(sysctl_frame_boost_stage_enabled);
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_SF_SLIDE_BOOST)
unsigned int sysctl_slide_min_util;
EXPORT_SYMBOL_GPL(sysctl_slide_min_util);
#endif

#define MAX_FPS_DATA_SIZE (FRAME_FPS_DATA_SIZE * 128)
static char sysctl_frame_boost_fps_data[MAX_FPS_DATA_SIZE];
static DEFINE_MUTEX(frame_boost_fps_data_lock);

#define INPUT_BOOST_DURATION 1500000000
static struct hrtimer ibtimer;
static int intput_boost_duration;
static ktime_t ib_last_time;

void enable_input_boost_timer(void)
{
	ktime_t ktime;

	ib_last_time = ktime_get();
	ktime = ktime_set(0, intput_boost_duration);

	hrtimer_start(&ibtimer, ktime, HRTIMER_MODE_REL);
}

void disable_input_boost_timer(void)
{
	hrtimer_cancel(&ibtimer);
}

enum hrtimer_restart input_boost_timeout(struct hrtimer *timer)
{
	ktime_t now, delta;

	now = ktime_get();
	delta = ktime_sub(now, ib_last_time);

	ib_last_time = now;
	sysctl_input_boost_enabled = 0;

	return HRTIMER_NORESTART;
}

static int input_boost_ctrl_handler(struct ctl_table *table, int write, void __user *buffer,
	size_t *lenp, loff_t *ppos)
{
	int result;

	result = proc_dointvec(table, write, buffer, lenp, ppos);

	if (!write)
		goto out;

	disable_input_boost_timer();
	enable_input_boost_timer();
out:
	return result;
}

static int slide_boost_ctrl_handler(struct ctl_table *table, int write, void __user *buffer,
	size_t *lenp, loff_t *ppos)
{
	int result;

	result = proc_dointvec(table, write, buffer, lenp, ppos);

	if (!write)
		goto out;

	if (sysctl_input_boost_enabled && sysctl_slide_boost_enabled) {
		disable_input_boost_timer();
		sysctl_input_boost_enabled = 0;
	}

out:
	return result;
}

static bool is_valid_frame_rate(int frame_rate)
{
	int index;

	for (index = 0; index < FRAME_FPS_DATA_SIZE; index++) {
		if (frame_rate == g_frame_fps_data[index].frame_rate)
			return true;
	}

	return false;
}

static int write_frame_fps_data(const char *buf)
{
	struct frame_fps_data new_data;
	struct frame_fps_data *entry;

	if (sscanf(buf, "%d,%d,%d,%d,%d,%d\n",
		   &new_data.frame_rate,
		   &new_data.input_period,
		   &new_data.animation_period,
		   &new_data.traversal_period,
		   &new_data.step_boost_util,
		   &new_data.half_vsync_util) != 6)
		return -EINVAL;

	if (!is_valid_frame_rate(new_data.frame_rate) ||
	    new_data.input_period < 0 ||
	    new_data.animation_period < 0 ||
	    new_data.traversal_period < 0 ||
	    new_data.step_boost_util < 0 ||
	    new_data.step_boost_util > SCHED_CAPACITY_SCALE ||
	    new_data.half_vsync_util < 0 ||
	    new_data.half_vsync_util > SCHED_CAPACITY_SCALE)
		return -EINVAL;

	entry = lookup_frame_fps_data(new_data.frame_rate);
	entry->input_period = new_data.input_period;
	entry->animation_period = new_data.animation_period;
	entry->traversal_period = new_data.traversal_period;
	entry->step_boost_util = new_data.step_boost_util;
	entry->half_vsync_util = new_data.half_vsync_util;

	return 0;
}

static int fps_data_ctrl_handler(struct ctl_table *table, int write,
				 void __user *buffer, size_t *lenp, loff_t *ppos)
{
	char *data = table->data;
	int ret;
	int index;
	size_t offset = 0;

	mutex_lock(&frame_boost_fps_data_lock);

	if (write) {
		ret = proc_dostring(table, write, buffer, lenp, ppos);
		if (!ret && write_frame_fps_data(data)) {
			pr_warn("frame_fps_data: invalid:%s\n", data);
			ret = 0;
		}
	} else {
		for (index = 0; index < FRAME_FPS_DATA_SIZE &&
				offset < table->maxlen; index++) {
			const struct frame_fps_data *fps =
				&g_frame_fps_data[index];

			offset += scnprintf(data + offset,
					    table->maxlen - offset,
					    "frame_rate %d, input_period: %d, animation_period: %d, traversal_period: %d, step_boost_util: %d, half_vsync_util: %d\n",
					    fps->frame_rate,
					    fps->input_period,
					    fps->animation_period,
					    fps->traversal_period,
					    fps->step_boost_util,
					    fps->half_vsync_util);
		}

		ret = proc_dostring(table, write, buffer, lenp, ppos);
	}

	mutex_unlock(&frame_boost_fps_data_lock);
	return ret;
}

struct ctl_table frame_boost_table[] = {
	{
		.procname	= "frame_boost_enabled",
		.data		= &sysctl_frame_boost_enable,
		.maxlen		= sizeof(unsigned int),
		.mode		= 0666,
		.proc_handler	= proc_dointvec,
	},
	{
		.procname	= "frame_boost_debug",
		.data		= &sysctl_frame_boost_debug,
		.maxlen		= sizeof(unsigned int),
		.mode		= 0666,
		.proc_handler	= proc_dointvec,
	},
	{
		.procname	= "slide_boost_enabled",
		.data		= &sysctl_slide_boost_enabled,
		.maxlen		= sizeof(unsigned int),
		.mode		= 0666,
		.proc_handler	= slide_boost_ctrl_handler,
	},
	{
		.procname	= "input_boost_enabled",
		.data		= &sysctl_input_boost_enabled,
		.maxlen		= sizeof(unsigned int),
		.mode		= 0666,
		.proc_handler	= input_boost_ctrl_handler,
	},
	{
		.procname	= "frame_boost_stage_enabled",
		.data		= &sysctl_frame_boost_stage_enabled,
		.maxlen		= sizeof(unsigned int),
		.mode		= 0666,
		.proc_handler	= proc_dointvec,
	},
	{
		.procname	= "frame_boost_fps_data",
		.data		= sysctl_frame_boost_fps_data,
		.maxlen		= sizeof(sysctl_frame_boost_fps_data),
		.mode		= 0666,
		.proc_handler	= fps_data_ctrl_handler,
	},
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_SF_SLIDE_BOOST)
	{
		.procname       = "slide_min_util",
		.data           = &sysctl_slide_min_util,
		.maxlen         = sizeof(unsigned int),
		.mode           = 0666,
		.proc_handler   = proc_dointvec,
	},
#endif
	{ }
};

struct ctl_table fbg_base_table[] = {
	{
		.procname	= "fbg",
		.mode		= 0555,
		.child		= frame_boost_table,
	},
	{ },
};

void fbg_sysctl_init(void)
{
	struct ctl_table_header *hdr;

	sysctl_frame_boost_enable = 1;
	sysctl_frame_boost_debug = 0;
	sysctl_slide_boost_enabled = 0;
	sysctl_input_boost_enabled = 0;
	sysctl_frame_boost_stage_enabled = 0;
#if IS_ENABLED(CONFIG_OPLUS_FEATURE_SF_SLIDE_BOOST)
	sysctl_slide_min_util = 0;
#endif

	ib_last_time = ktime_get();
	intput_boost_duration = INPUT_BOOST_DURATION;
	hrtimer_init(&ibtimer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
	ibtimer.function = &input_boost_timeout;

	hdr = register_sysctl_table(fbg_base_table);
	kmemleak_not_leak(hdr);
}
