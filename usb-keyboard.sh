#!/bin/bash
# Create one boot-keyboard HID gadget. Run as root through the bundled service.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'USB setup must run as root.' >&2; exit 1; }
modprobe dwc2
modprobe libcomposite
mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config
gadget=/sys/kernel/config/usb_gadget/cba_keyboard
if [[ -d "$gadget" && -n "$(<"$gadget/UDC")" ]]; then
    [[ -c /dev/hidg0 ]] || { echo 'Bound gadget has no /dev/hidg0.' >&2; exit 1; }
    exit 0
fi
# Do not take over a controller or HID device belonging to another gadget.
shopt -s nullglob
for existing in /sys/kernel/config/usb_gadget/*/UDC; do
    if [[ -n "$(<"$existing")" ]]; then
        echo "Another USB gadget is active: $existing. Stop it before setup." >&2
        exit 1
    fi
done
[[ ! -e /dev/hidg0 ]] || { echo '/dev/hidg0 is already in use by another gadget.' >&2; exit 1; }
controllers=()
for ((attempt=0; attempt<40; attempt++)); do
    controllers=(/sys/class/udc/*)
    ((${#controllers[@]})) && break
    sleep 0.25
done
[[ ${#controllers[@]} -eq 1 ]] || {
    echo 'Expected one USB device controller. Check the dwc2 overlay and reboot.' >&2
    exit 1
}
mkdir -p "$gadget"
cd "$gadget"
# Linux gadget example IDs, for personal hobby use; not a registered product ID.
echo 0x1d6b > idVendor
echo 0x0104 > idProduct
echo 0x0100 > bcdDevice
echo 0x0200 > bcdUSB
mkdir -p strings/0x409
serial=$(tr -d '\n' < /etc/machine-id)
printf '%s' "$serial" > strings/0x409/serialnumber
echo 'Checkpoint Bot Assistant' > strings/0x409/manufacturer
echo 'Checkpoint Bot Assistant Keyboard' > strings/0x409/product
mkdir -p configs/c.1/strings/0x409
echo 'USB keyboard' > configs/c.1/strings/0x409/configuration
echo 0x80 > configs/c.1/bmAttributes
echo 250 > configs/c.1/MaxPower
mkdir -p functions/hid.usb0
echo 1 > functions/hid.usb0/protocol
echo 1 > functions/hid.usb0/subclass
echo 8 > functions/hid.usb0/report_length
# Standard 63-byte keyboard descriptor: modifiers, reserved byte, six keycodes.
printf '%b' '\x05\x01\x09\x06\xa1\x01\x05\x07\x19\xe0\x29\xe7\x15\x00\x25\x01\x75\x01\x95\x08\x81\x02\x95\x01\x75\x08\x81\x03\x95\x05\x75\x01\x05\x08\x19\x01\x29\x05\x91\x02\x95\x01\x75\x03\x91\x03\x95\x06\x75\x08\x15\x00\x25\x65\x05\x07\x19\x00\x29\x65\x81\x00\xc0' > functions/hid.usb0/report_desc
[[ -L configs/c.1/hid.usb0 ]] || ln -s "$gadget/functions/hid.usb0" configs/c.1/hid.usb0
printf '%s' "${controllers[0]##*/}" > UDC
udevadm settle --timeout=10
[[ -c /dev/hidg0 ]] || { echo 'USB gadget created but /dev/hidg0 is missing.' >&2; exit 1; }
