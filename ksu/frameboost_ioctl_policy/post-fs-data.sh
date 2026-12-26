#!/system/bin/sh

MODDIR=${0%/*}
LOG="$MODDIR/boot-labels.log"
exec > "$LOG" 2>&1

chmod 0755 "$MODDIR/magiskpolicy" || exit 1
"$MODDIR/magiskpolicy" --live --apply "$MODDIR/genfs.rule" || exit 1
"$MODDIR/magiskpolicy" --live --apply "$MODDIR/magisk-live.rule" || exit 1
sync
printf 2 > /proc/sys/vm/drop_caches || exit 1

NODE=/dev/sched_boost
CONTEXT=u:object_r:sched_boost_device:s0

attempt=0
while [ "$attempt" -lt 30 ]; do
    if [ -c "$NODE" ]; then
        chcon "$CONTEXT" "$NODE"
        result=$?
        ls -lZ "$NODE" /proc/oplus_frame_boost/sys_ctrl
        exit "$result"
    fi
    sleep 0.1
    attempt=$((attempt + 1))
done

exit 1
