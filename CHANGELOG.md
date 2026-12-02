# Changelog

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
