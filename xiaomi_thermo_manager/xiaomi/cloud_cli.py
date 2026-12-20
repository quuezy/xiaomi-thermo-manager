"""xiaomi_cloud.py login | devices [--secrets] | logout"""
from __future__ import annotations

import json
import subprocess
import sys
import webbrowser
from dataclasses import asdict

from pvvx_fleet.xiaomi.cloud import QrLoginPrompt, XiaomiCloud

MASK = "***"
SECRETS_FLAG = "--secrets"
MACOS = "darwin"


def open_qr(prompt: QrLoginPrompt) -> None:
    print("Scan the QR code with the Mi Home app (Profile -> scanner, top right).")
    print(f"QR: {prompt.image_path}\nor open on the phone: {prompt.login_url}", flush=True)
    if sys.platform == MACOS:
        subprocess.run(["open", str(prompt.image_path)], check=False)
    else:
        webbrowser.open(prompt.image_path.as_uri())


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "devices"
    if command == "login":
        XiaomiCloud().login_with_qr(open_qr)
        print("Logged in, session stored in the keyring.")
    elif command == "logout":
        XiaomiCloud.logout()
        print("logged out")
    elif command == "devices":
        devices = XiaomiCloud().ble_devices()
        show_secrets = SECRETS_FLAG in sys.argv
        for device in devices:
            fields = asdict(device)
            if not show_secrets:
                fields["token"] = MASK if device.token else None
                fields["bindkey"] = MASK if device.bindkey else None
            print(json.dumps(fields))
        if not devices:
            print("no BLE devices in Mi Home account")
    else:
        print(__doc__)
