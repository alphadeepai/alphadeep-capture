import sys
import time
from pathlib import Path

UVC_DRIVER_DIR = Path("/sys/bus/usb/drivers/uvcvideo")
USB_DEVICES_DIR = Path("/sys/bus/usb/devices")


def find_uvc_usb_devices() -> list[str]:
    if not UVC_DRIVER_DIR.exists():
        return []
    devices = set()
    for iface in UVC_DRIVER_DIR.glob("*:*"):
        dev = iface.name.split(":", 1)[0]
        if (USB_DEVICES_DIR / dev / "authorized").exists():
            devices.add(dev)
    return sorted(devices)


def reset_uvc_cameras(delay: float = 1.0) -> int:
    devices = find_uvc_usb_devices()
    if not devices:
        print("No UVC USB camera devices found under /sys/bus/usb/drivers/uvcvideo.")
        return 0

    disabled = []
    try:
        for dev in devices:
            auth_path = USB_DEVICES_DIR / dev / "authorized"
            print(f"Resetting USB camera device {dev}...")
            auth_path.write_text("0\n")
            disabled.append(dev)

        time.sleep(delay)
    except PermissionError as e:
        print(
            f"Permission denied: {e}. Run with sudo (or configure a passwordless sudoers rule).",
            file=sys.stderr,
        )
        return 1
    finally:
        for dev in disabled:
            auth_path = USB_DEVICES_DIR / dev / "authorized"
            try:
                auth_path.write_text("1\n")
            except Exception as e:
                print(f"Failed to re-authorize USB device {dev}: {e}", file=sys.stderr)

    print(f"Reset {len(disabled)} USB camera device(s).")
    return 0


def main():
    sys.exit(reset_uvc_cameras())


if __name__ == "__main__":
    main()
