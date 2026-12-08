#!/usr/bin/env python3
"""Simulate ABB B23 112-100 measurements over Modbus TCP using Python 3."""

import argparse
import asyncio
import logging
import struct
from decimal import Decimal, InvalidOperation


FIRST_REGISTER = 0x1000
LAST_REGISTER = 0x8EFF
MBAP = struct.Struct(">HHHB")
READ_HOLDING_REGISTERS = 0x03


def decimal_value(text):
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise argparse.ArgumentTypeError("Dezimalzahl erwartet") from None
    if not value.is_finite():
        raise argparse.ArgumentTypeError("Endliche Dezimalzahl erwartet")
    return value


def as_registers(value, words, scale, signed=False):
    bits = 16 * words
    minimum = -(1 << (bits - 1)) if signed else 0
    invalid = (1 << (bits - int(signed))) - 1
    # Reserve the ABB invalid value and reject oversized inputs before scaling.
    if not Decimal(minimum) / scale <= value <= Decimal(invalid - 1) / scale:
        raise ValueError(f"Wert {value} außerhalb des darstellbaren Bereichs")
    raw = round(value * scale)
    return struct.unpack(f">{words}H", raw.to_bytes(words * 2, "big", signed=signed))


def make_registers(args):
    registers = [0xFFFF] * (LAST_REGISTER - FIRST_REGISTER + 1)

    def store(address, words):
        offset = address - FIRST_REGISTER
        registers[offset:offset + len(words)] = words

    # Unavailable signed energy totals and instantaneous power values.
    for address in (0x5008, 0x5014, 0x5020):
        store(address, (0x7FFF, 0xFFFF, 0xFFFF, 0xFFFF))
    for address in range(0x5B14, 0x5B2C, 2):
        store(address, (0x7FFF, 0xFFFF))
    for address in range(0x5B3A, 0x5B3E):
        store(address, (0x7FFF,))

    def measurement(option, address, value, words, scale, signed=False):
        try:
            store(address, as_registers(value, words, scale, signed))
        except ValueError as exc:
            raise ValueError(f"{option}: {exc}") from exc

    measurement("--energy-kwh", 0x5000, args.energy_kwh, 4, 100)
    measurement("--frequency-hz", 0x5B2C, args.frequency_hz, 1, 100)
    for phase in range(3):
        measurement("--voltage-v", 0x5B00 + 2 * phase, args.voltage_v[phase], 2, 10)
        measurement("--current-a", 0x5B0C + 2 * phase, args.current_a[phase], 2, 100)
        measurement("--phase-power-w", 0x5B16 + 2 * phase,
                    args.phase_power_w[phase], 2, 100, signed=True)
    total_power = args.power_w if args.power_w is not None else sum(args.phase_power_w)
    measurement("--power-w", 0x5B14, total_power, 2, 100, signed=True)
    return registers


def respond(pdu, registers):
    function = pdu[0]
    if function != READ_HOLDING_REGISTERS:
        return bytes((function | 0x80, 0x01))
    if len(pdu) != 5:
        return bytes((0x83, 0x03))
    address, count = struct.unpack_from(">HH", pdu, 1)
    logging.debug("FC03 Start=0x%04X Anzahl=%d", address, count)
    if not 1 <= count <= 125:
        return bytes((0x83, 0x03))
    if address < FIRST_REGISTER or address + count - 1 > LAST_REGISTER:
        return bytes((0x83, 0x02))
    start = address - FIRST_REGISTER
    return bytes((function, count * 2)) + struct.pack(
        f">{count}H", *registers[start:start + count]
    )


async def handle_client(reader, writer, unit_id, registers):
    try:
        while True:
            header = await reader.readexactly(MBAP.size)
            transaction, protocol, length, unit = MBAP.unpack(header)
            if protocol != 0 or not 2 <= length <= 254:
                break
            pdu = await reader.readexactly(length - 1)
            if unit != unit_id:
                logging.debug("Anfrage an Unit-ID %d ignoriert (erwartet %d)", unit, unit_id)
                continue
            response = respond(pdu, registers)
            writer.write(MBAP.pack(transaction, 0, len(response) + 1, unit) + response)
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass


async def serve(args, registers):
    async def client_connected(reader, writer):
        await handle_client(reader, writer, args.unit_id, registers)

    server = await asyncio.start_server(client_connected, args.host, args.port)
    async with server:
        logging.info("ABB B23 Modbus TCP auf %s:%d, Unit-ID %d",
                     args.host, args.port, args.unit_id)
        await server.serve_forever()


def main():
    parser = argparse.ArgumentParser(
        description="ABB B23 112-100 mit festen Messwerten über Modbus TCP simulieren.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("--host", default="0.0.0.0", help="Lokale Bind-Adresse")
    parser.add_argument("--port", type=int, default=1502, help="TCP-Port")
    parser.add_argument("--unit-id", type=int, default=1, help="Modbus-Geräteadresse")
    parser.add_argument("--energy-kwh", type=decimal_value, default="1234.56",
                        help="Bezogene Wirkenergie in kWh")
    parser.add_argument("--voltage-v", nargs=3, type=decimal_value, metavar=("L1", "L2", "L3"),
                        default=(230, 230, 230), help="Spannungen gegen N in V")
    parser.add_argument("--current-a", nargs=3, type=decimal_value, metavar=("L1", "L2", "L3"),
                        default=(5, 5, 5), help="Ströme in A")
    parser.add_argument("--phase-power-w", nargs=3, type=decimal_value,
                        metavar=("L1", "L2", "L3"), default=(1150, 1150, 1150),
                        help="Wirkleistungen in W")
    parser.add_argument("--power-w", type=decimal_value,
                        help="Gesamtwirkleistung in W, sonst Summe der Phasenwerte")
    parser.add_argument("--frequency-hz", type=decimal_value, default="50", help="Frequenz in Hz")
    parser.add_argument("--verbose", action="store_true", help="Modbus-Leseanfragen protokollieren")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port muss zwischen 1 und 65535 liegen")
    if not 1 <= args.unit_id <= 247:
        parser.error("--unit-id muss zwischen 1 und 247 liegen")
    try:
        registers = make_registers(args)
    except ValueError as exc:
        parser.error(str(exc))

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(message)s")
    try:
        asyncio.run(serve(args, registers))
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        parser.exit(1, f"TCP-Server konnte nicht gestartet werden: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
