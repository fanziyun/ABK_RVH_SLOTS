/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _SCHED_BOOST_HINT_H
#define _SCHED_BOOST_HINT_H

#include <linux/types.h>

bool sched_boost_hint_active(pid_t tid);
int sched_boost_hint_init(void);

#endif
