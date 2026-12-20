// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (C) 2020 Oplus. All rights reserved.
 */

#define pr_fmt(fmt) "oplus_binder_strategy:" fmt

#include <linux/sched.h>
#include <linux/module.h>

#include "binder_main.h"

static int __init oplus_binder_strategy_init(void)
{
	int ret = 0;

	ret = oplus_binder_sysfs_init();
	if (ret != 0)
		return ret;

	oplus_binder_sched_init();

#ifdef CONFIG_OPLUS_BINDER_TRANS_CTRL
	ret = oplus_trans_ctrl_init();
	if (ret != 0) {
		pr_err("failed to init binder transaction control moduler\n");
		return ret;
	}
#endif

	return ret;
}

static void __exit oplus_binder_strategy_exit(void)
{
	oplus_binder_sched_exit();
	oplus_binder_sysfs_deinit();
}

module_init(oplus_binder_strategy_init);
module_exit(oplus_binder_strategy_exit);
MODULE_DESCRIPTION("Oplus Binder Strategy Vender Hooks Driver");
MODULE_LICENSE("GPL v2");
