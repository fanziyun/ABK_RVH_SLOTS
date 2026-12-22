/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Copyright (C) 2020-2021 The Linux Foundation. All rights reserved.
 * Copyright (c) 2021 Qualcomm Innovation Center, Inc. All rights reserved.
 */
#ifndef _LINUX_QCOM_CPUFREQ_HW_H
#define _LINUX_QCOM_CPUFREQ_HW_H

/*
 * We can take this out if we could move the OSM cycle
 * counter to WALT scheduler?
 */
extern u64 qcom_cpufreq_get_cpu_cycle_counter(int cpu) __weak;
#endif /* _LINUX_QCOM_CPUFREQ_HW_H */
