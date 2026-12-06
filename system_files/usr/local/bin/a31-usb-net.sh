#!/bin/bash
# A31: static USB-NCM network, independent of NetworkManager profile state.
# The gadget is created in the initramfs; NetworkManager marks usb0 unmanaged,
# so assign the address here and make it come up on every boot.
for i in $(seq 1 30); do [ -e /sys/class/net/usb0 ] && break; sleep 1; done
[ -e /sys/class/net/usb0 ] || exit 0

nmcli device set usb0 managed yes 2>/dev/null

ip link set usb0 up
ip addr flush dev usb0 2>/dev/null
ip addr add 192.168.137.2/24 dev usb0 2>/dev/null
ip route replace default via 192.168.137.1 dev usb0 2>/dev/null
exit 0