# BSL-BT Local

Local Home Assistant integration for BSL B-LFP48 batteries equipped with a WL1001-WB-GPS Bluetooth logger. The integration connects directly to the logger over BLE, subscribes to its JSON notifications and exposes battery data without any cloud service.

The integration listens by default. Optional active polling requests battery readings and retrieves device information once per connection. It never changes battery settings or controls the battery.

[![Open Marketplace repository on My Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=mkushnirenko&repository=bsl-bt_local&category=integration)
[![Open HACS repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mkushnirenko&repository=bsl-bt_local&category=integration)
[![Add integration to My Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=bsl_bt_local)

> Independent community project, not affiliated with or endorsed by BSL BATT. All trademarks belong to their respective owners. Use at your own risk.

## Features

- Automatic Bluetooth discovery by the BSL service UUIDs (`000000ff-...` and `000000ee-...`) and by the `wl1001_*` local name.
- Fallback to a discovered-device picker or manual Bluetooth address entry.
- One persistent BLE connection per logger with automatic reconnect and exponential backoff.
- Reassembly of fragmented and concatenated JSON notifications, including binary prefixes and duplicate suppression.
- Battery, cell, temperature, MOS, alarm and connectivity entities.
- Diagnostics download with parser statistics and raw packet information.
- English and Ukrainian translations.

## Requirements

- Home Assistant 2024.8 or newer. The integration icon is shipped in the `brand` folder and is shown only by Home Assistant versions that support local brand images.
- A working Bluetooth adapter, Bluetooth proxy or remote adapter that supports active connections.
- The battery logger powered on and within Bluetooth range.
- Home Assistant must be able to establish an outgoing BLE connection. Passive-only advertisements are not sufficient.

## Installation

### Marketplace (Home Assistant 2026.11 and newer)

1. Go to **Settings → Marketplace**.
2. Select **Add from link** and enter `mkushnirenko/bsl-bt_local`.
3. Open the repository in the list and select **Install**.
4. Go to **Settings → Devices & services → Add integration** and search for **BSL-BT Local**.

### HACS (Home Assistant 2026.10 and older)

1. Open HACS, choose **Integrations**, then the three-dot menu and **Custom repositories**.
2. Add `https://github.com/mkushnirenko/bsl-bt_local` with category **Integration**.
3. Install **BSL-BT Local** and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and search for **BSL-BT Local**.

### Manual

Copy the `custom_components/bsl_bt_local` directory into your Home Assistant `config/custom_components/` directory and restart Home Assistant.

The Home Assistant domain and folder must be `bsl_bt_local` because hyphens are not valid in integration domains. The repository itself is called `bsl-bt_local`.

## Configuration

The logger is normally discovered automatically. A discovered device only needs confirmation.

If automatic discovery does not show the device, open the integration manually and either:

- select the logger from the list of connectable Bluetooth devices, or
- enter its Bluetooth MAC address or UUID.

The integration validates that the device exposes the expected BSL service and data characteristic before creating the config entry.

### Update mode

Open **Settings → Devices & services → BSL-BT Local → Configure** for the relevant logger.

- **Passive listening** is the default. The integration receives Bluetooth notifications, usually once a minute, without sending data requests.
- **Active polling** only updates sensors from the first reply matching the current request, gateway serial and message ID (`mi`). On the next screen, choose **3, 5 or 10 seconds** between cycle starts. The suggested interval is 5 seconds. Changes apply without a restart.

Replies and periodic broadcasts share one Bluetooth subscription. Active polling uses a broadcast to learn the gateway serial after connecting. This can take about a minute. Broadcast readings are ignored. Each cycle requests battery readings, protection and balance, cell voltages, temperatures and MOS states in sequence.

The five readings are requested at equal intervals. At the 3-second setting, requests start 600 ms apart. Each of the first three cycles can include one extra request for missing device information, extending that cycle by 600 ms at this setting. The integration waits for each reply or timeout before sending the next request. Slow replies can extend a cycle without causing a burst of catch-up requests. **Refresh readings** brings the next cycle forward while preserving the spacing within the current cycle.

The adapter must support GATT writes with response on FF01. If writes are unavailable, select passive listening to receive readings. After three consecutive failures, the integration pauses polling for 60 seconds without switching modes. In the downloaded diagnostics, `polling.stats.unmatched_packets` counts packets ignored in active mode, including broadcasts and late replies.

## Entities

### Sensors

| Entity | Unit | Notes |
| --- | --- | --- |
| State of charge (SOC) | % | `RackSOC` |
| State of health (SOH) | % | `RackSOH` |
| Battery voltage | V | `RackTotalVoltage` |
| Battery current | A | Positive = charging, negative = discharging |
| Battery power | W | Voltage × current, keeps the sign |
| Remaining capacity | Ah | `remain_capacity` |
| Full capacity | Ah | `capacity` |
| BMS board temperature | °C | `boardTemp` |
| Ambient temperature | °C | `envTemp` |
| Cell 01–16 voltage | V | `V1`-`V16`, converted from mV |
| Minimum cell voltage | V | Lowest cell value |
| Maximum cell voltage | V | Highest cell value |
| Cell voltage delta | mV | Maximum minus minimum |
| Cell number with lowest voltage | - | Lowest cell number in case of a tie |
| Cell number with highest voltage | - | Lowest cell number in case of a tie |
| Temperature sensor T1–T4 | °C | `T1`-`T4` |
| BMS fault code | - | Disabled by default, raw `fault` value |
| BMS protection code | - | Disabled by default, raw value |
| Balance state | - | `idle` or `balancing`. Raw `balance` and `EquilibriumState` values are attributes |
| Battery serial number | - | Diagnostic, from the `get_pack_sn` message |
| Firmware version | - | Diagnostic, from the `get_version` message and also shown on the device page |
| Last data received | timestamp | Disabled by default. Shows the Home Assistant receipt time. The logger time is available as `logger_packet_at` when provided. |

### Binary sensors

| Entity | Notes |
| --- | --- |
| Bluetooth connection | Always available. Shows the BLE link state and the latest Home Assistant receipt time in `last_packet_at` (UTC). |
| Charge MOS | Diagnostic; raw `chargeSw` value is an attribute |
| Discharge MOS | Diagnostic; raw `dischargeSw` value is an attribute |
| Temperature warning | Diagnostic problem sensor from the alarm packet |
| Overvoltage lockout | Diagnostic problem sensor from the alarm packet |
| BMS balancing flag | Diagnostic; alarm packet `EquilibriumState` flag |

The device page describes the battery: model `B-LFP48`, the pack serial number and the battery firmware version. The logger serial number is available in the attributes of **Last data received** and in diagnostics.

Balance state and both cell numbers appear under Sensors. The two BMS code entities are disabled by default on first registration. Existing devices keep their current settings. Both codes expose the raw value, hexadecimal and binary representations and zero-based set bit positions for non-negative integers. The 16 cell voltage entities are created even when fewer cells report data. Missing cells remain unknown.

## Data semantics and limitations

- `Current` is treated as positive while charging and negative while discharging, based on the observed BSL payload.
- Percent values are passed through without rescaling.
- Cell voltages are converted from millivolts to volts.
- Cell voltage delta is exposed in millivolts to preserve integer precision.
- The `mosStatus` values `chargeSw` and `dischargeSw` are mapped as `1 = on`, `0 = off`. The exact polarity still needs confirmation on real hardware.
- The `fault` value is exposed as a raw integer and as a list of set bit positions. The meaning of individual bits is not claimed until it is confirmed for this logger.
- `protection` is exposed as a raw value. `balance` is shown as `balancing` when it is non-zero and `idle` otherwise; the meaning of non-zero values is not confirmed. `EquilibriumState` is exposed as a flag. Their semantics are firmware-dependent.
- Active polling requests the firmware version, battery serial number and inverter protocol at most once each per BLE connection. Manual refreshes and settings changes do not repeat these requests. In passive mode the logger sends device information about every 25 minutes. Both modes keep the first available value for each item until the next connection.
- GPS data from `LocationReport` is parsed for diagnostics but is not exposed as sensors.
- `get_pack_sn` and `get_version` messages are used for the pack serial number and firmware version. The raw payload of `get_inverter_protocol` is kept only in diagnostics.
- Other unknown packet identifiers are counted and shown in the last-packet attributes and diagnostics rather than being treated as errors. Their latest raw payloads are also stored in diagnostics (`raw_payloads`).

### Balance and data freshness

Open **Bluetooth connection** to see **Last data received (UTC)**. The live attribute keeps the last receipt time when the logger disconnects. The separate **Last data received** sensor is optional. When upgrading, disable it in its entity settings to stop frequent Activity entries. Keep it enabled if your automations depend on it.

The logger sets the passive reporting interval. After five minutes without a packet accepted in the selected mode, the integration reconnects automatically. A missing balance field alone does not trigger a reconnect.

**Balance state** uses `balance` and **BMS balancing flag** uses `EquilibriumState` independently. Both accept numbers, numeric strings, booleans and explicit text pairs such as `on/off`, `true/false`, `yes/no`, `active/inactive` and `balancing/idle`. A missing or invalid field keeps the last valid value. Before the first valid reading the state is unknown.

- Check `last_valid_at` (UTC) and `age_seconds` (at the last update). `cached` marks a retained value. `stale` marks readings at least five minutes old or restored at startup. For automations that require fresh data, check that both flags are false.
- The two readings and their receipt times are stored locally per logger and restored after a restart. Removing the integration entry deletes its saved readings.
- **Last data received** includes `last_received_by_identifier` with Home Assistant receipt times in UTC. Diagnostics include these times under `packets`, the last 240 alarm samples for this session in `balance.history`, and timeout details in `bluetooth`.

## Troubleshooting

### The device is not discovered

- Confirm the logger is powered on and in range.
- Check that the Bluetooth adapter or proxy supports active connections.
- Open the integration manually and select the device from the list, or enter its MAC address/UUID.
- Look for the `wl1001_*` name or the `000000ff-...` or `000000ee-...` service UUID in Bluetooth advertisements.

### The integration connects but no values appear

- Download diagnostics and check `parser.stats`, `packets.unknown_identifiers`, `state.raw_payloads` and the last packet time.
- Some devices advertise the service but require a vendor-specific start command. This integration intentionally does not send unknown write commands.
- Enable debug logging for `custom_components.bsl_bt_local` and inspect the notification logs.

### Values stop updating

- Verify the Bluetooth connection binary sensor.
- Move the logger closer to the adapter or proxy.
- Restart the integration or Home Assistant.
- Check for Bluetooth adapter errors in the Home Assistant logs.

## Privacy

All processing is local. The integration does not contact any cloud service and does not require an account. Bluetooth addresses and packet data are only used locally and are included in user-initiated diagnostics. The diagnostics file contains the Bluetooth address and the logger and battery serial numbers, so review it before sharing it publicly.

## Development

```bash
py -3.11 -m pip install pytest
py -3.11 -m pytest
```

The parser and state modules are deliberately free of Home Assistant imports so they can be tested without a running Home Assistant instance.

## Disclaimer

This is an independent community project. It is not affiliated with or endorsed by BSL BATT. Battery behavior and BLE payload formats may differ between firmware versions. Use at your own risk.

## License

MIT

---

# BSL-BT Local (Українська)

Локальна інтеграція Home Assistant для акумуляторів BSL B-LFP48 з Bluetooth-логером WL1001-WB-GPS. Інтеграція підключається до логера напряму через BLE, підписується на JSON-повідомлення та показує дані акумулятора без хмарних сервісів.

За замовчуванням інтеграція лише отримує дані. У режимі активного опитування вона запитує показники акумулятора та один раз за підключення отримує відомості про пристрій. Інтеграція не змінює налаштування акумулятора й не керує ним.

[![Open Marketplace repository on My Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=mkushnirenko&repository=bsl-bt_local&category=integration)
[![Open HACS repository on My Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mkushnirenko&repository=bsl-bt_local&category=integration)
[![Add integration to My Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=bsl_bt_local)

> Незалежний проєкт спільноти, не пов’язаний із BSL BATT і не підтриманий нею. Усі торгові марки належать їхнім власникам. Використовуйте на власний ризик.

## Можливості

- Автоматичне виявлення за UUID сервісів BSL (`000000ff-...` та `000000ee-...`) і локальним ім'ям `wl1001_*`.
- Резервний вибір виявленого пристрою або ручне введення Bluetooth-адреси.
- Одне постійне BLE-з'єднання на логер з автоматичним перепідключенням та експоненційною затримкою.
- Складання фрагментованих і послідовних JSON-повідомлень, відсіювання дублікатів.
- Сенсори акумулятора, комірок, температур, MOS, аварій і стану з'єднання.
- Діагностика зі статистикою парсера та сирими даними пакетів.
- Англійська та українська локалізації.

## Вимоги

- Home Assistant 2024.8 або новіший. Іконка інтеграції постачається в теці `brand` і відображається лише у версіях Home Assistant, що підтримують локальні брендові зображення.
- Робочий Bluetooth-адаптер, Bluetooth-проксі або віддалений адаптер із підтримкою активних підключень.
- Увімкнений логер у зоні дії Bluetooth.
- Home Assistant має мати можливість встановлювати вихідне BLE-з'єднання. Лише пасивні рекламні пакети не підходять.

## Встановлення

### Marketplace (Home Assistant 2026.11 і новіші)

1. Перейдіть у **Налаштування → Marketplace**.
2. Виберіть **Add from link** і введіть `mkushnirenko/bsl-bt_local`.
3. Відкрийте репозиторій у списку та виберіть **Install**.
4. Перейдіть у **Налаштування → Пристрої та служби → Додати інтеграцію** і знайдіть **BSL-BT Local**.

### HACS (Home Assistant 2026.10 і старіші)

1. Відкрийте HACS, розділ **Інтеграції**, меню з трьома крапками → **Custom repositories**.
2. Додайте `https://github.com/mkushnirenko/bsl-bt_local` з категорією **Integration**.
3. Встановіть **BSL-BT Local** і перезапустіть Home Assistant.
4. Перейдіть у **Налаштування → Пристрої та служби → Додати інтеграцію** і знайдіть **BSL-BT Local**.

### Вручну

Скопіюйте теку `custom_components/bsl_bt_local` у `config/custom_components/` вашого Home Assistant і перезапустіть Home Assistant.

Домен і тека інтеграції мають бути саме `bsl_bt_local`, оскільки дефіси в доменах Home Assistant недопустимі. Сам репозиторій називається `bsl-bt_local`.

## Налаштування

Зазвичай логер виявляється автоматично, і достатньо підтвердити додавання.

Якщо автоматичне виявлення не спрацювало, відкрийте інтеграцію вручну та:

- виберіть логер зі списку доступних для підключення Bluetooth-пристроїв, або
- введіть його MAC-адресу чи UUID.

Перед створенням запису інтеграція перевіряє, чи пристрій надає очікуваний сервіс і характеристику даних BSL.

### Режим отримання даних

Відкрийте **Налаштування → Пристрої та служби → BSL-BT Local → Налаштувати** для потрібного логера.

- **Пасивне отримання** увімкнено за замовчуванням. Інтеграція отримує Bluetooth-повідомлення, зазвичай раз на хвилину, без додаткових запитів.
- **Активне опитування** оновлює показники лише за першою відповіддю, у якій збігаються тип поточного запиту, серійний номер логера й ідентифікатор повідомлення (`mi`). На наступному екрані виберіть інтервал між початками циклів у **3, 5 або 10 секунд**. Початкове значення — 5 секунд. Зміни діють без перезапуску.

Відповіді та періодичні повідомлення надходять через одну підписку Bluetooth. В активному режимі інтеграція дізнається серійний номер логера з періодичного повідомлення після підключення. Це може зайняти близько хвилини. Показники з таких повідомлень ігноруються. Кожен цикл послідовно запитує показники акумулятора, стан захисту й балансування, напруги комірок, температури та стан MOS.

Інтеграція рівномірно розподіляє п’ять запитів у часі. За інтервалу 3 секунди запити починаються з кроком 600 мс. У кожному з перших трьох циклів можливий один додатковий запит відомостей про пристрій. За такого налаштування він подовжує цикл на 600 мс. Перед кожним наступним запитом інтеграція чекає на відповідь або завершення часу очікування. Якщо відповідь затримується, цикл може тривати довше. Пропущені запити не накопичуються. Кнопка **Оновити показники** запускає наступний цикл раніше, зберігаючи паузи між запитами поточного циклу.

Адаптер має підтримувати запис у характеристику FF01 з підтвердженням. Якщо запис недоступний, виберіть пасивне отримання даних. Після трьох невдалих запитів поспіль інтеграція призупиняє опитування на 60 секунд без зміни режиму. У завантаженій діагностиці лічильник `polling.stats.unmatched_packets` показує кількість проігнорованих в активному режимі пакетів, зокрема періодичних повідомлень і запізнілих відповідей.

## Сутності

### Сенсори

| Сутність | Одиниця | Примітки |
| --- | --- | --- |
| Рівень заряду (SOC) | % | `RackSOC` |
| Стан акумулятора (SOH) | % | `RackSOH` |
| Напруга акумулятора | В | `RackTotalVoltage` |
| Струм акумулятора | А | Додатний = заряджання, від'ємний = розряджання |
| Потужність акумулятора | Вт | Напруга × струм, зі знаком |
| Залишкова ємність | А·год | `remain_capacity` |
| Повна ємність | А·год | `capacity` |
| Температура плати BMS | °C | `boardTemp` |
| Температура довкілля | °C | `envTemp` |
| Напруга комірок 01–16 | В | `V1`-`V16`, перерахунок з мВ |
| Мінімальна напруга комірки | В | Найнижча комірка |
| Максимальна напруга комірки | В | Найвища комірка |
| Різниця напруг комірок | мВ | Максимум мінус мінімум |
| Номер комірки з мінімальною напругою | - | За однакової напруги вибирається найменший номер |
| Номер комірки з максимальною напругою | - | За однакової напруги вибирається найменший номер |
| Температура датчика T1–T4 | °C | `T1`-`T4` |
| Код несправності BMS | - | Вимкнено за замовчуванням, сире значення `fault` |
| Код захисту BMS | - | Вимкнено за замовчуванням, сире значення |
| Стан балансування | - | `idle` або `balancing`. Сирі значення `balance` і `EquilibriumState` в атрибутах |
| Серійний номер акумулятора | - | Діагностика, з повідомлення `get_pack_sn` |
| Версія прошивки | - | Діагностика, з повідомлення `get_version`. Також відображається на сторінці пристрою |
| Час отримання останніх даних | час | Вимкнено за замовчуванням. Час отримання пакета в Home Assistant. Мітка часу логера доступна в атрибуті `logger_packet_at`, якщо вона є в пакеті. |

### Бінарні сенсори

| Сутність | Примітки |
| --- | --- |
| З'єднання Bluetooth | Завжди доступне. Показує стан BLE-з’єднання й час отримання останнього пакета в Home Assistant в атрибуті `last_packet_at` (UTC). |
| MOS заряду | Діагностика; сире значення `chargeSw` в атрибутах |
| MOS розряду | Діагностика; сире значення `dischargeSw` в атрибутах |
| Температурне попередження | Діагностичний сенсор проблеми з пакета аварій |
| Блокування через перенапругу | Діагностичний сенсор проблеми з пакета аварій |
| Прапорець балансування BMS | Діагностика; прапорець `EquilibriumState` з пакета аварій |

Сторінка пристрою описує акумулятор моделі `B-LFP48` та показує його серійний номер і версію прошивки. Серійний номер логера доступний в атрибутах **Час отримання останніх даних** та в діагностиці.

Стан балансування й номери комірок із мінімальною та максимальною напругою відображаються в розділі «Сенсори». Обидва коди BMS вимкнено за замовчуванням під час першої реєстрації. Наявні пристрої зберігають поточні налаштування. Для невід’ємних цілих кодів в атрибутах доступні шістнадцяткове та двійкове представлення і номери встановлених бітів, починаючи з нуля.

## Семантика даних і обмеження

- `Current` вважається додатним під час заряджання та від'ємним під час розряджання.
- Відсотки передаються без перерахунку.
- Напруги комірок перераховуються з мілівольт у вольти.
- Різниця напруг комірок показується в мілівольтах для збереження точності.
- Значення `chargeSw` і `dischargeSw` відображаються як `1 = увімкнено`, `0 = вимкнено`. Точна полярність ще потребує перевірки на реальному пристрої.
- `fault` показується як сире ціле число та список встановлених бітів. Значення окремих бітів не трактується без підтвердження.
- `protection` показується як сире значення. `balance` показується як `balancing`, якщо воно не нульове, і `idle` в іншому випадку; значення ненульових варіантів не підтверджене. `EquilibriumState` показується як прапорець.
- В активному режимі інтеграція запитує версію прошивки, серійний номер акумулятора та протокол інвертора щонайбільше один раз за кожне BLE-з’єднання. Ручне оновлення та зміна налаштувань не повторюють ці запити. У пасивному режимі логер сам надсилає відомості про пристрій приблизно раз на 25 хвилин. В обох режимах інтеграція зберігає перше отримане значення кожного параметра до наступного підключення.
- GPS з `LocationReport` розбирається для діагностики, але не виноситься в сенсори.
- Повідомлення `get_pack_sn` і `get_version` використовуються для серійного номера батареї та версії прошивки. Сирий вміст `get_inverter_protocol` зберігається лише в діагностиці.
- Інші невідомі ідентифікатори пакетів підраховуються та показуються в атрибутах останнього пакета й діагностиці. Їхній останній сирий вміст також зберігається в діагностиці (`raw_payloads`).

### Балансування та актуальність даних

Відкрийте **З'єднання Bluetooth**, щоб переглянути атрибут **Час отримання останніх даних (UTC)**. Останній час залишається доступним і після розриву з’єднання. Після оновлення можна вимкнути окремий сенсор **Час отримання останніх даних** у налаштуваннях цієї сутності, щоб прибрати часті записи з «Активності». Залиште його ввімкненим, якщо він потрібен автоматизаціям.

Частоту передавання даних у пасивному режимі визначає логер. Якщо протягом п’яти хвилин інтеграція не прийняла жодного пакета у вибраному режимі, вона автоматично перепідключається. Відсутність лише поля балансування не спричиняє перепідключення.

**Стан балансування** використовує `balance`, а **Прапорець балансування BMS** — `EquilibriumState`. Обидва поля обробляються незалежно. Підтримуються числа, числові рядки, логічні значення та текстові пари `on/off`, `true/false`, `yes/no`, `active/inactive` і `balancing/idle`. Якщо поле відсутнє або некоректне, сенсор зберігає останнє коректне значення. До першого коректного показання стан невідомий.

- Перевірте `last_valid_at` (час у UTC) і `age_seconds` (вік даних на момент оновлення). Ознака `cached` вказує на збережене значення, а `stale` — на дані віком від п’яти хвилин або відновлені після запуску. Для автоматизацій, що потребують свіжих даних, перевіряйте, щоб обидві ознаки мали значення `false`.
- Обидва показання й час їх отримання зберігаються локально для кожного логера та відновлюються після перезапуску. Видалення запису інтеграції видаляє збережені показання.
- **Час отримання останніх даних** має атрибут `last_received_by_identifier` із часом отримання кожного типу пакета в Home Assistant (UTC). У діагностиці цей час є в розділі `packets`, останні 240 повідомлень про балансування за поточний сеанс — у `balance.history`, а дані про перепідключення за тайм-аутом — у `bluetooth`.

## Діагностика проблем

### Пристрій не виявляється

- Переконайтеся, що логер увімкнений і в зоні дії.
- Перевірте, чи Bluetooth-адаптер або проксі підтримує активні підключення.
- Відкрийте інтеграцію вручну та виберіть пристрій зі списку або введіть MAC-адресу/UUID.
- Шукайте ім'я `wl1001_*` або UUID сервісу `000000ff-...` чи `000000ee-...` у Bluetooth-рекламі.

### Інтеграція підключається, але значень немає

- Завантажте діагностику та перевірте `parser.stats`, `packets.unknown_identifiers`, `state.raw_payloads` і час останнього пакета.
- Деякі пристрої рекламують сервіс, але потребують спеціальної команди запуску. Інтеграція навмисно не надсилає невідомі команди запису.
- Увімкніть debug-логування для `custom_components.bsl_bt_local`.

### Значення перестали оновлюватися

- Перевірте бінарний сенсор Bluetooth-з'єднання.
- Наблизьте логер до адаптера або проксі.
- Перезапустіть інтеграцію або Home Assistant.
- Перевірте логи Home Assistant щодо помилок Bluetooth-адаптера.

## Приватність

Уся обробка відбувається локально. Інтеграція не звертається до хмарних сервісів і не потребує облікового запису. Bluetooth-адреси та дані пакетів використовуються лише локально і потрапляють у діагностику, яку користувач завантажує вручну. Файл діагностики містить Bluetooth-адресу та серійні номери логера й батареї, тому перегляньте його перед публікацією.

## Розробка

```bash
py -3.11 -m pip install pytest
py -3.11 -m pytest
```

Модулі парсера та стану не залежать від Home Assistant, тому тестуються без запущеного Home Assistant.

## Відмова від відповідальності

Це незалежний community-проєкт. Він не пов'язаний з BSL BATT і не схвалений нею. Поведінка акумулятора та формат BLE-пакетів можуть відрізнятися між версіями прошивки. Використовуйте на власний розсуд.

## Ліцензія

MIT
