#!/system/bin/sh

NODE=/dev/sched_boost
CONTEXT=u:object_r:sched_boost_device:s0

attempt=0
while [ "$attempt" -lt 30 ]; do
    if [ -c "$NODE" ]; then
        chcon "$CONTEXT" "$NODE"
        exit $?
    fi
    sleep 0.1
    attempt=$((attempt + 1))
done

exit 1
