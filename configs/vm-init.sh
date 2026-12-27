#!/bin/busybox sh
# Fixed initramfs entry point. The only writable block device is a fresh test disk or a copy.
set -eu
export PATH=/usr/bin:/usr/sbin:/bin:/sbin
# bubblewrap needs pivot_root, which is unavailable on the initial rootfs.
if [ "${1:-}" != mounted ]; then
    busybox mkdir /guest
    busybox mount -t tmpfs -o size=160m tmpfs /guest
    busybox cp -a /bin /sbin /lib /lib64 /usr /etc /lab /virtio_blk.ko /init /guest/
    busybox mkdir /guest/dev /guest/proc /guest/sys /guest/tmp /guest/data
    exec busybox switch_root /guest /init mounted
fi
busybox mount -t devtmpfs devtmpfs /dev
busybox mount -t proc proc /proc
busybox mount -t sysfs sysfs /sys
busybox stty raw -echo </dev/ttyS0
busybox insmod /virtio_blk.ko
busybox ip link set lo up
/sbin/ldconfig
busybox chmod 1777 /tmp
case " $(busybox cat /proc/cmdline) " in
    *" lab="*" lab="*) exit 2 ;;
    *" lab=capture "*) module=analysis.vm_guest; op=capture ;;
    *" lab=inspect "*) module=analysis.vm_guest; op=inspect ;;
    *" lab=live-capture "*) module=analysis.live_guest; op=capture ;;
    *" lab=live-inspect "*) module=analysis.live_guest; op=inspect ;;
    *" lab=multi-capture "*) module=analysis.live_guest; op=multi-capture ;;
    *" lab=multi-inspect "*) module=analysis.live_guest; op=multi-inspect ;;
    *) exit 2 ;;
esac
case "$op" in
    capture|multi-capture)
        busybox mount -t ext4 -o nodev,nosuid,noexec /dev/vda /data
        busybox mkdir -m 700 /data/lab
        busybox chown 1000:1000 /data/lab ;;
    inspect|multi-inspect)
        busybox mount -t ext4 -o ro,nodev,nosuid,noexec /dev/vda /data ;;
    *) exit 2 ;;
esac
cd /lab
exec /usr/bin/python3 -I -S -B -c '
import os, sys
os.setgroups([])
os.setgid(1000)
os.setuid(1000)
os.execve("/usr/bin/python3", ["python3", "-B", "-S", "-m", sys.argv[1], sys.argv[2]],
          {"PATH":"/usr/bin:/bin", "PYTHONPATH":"/lab/src", "LC_ALL":"C", "HOME":"/tmp"})
' "$module" "$op" </dev/ttyS0 >/dev/ttyS0 2>&1
