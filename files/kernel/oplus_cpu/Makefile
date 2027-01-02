# SPDX-License-Identifier: GPL-2.0-only

LINUXINCLUDE += -I$(srctree)/

obj-$(CONFIG_OPLUS_FEATURE_SCHED_ASSIST) += sched/
obj-$(CONFIG_UA_KERNEL_CPU_IOCTL) += uad/
obj-$(CONFIG_OPLUS_FEATURE_OCH) += cpufreq_health/
obj-$(CONFIG_OPLUS_BINDER_STRATEGY) += ipc/
obj-$(CONFIG_OPLUS_FEATURE_ABNORMAL_FLAG) += oplus_overload/
# The rebuilt WALT module owns /dev/sched_boost and the selection hook.
ifneq ($(CONFIG_SCHED_WALT),m)
obj-$(CONFIG_OPLUS_FEATURE_SCHED_ASSIST) += sched_boost_hint.o
endif
