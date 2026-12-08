# ABB B23 Modbus-TCP-Simulator

Simuliert einen ABB B23 112-100 mit festen, konfigurierbaren Messwerten. Der mitgelieferte Client liest die Werte über Modbus TCP aus und zeigt sie in der Konsole an. Damit lässt sich das Auslesen auch ohne physischen Zähler testen.

## Schnellstart

Benötigt wird Python 3. Simulator und Client verwenden ausschließlich die Python-Standardbibliothek.

```bash
git clone https://github.com/SyntaxSorcerer7/modbus.git
cd modbus
python3 abb_b23_sim.py --host 127.0.0.1
```

Öffne im Projektverzeichnis ein zweites Terminal und starte den Client.

```bash
python3 client.py
```

Beide Programme verwenden standardmäßig TCP-Port `1502` und Unit-ID `1`. Wenn du `--port` oder `--unit-id` beim Simulator änderst, gib dem Client dieselben Werte mit. Der Beispielstart bindet den Simulator an die Loopback-Adresse. Beende ihn mit `Ctrl+C`.

## Messwerte und Register

Der Simulator unterstützt das Lesen von Holding-Registern mit Modbus-Funktionscode `03`. Die Adressen in der Tabelle sind die Startadressen im Modbus-Telegramm.

| Messwert | Startadresse | Option am Simulator |
| --- | --- | --- |
| Bezogene Wirkenergie (kWh) | `0x5000` | `--energy-kwh` |
| Spannung L1–L3 (V) | `0x5B00`, `0x5B02`, `0x5B04` | `--voltage-v` |
| Strom L1–L3 (A) | `0x5B0C`, `0x5B0E`, `0x5B10` | `--current-a` |
| Gesamtwirkleistung (W) | `0x5B14` | `--power-w` |
| Wirkleistung L1–L3 (W) | `0x5B16`, `0x5B18`, `0x5B1A` | `--phase-power-w` |
| Frequenz (Hz) | `0x5B2C` | `--frequency-hz` |

Bei dreiphasigen Optionen stehen die Werte in der Reihenfolge L1, L2, L3. Ohne `--power-w` summiert der Simulator die drei Phasenleistungen zur Gesamtwirkleistung. Die Werte bleiben während des Betriebs konstant.

```bash
python3 abb_b23_sim.py --host 127.0.0.1 \
  --energy-kwh 1234.56 --frequency-hz 49.95 \
  --voltage-v 231.2 232.3 233.4 --current-a 4 5 6 \
  --phase-power-w -500 1000 1500
```

`python3 abb_b23_sim.py --help` und `python3 client.py --help` zeigen alle Optionen.

## Zugriff im LAN unter macOS

```bash
./start_modbus.sh
```

Das Skript ermittelt die Adresse der Netzwerkschnittstelle der Standardroute und zeigt die Bind-Adresse, den Port und die Unit-ID an. Über `MODBUS_HOST` kannst du die Bind-Adresse vorgeben. Ist die macOS-Firewall aktiv und Python noch nicht freigegeben, versucht das Skript, eingehende Verbindungen für die verwendete Python-Installation per `sudo` zu erlauben.

Übergib dem Client auf dem zweiten Rechner die LAN-Adresse oder den Hostnamen des Macs als erstes Argument. Falls das Startskript `0.0.0.0` anzeigt, verwende die LAN-Adresse aus den macOS-Netzwerkeinstellungen.

## Ende-zu-Ende-Test

```bash
./test_modbus_e2e.sh
```

Der Test startet einen lokalen Simulator, vergleicht die ausgegebenen Messwerte mit den Sollwerten und prüft das Timeout bei einer falschen Unit-ID. Bei Bedarf lässt sich der Testport über `MODBUS_TEST_PORT` ändern. Der Standardwert ist `15020`.
