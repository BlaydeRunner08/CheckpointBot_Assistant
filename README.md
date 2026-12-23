# Checkpoint Bot Assistant - Easier Xbox Chat

**Join Destiny 2 checkpoint bots and chat with other guardians from your Xbox without a physical keyboard.**

A Raspberry Pi Zero W plugs into your Xbox and acts as a USB keyboard. Open
the Pi's web page on your phone, tablet, or computer, send messages or choose a checkpoint, and
tap **Join checkpoint**. The Pi opens Destiny's text chat, types the bot's
`/join` command, and submits it for you.

**Guardian Chat** is a secondary feature: send your own Destiny chat messages
from the same page. No keyboard needs to be connected to the Xbox.

## Features

- Checkpoint cards with activity, encounter, difficulty, bot name, and artwork.
- One-button joins using public assignments from [D2Checkpoint](https://d2checkpoint.com/).
- Daily automatic refresh plus an on-demand Refresh list button.
- A saved checkpoint list remains available if refreshing fails.
- Guardian Chat with Enter-to-send and clearing after a successful send.
- Xbox-green interface for phones and desktop browsers.
- Automatic startup, an unprivileged web service, and serialized USB writes.

This is an independent hobby project, not affiliated with Bungie, Xbox,
Raspberry Pi, or D2Checkpoint. It does not provide or host the checkpoint bots.

## Screenshots

![CheckpointBot_Assistant](images/Guardian Chat.png)

## Prerequisites

- A **Raspberry Pi Zero W**. The original Zero W was used for development and
  hardware testing; other models have not been verified by this project.
- A microSD card with **Raspberry Pi OS Lite 32-bit (Trixie)** already installed.
  OS imaging is outside this guide. The original Zero W needs a compatible
  32-bit image; do not use a 64-bit image on it.
- Working Wi-Fi, internet access, SSH enabled, and an account with `sudo`.
  The original Zero W uses 2.4 GHz Wi-Fi.
- An Xbox running Destiny 2 with text chat enabled.
- A USB-A to micro-USB **data cable**, and a phone/computer on the Pi's LAN.

Use the Pi port labelled **USB**, not **PWR IN**. The USB data port carries both
power and keyboard data from the Xbox. Use one power source: the Xbox while
playing, or a suitable supply during initial setup. Do not connect a separate
supply and Xbox USB power together without proper power isolation. Availability
while the Xbox is in standby depends on its USB power behaviour.

## Fresh Pi setup

All commands below run **on the Pi over SSH**, not on your Mac/PC, unless noted.
From your computer, connect with your own username and Pi hostname:

```bash
ssh YOUR_USERNAME@pi0.local
```

If `.local` does not resolve, find the Pi's IP in your router and use that.
The Pi needs working Wi-Fi before putting USB into keyboard mode; this setup
does not provide USB Ethernet.

### 1. Update packages and download the project

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y git
git clone https://github.com/BlaydeRunner08/CheckpointBot_Assistant.git
cd CheckpointBot_Assistant
```

If you downloaded the repository ZIP instead, extract it and change into that
directory. The remaining commands run from the project directory.

### 2. Enable the Pi's USB device controller

Back up the boot configuration and edit it:

```bash
sudo cp -n /boot/firmware/config.txt /boot/firmware/config.txt.cba-backup
sudo nano /boot/firmware/config.txt
```

At the end of the file, add these lines if not already configured:

```ini
[all]
dtoverlay=dwc2,dr_mode=peripheral
```

Save and exit (`Ctrl+O`, Enter, then `Ctrl+X` in nano). Do not add a second
conflicting `dwc2` overlay. This guide uses Trixie's `/boot/firmware` layout.
No `cmdline.txt` edit is needed: the startup script loads the modules itself.
Do not add `g_ether`, `g_serial`, or `g_hid`; this setup uses `libcomposite`.

Reboot to apply the boot configuration and any kernel update:

```bash
sudo reboot
```

Wait for the Pi, reconnect over SSH, and re-enter the project directory:

```bash
cd ~/CheckpointBot_Assistant
```

Adjust the path if you extracted a ZIP elsewhere.

### 3. Install the USB keyboard startup service

On a fresh Pi:

```bash
sudo install -m 755 usb-keyboard.sh /usr/local/sbin/cba-usb-keyboard
sudo install -m 644 xbox-keyboard-usb.service /etc/systemd/system/xbox-keyboard-usb.service
sudo systemctl daemon-reload
sudo systemctl enable --now xbox-keyboard-usb.service
systemctl status xbox-keyboard-usb.service --no-pager
ls -l /dev/hidg0
```

The service should be `active (exited)` and `/dev/hidg0` should exist. That is
normal for a one-shot setup service. No host connection is needed just to
create the gadget, and setup sends no keystrokes. The script refuses to take
over another active gadget. Only one app should write to the keyboard at a time.

**Already using this app with a working USB keyboard service?** Skip steps 2
and 3. Keep your existing `xbox-keyboard-usb.service` and compatible 8-byte
keyboard gadget at `/dev/hidg0`; the web installer leaves them unchanged.

### 4. Install the app

```bash
sudo bash install.sh
```

The installer installs Flask/Waitress from OS packages, restricts USB-device
permissions, installs the app, enables its startup service and daily checkpoint
timer, and starts an initial refresh. Package installation can take a few
minutes on a Zero W.

Internal paths/service names remain `xbox-web-keyboard` and
`xbox-keyboard-web.service`; the app is called Checkpoint Bot Assistant.

### 5. Connect to the Xbox and open the interface

If changing power sources, first run `sudo poweroff`, wait for shutdown, then
disconnect the setup supply. Connect the Pi's **USB** port to an Xbox USB port
with the data cable. Turn on the Xbox and allow the Pi to boot onto Wi-Fi.

On your phone/computer, open:

```text
http://pi0.local:8080
```

Substitute your Pi hostname or IP. The browser must be able to reach the Pi;
guest Wi-Fi/client isolation may block it. Wait for the USB connection
indicator, then open Destiny 2 with text chat enabled. Allow the initial
checkpoint refresh to finish, or tap **Refresh list**.

## Joining a checkpoint

1. Be in a Destiny screen where Enter opens text chat, with **chat closed**.
2. Open the Pi web page on your phone or computer.
3. Find the desired activity/encounter card and tap **Join checkpoint** once.
4. The Pi presses Enter, releases it, waits 0.7 seconds, types `/join Bot#1234`,
   and presses Enter again. Watch the Xbox for the join result.

The Pi cannot detect chat state or focus. Starting from an already-open chat
or the wrong menu can type into the wrong place. Bots may be full or offline;
the app sends the command but cannot verify that joining succeeded. It does
not change privacy settings, bypass activity requirements, play encounters,
or guarantee that you receive a checkpoint.

Use an English/US keyboard layout with Caps Lock off. A successful-send notice
means keystrokes were written to USB, not that Destiny accepted the join.

## Guardian Chat — optional messaging

With Destiny chat closed, type or paste into Guardian Chat and press **Enter**
or **Send message**. It uses the same open-chat → type → submit sequence.
Shift+Enter also sends; it does not add a new line. Holding Enter does not
repeat sending; input-method composition confirmation is ignored.

The submitted draft clears after a successful send. Failed sends keep it;
edits made while sending are preserved. Pasted tabs/newlines become spaces.
Up to 500 characters are supported using English/US letters and punctuation.
Smart quotes/dashes are normalized; unsupported characters such as emoji
reject the message before chat opens. There are no automatic send retries.

## Checkpoint data and refreshes

The app reads D2Checkpoint's public page, parses literal activity metadata from
its JavaScript without executing it, and uses the public read request the site
uses for assignments. This is an undocumented website format, not a supported
API contract; site changes may require an app update.

It lists non-premium assignments, without live online status or free-slot
checks. Artwork loads from D2Checkpoint in your browser, with a placeholder
if an image fails. The app makes no live Bungie API calls.

The timer runs around noon in the **Pi's timezone**, with up to five minutes
of jitter and catch-up after downtime. Set the timezone with
`sudo raspi-config` if needed. Manual refresh attempts are limited to once per
minute. Failed refreshes keep the previous list and show a warning. State is
stored at `/var/lib/xbox-web-keyboard/checkpoints.json`.

## Updating

From your project checkout on the Pi:

```bash
git pull --ff-only
sudo bash install.sh
```

Reload the page afterward. This preserves USB setup, boot configuration, and
the checkpoint cache. It does not reinstall the USB helper. Do not rerun boot
edits or replace a working gadget service for routine app updates.

## Security and operation

**Trusted LAN only.** There is no login: anyone who can reach the app can send
keystrokes to the attached host. Do not port-forward it or expose it through
a public reverse proxy. The request token helps block blind cross-site
requests but is not authentication.

Waitress serves the app as the unprivileged `xboxkeyboard` user, in the
`usbkeyboard` group. That group and root can write to `/dev/hidg0`. A lock covers
each complete typing operation. Chat text is not saved to disk or intentionally
logged by the app. Only USB setup runs as root. Use only with hosts you own or
have permission to control.

## Troubleshooting

### Missing keyboard device or no USB connection

```bash
systemctl status xbox-keyboard-usb.service --no-pager
journalctl -u xbox-keyboard-usb.service -n 50 --no-pager
ls -l /dev/hidg0
ls /sys/class/udc
cat /sys/class/udc/*/state
```

An active USB host should show `configured`. Otherwise check the Pi's **USB**
port, try another data cable/Xbox port, verify the overlay, and reboot. An empty
UDC directory usually means the controller was not enabled. Other gadget
services or `g_ether`/`g_serial` can occupy it; inspect your configuration rather
than blindly deleting unrelated services. The fresh helper uses Linux gadget
example VID/PID values for personal use, not an allocated product identity for
commercial/manufacturing distribution.

The connection indicator detects a USB host, not a particular Xbox or game.
For a computer test, focus a blank disposable document and expect Enter → text
→ Enter. Do not test with a terminal or sensitive field focused. A computer
test does not verify the Xbox's current game/chat state.

### Page unavailable or sending fails

```bash
systemctl status xbox-keyboard-web.service --no-pager
journalctl -u xbox-keyboard-web.service -n 50 --no-pager
hostname -I
ls -l /dev/hidg0
```

Try the Pi's IP on port 8080. After app installation, `/dev/hidg0` should be
`root:usbkeyboard` with group read/write access. Reload after a service restart
if the request token expired. After a send error, inspect Destiny before
resending: some or all of the message may already have been typed.

### Checkpoints do not refresh

```bash
systemctl list-timers xbox-checkpoint-refresh.timer
journalctl -u xbox-checkpoint-refresh.service -n 50 --no-pager
sudo systemctl start xbox-checkpoint-refresh.service
```

Check internet connectivity, date/time, and website-format changes. Wait a
minute between attempts. Do not delete the cached list just because refresh
failed.

### Restarting, stopping, and shutdown

Restart the web app:

```bash
sudo systemctl restart xbox-keyboard-web.service
```

Stop the app and daily timer (this does not remove the USB gadget):

```bash
sudo systemctl disable --now xbox-keyboard-web.service xbox-checkpoint-refresh.timer
```

Shut down cleanly before unplugging power when practical:

```bash
sudo poweroff
```

## Development and tests

Use a virtual environment on your development machine or Pi:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m unittest test_join
bash -n install.sh usb-keyboard.sh
```

Tests simulate USB writes; they do not configure a gadget or need an Xbox.
The bundled fresh USB setup still needs on-device verification on your
hardware; shell checks cannot test USB enumeration or power.

## References and licence

- [Linux USB HID gadget documentation](https://docs.kernel.org/usb/gadget_hid.html)
- [Linux USB gadget configuration](https://docs.kernel.org/usb/gadget_configfs.html)
- [Raspberry Pi configuration documentation](https://www.raspberrypi.com/documentation/computers/configuration.html)
- MIT licence; see [LICENSE](LICENSE).
