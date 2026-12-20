"""Run one action on many of the user's thermometers: scan, connect one by one, unlock PIN, act, disconnect."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum

from bleak import BleakClient

from xiaomi_thermo_manager.activity_log import log
from xiaomi_thermo_manager.bluetooth.connection import connect, disconnect_quietly
from xiaomi_thermo_manager.bluetooth.device_information import DeviceInformation, read_device_information
from xiaomi_thermo_manager.bluetooth.scanning import scan_for_thermometers
from xiaomi_thermo_manager.fleet.registry import (
    FIRMWARE_PVVX,
    FIRMWARE_XIAOMI,
    is_owned,
    load_owned_devices,
    remember_firmware,
)
from xiaomi_thermo_manager.fleet.selection import select_by_name
from xiaomi_thermo_manager.host_system import HostSystem, current_host_system
from xiaomi_thermo_manager.pvvx.commands import Command, command_only, send_command
from xiaomi_thermo_manager.pvvx.config import read_config
from xiaomi_thermo_manager.pvvx.pin import PinStatus, PinVault

OPERATION_CONNECT_ATTEMPTS = 2
PAIRING_WAIT_SECONDS = 90.0
PAIRING_INSTRUCTIONS = {
    HostSystem.MACOS: "when macOS asks for a pairing code, type this thermometer's PIN",
    HostSystem.WINDOWS: "Windows does not ask by itself: pair it first in Settings > Bluetooth & devices > Add device "
    "and type its PIN",
    HostSystem.LINUX: "type its PIN when the system asks; without a desktop pair it first (bluetoothctl, pair <MAC>)",
}
PIN_GUARDED_STATUSES = (PinStatus.ENABLED, PinStatus.UNCONFIRMED)
ADDRESS_PREVIEW_LENGTH = 8


@dataclass(frozen=True)
class Target:
    address: str
    name: str
    rssi: int


class OperationStatus(Enum):
    DONE = "done"
    UNREACHABLE = "unreachable"
    NOT_PVVX = "not_pvvx"
    FAILED = "failed"


@dataclass(frozen=True)
class OperationResult:
    name: str
    status: OperationStatus
    detail: str


DeviceAction = Callable[[BleakClient, Target], Awaitable[str]]


class NoMatchingThermometerError(LookupError):
    pass


async def find_targets(scan_seconds: float, only: str | None = None, skip: str | None = None) -> list[Target]:
    owned = select_by_name(load_owned_devices(), only, skip)
    if not owned:
        raise NoMatchingThermometerError("no thermometer matches --only/--skip")
    log(f"targets: {', '.join(device.name for device in owned.values())}")
    log(f"scanning {scan_seconds:.0f}s...")
    found = await scan_for_thermometers(scan_seconds)
    targets = [
        Target(address, result.name, result.rssi) for address, result in found.items() if is_owned(address, owned)
    ]
    seen = {target.address.upper() for target in targets}
    missing = [
        device.name
        for device in owned.values()
        if device.address.upper() not in seen and (device.mac or "").upper() not in seen
    ]
    if missing:
        log(f"not in range: {', '.join(missing)}")
    return sorted(targets, key=lambda target: -target.rssi)


def is_pin_protected(address: str) -> bool:
    device = load_owned_devices().get(address)
    if device is None or not device.mac:
        return False
    return PinVault().status(device.mac) in PIN_GUARDED_STATUSES


async def wait_until_paired(client: BleakClient) -> None:
    """The first protected command makes the OS show its pairing dialog; give the user time to type the PIN."""
    log("  PIN protected - " + PAIRING_INSTRUCTIONS[current_host_system()])
    await send_command(
        client, command_only(Command.CONFIG), reply_to=Command.CONFIG, timeout_seconds=PAIRING_WAIT_SECONDS
    )


async def remember_versions(client: BleakClient, target: Target, information: DeviceInformation) -> None:
    """Store hardware/firmware while connected anyway."""
    try:
        version: str | None
        if information.runs_pvvx:
            # pvvx's Device Information says only "github.com/pvvx"; the real version is in its config block.
            firmware, version = FIRMWARE_PVVX, (await read_config(client)).firmware_version
        else:
            firmware, version = FIRMWARE_XIAOMI, information.firmware_revision
        remember_firmware(target.address, information.hardware_revision, firmware, version)
        log(f"  hardware {information.hardware_revision} · firmware {firmware} {version}")
    except Exception as error:
        log(f"  version read failed (ignored): {error}")


async def run_on_each(targets: list[Target], action: DeviceAction) -> list[OperationResult]:
    results: list[OperationResult] = []
    for target in targets:
        log(f"=== {target.name} ({target.address[:ADDRESS_PREVIEW_LENGTH]}, rssi {target.rssi})")
        try:
            client = await connect(target.address, attempts=OPERATION_CONNECT_ATTEMPTS)
        except Exception as error:
            log(f"  cannot connect: {error}")
            results.append(OperationResult(target.name, OperationStatus.UNREACHABLE, str(error)))
            continue
        try:
            results.append(await act_on_connected(client, target, action))
        except Exception as error:
            log(f"  FAILED: {type(error).__name__} {error}")
            results.append(OperationResult(target.name, OperationStatus.FAILED, f"{type(error).__name__}: {error}"))
        finally:
            await disconnect_quietly(client)
    log("=== summary")
    for result in results:
        log(f"  {result.name}: {result.detail if result.status == OperationStatus.DONE else result.status.value}")
    return results


async def act_on_connected(client: BleakClient, target: Target, action: DeviceAction) -> OperationResult:
    information = await read_device_information(client, target.name)
    if information.runs_pvvx and is_pin_protected(target.address):
        await wait_until_paired(client)
    await remember_versions(client, target, information)
    if not information.runs_pvvx:
        log("  not pvvx firmware - skipped")
        return OperationResult(target.name, OperationStatus.NOT_PVVX, "")
    return OperationResult(target.name, OperationStatus.DONE, await action(client, target))
