"""BTHome v2 advertisement payloads (https://bthome.io/format/): device info byte, then (object id, value) pairs."""
from __future__ import annotations

import struct
from dataclasses import dataclass

ENCRYPTED_FLAG = 0x01
BATTERY_PERCENT = 0x01
TEMPERATURE_HUNDREDTHS = 0x02
HUMIDITY_HUNDREDTHS = 0x03
VOLTAGE_MILLIVOLTS = 0x0C
HUMIDITY_PERCENT = 0x2E
TEMPERATURE_TENTHS = 0x45
HUNDRED = 100
TEN = 10
THOUSAND = 1000
INT16_LE = "<h"
UINT16_LE = "<H"

OBJECT_PAYLOAD_LENGTHS: dict[int, int] = {
    0x00: 1, 0x01: 1, 0x02: 2, 0x03: 2, 0x04: 3, 0x05: 3, 0x06: 2, 0x07: 2, 0x08: 2, 0x09: 1,
    0x0A: 3, 0x0B: 3, 0x0C: 2, 0x0D: 2, 0x0E: 2, 0x0F: 1, 0x10: 1, 0x11: 1, 0x12: 2, 0x13: 2,
    0x14: 2, 0x15: 1, 0x16: 1, 0x17: 1, 0x18: 1, 0x19: 1, 0x1A: 1, 0x1B: 1, 0x1C: 1, 0x1D: 1,
    0x1E: 1, 0x1F: 1, 0x20: 1, 0x21: 1, 0x22: 1, 0x23: 1, 0x24: 1, 0x25: 1, 0x26: 1, 0x27: 1,
    0x28: 1, 0x29: 1, 0x2A: 1, 0x2B: 1, 0x2C: 1, 0x2D: 1, 0x2E: 1, 0x2F: 1, 0x3A: 1, 0x3C: 2,
    0x3D: 2, 0x3E: 4, 0x3F: 2, 0x40: 2, 0x41: 2, 0x42: 3, 0x43: 2, 0x44: 2, 0x45: 2, 0x46: 1,
    0x47: 2, 0x48: 2, 0x49: 2, 0x4A: 2, 0x4B: 3, 0x4C: 4, 0x4D: 4, 0x4E: 4, 0x4F: 4, 0x50: 4,
    0x51: 2, 0x52: 2,
}


@dataclass(frozen=True)
class Reading:
    temperature_c: float | None = None
    humidity_percent: float | None = None
    battery_percent: int | None = None
    voltage_v: float | None = None


def parse_bthome(payload: bytes) -> Reading:
    """Encrypted payloads (bindkey) cannot be read and give an empty Reading."""
    if not payload or payload[0] & ENCRYPTED_FLAG:
        return Reading()
    values: dict[str, float] = {}
    position = 1
    while position < len(payload):
        object_id = payload[position]
        length = OBJECT_PAYLOAD_LENGTHS.get(object_id)
        if length is None or position + 1 + length > len(payload):
            break
        value = payload[position + 1:position + 1 + length]
        if object_id == BATTERY_PERCENT:
            values["battery"] = value[0]
        elif object_id == TEMPERATURE_HUNDREDTHS:
            values["temperature"] = struct.unpack(INT16_LE, value)[0] / HUNDRED
        elif object_id == TEMPERATURE_TENTHS:
            values["temperature"] = struct.unpack(INT16_LE, value)[0] / TEN
        elif object_id == HUMIDITY_HUNDREDTHS:
            values["humidity"] = struct.unpack(UINT16_LE, value)[0] / HUNDRED
        elif object_id == HUMIDITY_PERCENT:
            values["humidity"] = float(value[0])
        elif object_id == VOLTAGE_MILLIVOLTS:
            values["voltage"] = struct.unpack(UINT16_LE, value)[0] / THOUSAND
        position += 1 + length
    battery = values.get("battery")
    return Reading(
        temperature_c=values.get("temperature"),
        humidity_percent=values.get("humidity"),
        battery_percent=int(battery) if battery is not None else None,
        voltage_v=values.get("voltage"),
    )
