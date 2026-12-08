#!/bin/bash
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
host=127.0.0.1
port=${MODBUS_TEST_PORT:-15020}
unit_id=7

command -v python3 >/dev/null || { printf 'Python 3 wurde nicht gefunden.\n' >&2; exit 1; }
test_dir=$(mktemp -d "${TMPDIR:-/tmp}/abb-b23-e2e.XXXXXXXX")
server_pid=

cleanup() {
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        wait "$server_pid" 2>/dev/null || true
    fi
    rm -rf -- "$test_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

python3 "$project_dir/abb_b23_sim.py" --host "$host" --port "$port" --unit-id "$unit_id" \
    --energy-kwh 1234.56 --frequency-hz 49.95 \
    --voltage-v 231.2 232.3 233.4 --current-a 4 5 6 \
    --phase-power-w -500 1000 1500 >"$test_dir/server.log" 2>&1 &
server_pid=$!

for (( attempt = 0; attempt < 50; attempt++ )); do
    if grep -Fq 'ABB B23 Modbus TCP auf' "$test_dir/server.log"; then
        break
    fi
    if ! kill -0 "$server_pid" 2>/dev/null; then
        break
    fi
    sleep 0.1
done
if ! grep -Fq 'ABB B23 Modbus TCP auf' "$test_dir/server.log"; then
    printf 'Testserver konnte nicht gestartet werden.\n' >&2
    cat "$test_dir/server.log" >&2
    exit 1
fi

python3 "$project_dir/client.py" "$host" --port "$port" --unit-id "$unit_id" \
    >"$test_dir/client.out"
cat "$test_dir/client.out"

# Compare values and units independently of column padding.
awk 'NF {$1 = $1; print}' "$test_dir/client.out" >"$test_dir/actual"
cat >"$test_dir/expected" <<'EOF'
Bezogene Wirkenergie 1234,56 kWh
Gesamtwirkleistung 2000,00 W
Frequenz 49,95 Hz
Phase Spannung (V) Strom (A) Wirkleistung (W)
L1 231,2 4,00 -500,00
L2 232,3 5,00 1000,00
L3 233,4 6,00 1500,00
EOF
if ! diff -u "$test_dir/expected" "$test_dir/actual"; then
    printf 'Die angezeigten Messwerte weichen von den Sollwerten ab.\n' >&2
    exit 1
fi

status=0
python3 "$project_dir/client.py" "$host" --port "$port" --unit-id 8 --timeout 0.5 \
    >"$test_dir/wrong-unit.log" 2>&1 || status=$?
if [[ "$status" -ne 1 ]] || ! grep -Fq 'Zeitüberschreitung' "$test_dir/wrong-unit.log"; then
    printf 'Die Abfrage mit falscher Unit-ID ergab keinen Timeout wie erwartet.\n' >&2
    cat "$test_dir/wrong-unit.log" >&2
    exit 1
fi

printf '\nEnde-zu-Ende-Test bestanden: Messwerte und Timeout bei falscher Unit-ID.\n'
