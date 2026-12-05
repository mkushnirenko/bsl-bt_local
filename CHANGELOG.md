# Changelog

## 0.2.0

- Balance state is now an enum sensor (`idle` / `balancing`); the raw value stays in the `raw_value` attribute together with `equilibrium_state`.
- New diagnostic binary sensors for the alarm packet flags: connection line, harness, temperature communication, heating, temperature sensor and fan faults, temperature warning, high voltage lock, relay, fan, balancing active and the LTC6803 chips (the LTC6803 sensors are disabled by default).
- `get_pack_sn`, `get_version` and `get_inverter_protocol` packets are now parsed into pack serial number, firmware version and inverter protocol sensors. The firmware version is also shown on the device page. The reply format is not confirmed on hardware, so extraction is best effort.
- Diagnostics now include the raw payloads of device information and unknown packets.

### Fixes

- The maximum cell index sensor had no icon because the icon does not exist in MDI. The minimum and maximum cell index sensors now use down/up arrow icons.

## 0.1.0

- Initial HACS-ready custom integration.
- Automatic Bluetooth discovery by BSL service UUID and `wl1001_*` local name.
- Manual device selection and manual address entry.
- Persistent BLE connection with automatic reconnect and exponential backoff.
- Fragmented and concatenated JSON notification reassembly with duplicate suppression.
- Sensors for battery SOC, SOH, voltage, current, power, capacity, temperatures, 16 cell voltages, cell extremes, temperatures T1-T4, fault/protection/balance state and last packet time.
- Binary sensors for charge/discharge MOS state and Bluetooth connectivity.
- Diagnostics with parser statistics, packet counters and raw alarm data.
- English and Ukrainian translations.
