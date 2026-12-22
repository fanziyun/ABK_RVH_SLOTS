/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Copyright (C) 2026 Oplus. All rights reserved.
 */

#ifndef _OPLUS_FRAME_BOOST_ASYNC_PERF_CTRL_H
#define _OPLUS_FRAME_BOOST_ASYNC_PERF_CTRL_H

#include <linux/types.h>
#include <linux/ioctl.h>

/*
 * Wire protocol of /proc/oplus_frame_boost_async/async_perf_ctrl.
 *
 * The command numbers are fixed by the ColorOS 17
 * libSchedAssistExtImpl.so ofbNotify* ABI:
 *   ioctl(fd, _IOWR(0xfb, 1..8, struct ofb_async_msg), &msg)
 * sizeof(struct ofb_async_msg) must stay 48 (0x30).
 */
#define OFB_ASYNC_MAGIC		0xfb
#define OFB_ASYNC_MSG_SIZE	48

enum ofb_async_cmd_id {
	OFB_ASYNC_ENQUEUE = 1,
	OFB_ASYNC_DEQUEUE,
	OFB_ASYNC_FOCUS_CHANGE,
	OFB_ASYNC_ACTIVITY_CHANGE,
	OFB_ASYNC_COLD_LAUNCH,
	OFB_ASYNC_LAUNCH,
	OFB_ASYNC_FLING,
	OFB_ASYNC_APPLET,
	OFB_ASYNC_CMD_MAX,
};

/*
 * Field usage per command (decoded from libSchedAssistExtImpl.so):
 *  ENQUEUE/DEQUEUE    : tid, pid, arg1=flag (id 0/2 -> 1, id 1/3 -> 0),
 *                       arg3/arg4 carry caller supplied opaque values
 *  FOCUS_CHANGE       : tid=render_tid, pid=pid
 *  ACTIVITY_CHANGE    : tid=render_tid, pid=pid,
 *                       arg1=1/12 start or 0/13 end
 *  COLD_LAUNCH        : tid=caller tid, pid=pid,
 *                       arg1=1/14 start or 0/15 end
 *  LAUNCH             : pid, arg1=1/16 start or 0/17 end
 *  FLING              : arg1=1/1000 start or 0/1001 end,
 *                       arg2=timeout in ms
 *  APPLET             : pid, arg1=1/20 start or 0/21 end
 */
struct ofb_async_msg {
	__s32 tid;
	__s32 pid;
	__s32 arg1;
	__s32 rsvd0;
	__s64 arg2;
	__u64 rsvd1;
	__u64 arg3;
	__u64 arg4;
};

#define OFB_ASYNC_IOC_ENQUEUE \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_ENQUEUE, struct ofb_async_msg)
#define OFB_ASYNC_IOC_DEQUEUE \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_DEQUEUE, struct ofb_async_msg)
#define OFB_ASYNC_IOC_FOCUS_CHANGE \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_FOCUS_CHANGE, struct ofb_async_msg)
#define OFB_ASYNC_IOC_ACTIVITY_CHANGE \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_ACTIVITY_CHANGE, struct ofb_async_msg)
#define OFB_ASYNC_IOC_COLD_LAUNCH \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_COLD_LAUNCH, struct ofb_async_msg)
#define OFB_ASYNC_IOC_LAUNCH \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_LAUNCH, struct ofb_async_msg)
#define OFB_ASYNC_IOC_FLING \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_FLING, struct ofb_async_msg)
#define OFB_ASYNC_IOC_APPLET \
	_IOWR(OFB_ASYNC_MAGIC, OFB_ASYNC_APPLET, struct ofb_async_msg)

int ofb_async_perf_init(void);
void ofb_async_perf_exit(void);

#endif /* _OPLUS_FRAME_BOOST_ASYNC_PERF_CTRL_H */
