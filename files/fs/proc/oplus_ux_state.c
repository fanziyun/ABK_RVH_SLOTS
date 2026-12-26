// SPDX-License-Identifier: GPL-2.0-only

#include <linux/fs.h>
#include <linux/cred.h>
#include <linux/module.h>
#include <linux/proc_fs.h>
#include <linux/sched/task.h>
#include <linux/string.h>
#include <linux/uaccess.h>

#include "internal.h"

#define OPLUS_UX_STATE_BUFSZ	32

extern long write_task_ux(pid_t pid, pid_t tid, int ux_value,
			  bool from_sys_or_app);
extern int oplus_proc_thread_ux_state_get(struct task_struct *task);

static ssize_t proc_oplus_ux_state_read(struct file *file, char __user *buf,
					size_t count, loff_t *ppos)
{
	struct task_struct *task;
	char kernel_buf[OPLUS_UX_STATE_BUFSZ];
	int state;
	int len;

	task = get_proc_task(file_inode(file));
	if (!task)
		return -ESRCH;

#if IS_BUILTIN(CONFIG_OPLUS_FEATURE_SCHED_ASSIST)
	state = oplus_proc_thread_ux_state_get(task);
#else
	{
		int (*get_state)(struct task_struct *task);

		get_state = symbol_get(oplus_proc_thread_ux_state_get);
		if (!get_state) {
			put_task_struct(task);
			return -ENOENT;
		}

		state = get_state(task);
		symbol_put(oplus_proc_thread_ux_state_get);
	}
#endif
	put_task_struct(task);

	len = scnprintf(kernel_buf, sizeof(kernel_buf), "%d\n", state);
	return simple_read_from_buffer(buf, count, ppos, kernel_buf, len);
}

static ssize_t proc_oplus_ux_state_write(struct file *file,
					 const char __user *buf,
					 size_t count, loff_t *ppos)
{
	struct task_struct *task;
	char kernel_buf[OPLUS_UX_STATE_BUFSZ];
	int ux_state;
	long ret;
	bool from_sys_or_app;

	if (!count || count >= sizeof(kernel_buf))
		return -EINVAL;
	if (copy_from_user(kernel_buf, buf, count))
		return -EFAULT;
	kernel_buf[count] = '\0';

	ret = kstrtoint(strstrip(kernel_buf), 10, &ux_state);
	if (ret || ux_state < 0)
		return -EINVAL;

	task = get_proc_task(file_inode(file));
	if (!task)
		return -ESRCH;

	from_sys_or_app = current_uid().val == 0 || current_uid().val == 1000;
#if IS_BUILTIN(CONFIG_OPLUS_FEATURE_SCHED_ASSIST)
	ret = write_task_ux(task->tgid, task->pid, ux_state, from_sys_or_app);
#else
	{
		long (*set_state)(pid_t, pid_t, int, bool);

		set_state = symbol_get(write_task_ux);
		if (!set_state) {
			put_task_struct(task);
			return -ENOENT;
		}

		ret = set_state(task->tgid, task->pid, ux_state, from_sys_or_app);
		symbol_put(write_task_ux);
	}
#endif
	put_task_struct(task);

	return ret < 0 ? ret : count;
}

const struct file_operations proc_oplus_ux_state_operations = {
	.llseek = default_llseek,
	.read = proc_oplus_ux_state_read,
	.write = proc_oplus_ux_state_write,
};
