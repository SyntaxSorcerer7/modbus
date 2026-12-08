#!/bin/bash
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
simulator="$project_dir/abb_b23_sim.py"
firewall=/usr/libexec/ApplicationFirewall/socketfilterfw
port=1502
unit_id=1

fail() {
    printf 'Fehler: %s\n' "$1" >&2
    exit 1
}

[[ -x "$firewall" ]] || fail 'Dieses Startskript ist für macOS vorgesehen.'
[[ -r "$simulator" ]] || fail "Python-Skript fehlt: $simulator"
command -v python3 >/dev/null || fail 'Python 3 wurde nicht gefunden.'
python_bin=$(python3 -c 'import os, sys; print(os.path.realpath(sys.executable))')

# Prefer the LAN interface used by the default route. A different interface
# can be selected explicitly with MODBUS_HOST=<LAN-IP>.
host=${MODBUS_HOST:-}
if [[ -z "$host" ]]; then
    interface=$(/sbin/route -n get default 2>/dev/null | /usr/bin/awk '$1 == "interface:" {print $2}' || true)
    if [[ -n "$interface" ]]; then
        host=$(/usr/sbin/ipconfig getifaddr "$interface" 2>/dev/null || true)
    fi
fi
if [[ -z "$host" ]]; then
    host=0.0.0.0
    printf '%s\n' 'LAN-IP konnte nicht automatisch ermittelt werden. Verwende im Client die LAN-IP aus den Netzwerkeinstellungen.'
fi

firewall_state=$(LC_ALL=C "$firewall" --getglobalstate) || fail 'Firewall-Status konnte nicht gelesen werden.'
case "$firewall_state" in
    *'State = 0'*) ;;
    *'State = 1'*)
        block_all=$(LC_ALL=C "$firewall" --getblockall) || fail 'Firewall-Modus konnte nicht gelesen werden.'
        case "$block_all" in
            *'disabled'*) ;;
            *'enabled'*) fail 'Die Firewall blockiert alle eingehenden Verbindungen. Prüfe die Firewall-Optionen in den Systemeinstellungen.' ;;
            *) fail "Unbekannter Firewall-Modus: $block_all" ;;
        esac
        app_state=$(LC_ALL=C "$firewall" --getappblocked "$python_bin" 2>&1 || true)
        if [[ "$app_state" != *'is permitted'* ]]; then
            printf 'Erlaube eingehende Verbindungen für %s in der macOS-Firewall.\n' "$python_bin"
            sudo "$firewall" --add "$python_bin"
            sudo "$firewall" --unblockapp "$python_bin"
            app_state=$(LC_ALL=C "$firewall" --getappblocked "$python_bin")
            [[ "$app_state" == *'is permitted'* ]] || fail "Python-Freigabe konnte nicht bestätigt werden: $app_state"
        fi
        ;;
    *) fail "Unbekannter Firewall-Status: $firewall_state" ;;
esac

printf 'Starte Modbus TCP auf %s, Port %s, Unit-ID %s. Beenden mit Ctrl+C.\n' "$host" "$port" "$unit_id"
exec "$python_bin" "$simulator" --host "$host" --port "$port" --unit-id "$unit_id" \
    --energy-kwh 1234.56 --voltage-v 230 231 229 --current-a 5 4 6 \
    --phase-power-w 1150 924 1374 --frequency-hz 50 --verbose
