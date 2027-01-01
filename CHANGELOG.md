# Changelog

## 0.4.3

- In active mode, accept only the first reply that matches the pending request type, gateway serial and message ID. Periodic broadcasts still supply the gateway serial at startup but no longer update readings or reset the five-minute reconnect timer.
- Show the number of ignored packets in `polling.stats.unmatched_packets` in downloaded diagnostics.
- Passive listening remains the default. If the adapter cannot send requests, select passive listening to keep receiving readings.
- This change isolates the source of measurements while intermittent spikes are under investigation. It does not filter values in matching replies or change existing history.

## 0.4.2

- Space the five active polling requests evenly across the selected cycle. At 3, 5 or 10 seconds, requests start about 0.6, 1 or 2 seconds apart. Slow replies delay the next request without triggering a burst of writes.
- Keep the first battery serial number, firmware version and inverter protocol received per connection. Active polling requests missing details once each, with at most one extra request per startup cycle. Passive mode sends no requests.
- This timing change targets intermittent spikes reported during active polling. Hardware verification is ongoing. Readings are not filtered and existing history is unchanged.

## 0.4.1

- Show the last packet receipt time in UTC on the Bluetooth connection entity. The live attribute is excluded from recorded attributes.
- Disable the standalone Last data received sensor by default on first registration. Existing installations retain their entity settings. Disable that sensor manually to stop its frequent Activity entries.

## 0.4.0

- Keep passive listening as the default for both new and existing installations.
- Add optional active polling in the integration settings. Choose a target cycle of 3, 5 or 10 seconds per logger. Changes take effect without reconnecting.
- Add a Refresh readings button for active polling.
- Request battery data, balance and protection, cell voltages, temperatures and MOS states sequentially. Keep listening during a temporary pause after repeated request failures.
- Report request counts, timeouts, write errors and response times in diagnostics. Count service acknowledgements separately from malformed packets.

## 0.3.0

- Update the integration icon and refresh the Ukrainian and English entity names.
- Move balance state and both cell numbers to Sensors. Use two-digit cell labels and distinguish battery health (SOH) from charge level (SOC).
- Disable the BMS fault and protection code entities by default for new devices. Add hexadecimal, binary and set bit attributes.
- Show Home Assistant receipt time for the last packet and expose the logger timestamp separately.
- Keep independent last valid balance readings across missing or invalid samples and restarts. Both entities expose the time, age and freshness of the reading.
- Add per-packet receipt times and a diagnostic history of the last 240 alarm samples.
- Reconnect after five minutes without a complete new BLE packet and record timeouts in diagnostics.

## 0.2.1

- Added an integration icon.
- The device page now describes the battery: model `B-LFP48`, serial number from the pack serial (`get_pack_sn`) and the battery firmware version. The logger serial number is still available in the last data attributes and diagnostics.
- Removed entities that carried no useful information: connection line, harness, temperature communication, heating, temperature sensor and fan faults, fan state, relay state and inverter protocol.
- The remaining alarm flag sensors are temperature warning, high voltage lock and balancing active.
- Replaced the extraction of the inverter protocol with raw payload capture in diagnostics.

## 0.2.0

- Balance state is now an enum sensor (`idle` / `balancing`); the raw value stays in the `raw_value` attribute together with `equilibrium_state`.
- New diagnostic binary sensors for the alarm packet flags: connection line, harness, temperature communication, heating, temperature sensor and fan faults, temperature warning, high voltage lock, relay, fan and balancing active.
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
