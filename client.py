#!/usr/bin/env python3
"""Read and display ABB B23 measurements over Modbus TCP."""

import argparse
import math
import socket
import struct
from decimal import Decimal


MBAP = struct.Struct(">HHHB")
READ_HOLDING_REGISTERS = 0x03
ENERGY_ADDRESS = 0x5000
INSTANT_ADDRESS = 0x5B00
FREQUENCY_ADDRESS = 0x5B2C


class ModbusError(Exception):
    pass


def receive_exact(connection, size):
    data = bytearray()
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        if not chunk:
            raise ModbusError("Die Gegenstelle hat die Verbindung vorzeitig geschlossen.")
        data.extend(chunk)
    return data


def read_registers(connection, transaction, unit, start, count):
    request = struct.pack(">BHH", READ_HOLDING_REGISTERS, start, count)
    connection.sendall(MBAP.pack(transaction, 0, len(request) + 1, unit) + request)
    reply_id, protocol, length, reply_unit = MBAP.unpack(receive_exact(connection, MBAP.size))
    if (reply_id, protocol, reply_unit) != (transaction, 0, unit) or not 2 <= length <= 254:
        raise ModbusError(f"Ungültiger Modbus-TCP-Header für Register 0x{start:04X}.")

    reply = receive_exact(connection, length - 1)
    if len(reply) == 2 and reply[0] == (READ_HOLDING_REGISTERS | 0x80):
        raise ModbusError(f"Modbus-Fehler 0x{reply[1]:02X} beim Lesen ab 0x{start:04X}.")
    if len(reply) != 2 + 2 * count or tuple(reply[:2]) != (READ_HOLDING_REGISTERS, 2 * count):
        raise ModbusError(f"Ungültige Registerdaten ab 0x{start:04X}.")
    return reply[2:]


def format_value(data, offset, words, places, signed=False):
    start = offset * 2
    raw = int.from_bytes(data[start:start + words * 2], "big", signed=signed)
    invalid = (1 << (words * 16 - int(signed))) - 1
    if raw == invalid:
        return "—"
    value = Decimal(raw).scaleb(-places)
    return f"{value:.{places}f}".replace(".", ",")


def show_measurements(energy, instant):
    for label, value, unit in (
        ("Bezogene Wirkenergie", format_value(energy, 0, 4, 2), "kWh"),
        ("Gesamtwirkleistung", format_value(instant, 0x14, 2, 2, signed=True), "W"),
        ("Frequenz", format_value(instant, FREQUENCY_ADDRESS - INSTANT_ADDRESS, 1, 2), "Hz"),
    ):
        print(f"{label:<22} {value:>12} {unit}")

    print(f"\n{'Phase':<6} {'Spannung (V)':>14} {'Strom (A)':>12} {'Wirkleistung (W)':>18}")
    for phase in range(3):
        offset = 2 * phase
        voltage = format_value(instant, offset, 2, 1)
        current = format_value(instant, 0x0C + offset, 2, 2)
        power = format_value(instant, 0x16 + offset, 2, 2, signed=True)
        print(f"L{phase + 1:<5} {voltage:>14} {current:>12} {power:>18}")


def main():
    parser = argparse.ArgumentParser(description="ABB B23 über Modbus TCP auslesen.")
    parser.add_argument("host", nargs="?", default="127.0.0.1", help="IP-Adresse oder Hostname")
    parser.add_argument("--port", type=int, default=1502, help="TCP-Port (Standard 1502)")
    parser.add_argument("--unit-id", type=int, default=1, help="Modbus-Geräteadresse (Standard 1)")
    parser.add_argument("--timeout", type=float, default=3, help="Timeout in Sekunden (Standard 3)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port muss zwischen 1 und 65535 liegen")
    if not 1 <= args.unit_id <= 247:
        parser.error("--unit-id muss zwischen 1 und 247 liegen")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout muss eine positive, endliche Zahl sein")

    try:
        with socket.create_connection((args.host, args.port), timeout=args.timeout) as connection:
            energy = read_registers(connection, 1, args.unit_id, ENERGY_ADDRESS, 4)
            instant = read_registers(connection, 2, args.unit_id, INSTANT_ADDRESS,
                                     FREQUENCY_ADDRESS - INSTANT_ADDRESS + 1)
    except socket.timeout:
        parser.exit(1, f"Zeitüberschreitung bei {args.host}:{args.port} (Unit-ID {args.unit_id}).\n")
    except OverflowError:
        parser.error("--timeout ist zu groß")
    except (ModbusError, OSError) as exc:
        parser.exit(1, f"Modbus-Abfrage bei {args.host}:{args.port} fehlgeschlagen: {exc}\n")

    show_measurements(energy, instant)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
