# BSL-BT Local

Local Home Assistant integration for BSL B-LFP48 batteries equipped with a WL1001-WB-GPS Bluetooth logger. The integration connects directly to the logger over BLE, subscribes to its JSON notifications and exposes battery data without any cloud service.

The integration is read-only: it never sends configuration or control commands to the battery.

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

## Entities

### Sensors

| Entity | Unit | Notes |
| --- | --- | --- |
| Battery SOC | % | `RackSOC` |
| Battery SOH | % | `RackSOH` |
| Battery voltage | V | `RackTotalVoltage` |
| Battery current | A | Positive = charging, negative = discharging |
| Battery power | W | Voltage × current, keeps the sign |
| Remaining capacity | Ah | `remain_capacity` |
| Full capacity | Ah | `capacity` |
| BMS board temperature | °C | `boardTemp` |
| Environment temperature | °C | `envTemp` |
| Cell 1-16 voltage | V | `V1`-`V16`, converted from mV |
| Minimum cell voltage | V | Lowest cell value |
| Maximum cell voltage | V | Highest cell value |
| Cell voltage delta | mV | Maximum minus minimum |
| Minimum cell index | - | Diagnostic |
| Maximum cell index | - | Diagnostic |
| Temperature T1-T4 | °C | `T1`-`T4` |
| Fault code | - | Diagnostic, raw `fault` value |
| Protection state | - | Diagnostic, raw value |
| Balance state | - | Diagnostic, `idle` or `balancing`; raw `balance` and `EquilibriumState` values are attributes |
| Pack serial number | - | Diagnostic, from the `get_pack_sn` reply |
| Firmware version | - | Diagnostic, from the `get_version` reply; also shown on the device page |
| Last data received | timestamp | Diagnostic |

### Binary sensors

| Entity | Notes |
| --- | --- |
| Bluetooth connection | Always available, shows the BLE link state |
| Charge MOS | Diagnostic; raw `chargeSw` value is an attribute |
| Discharge MOS | Diagnostic; raw `dischargeSw` value is an attribute |
| Temperature warning | Diagnostic problem sensor from the alarm packet |
| High voltage lock | Diagnostic problem sensor from the alarm packet |
| Balancing active | Diagnostic; alarm packet `EquilibriumState` flag |

The device page describes the battery: model `B-LFP48`, the pack serial number and the battery firmware version. The logger serial number is available in the attributes of **Last data received** and in diagnostics.

Cell min/max index, fault, protection, balance, pack serial number and firmware version entities are diagnostic. The 16 cell voltage entities are created even when fewer cells report data; missing cells remain unknown.

## Data semantics and limitations

- `Current` is treated as positive while charging and negative while discharging, based on the observed BSL payload.
- Percent values are passed through without rescaling.
- Cell voltages are converted from millivolts to volts.
- Cell voltage delta is exposed in millivolts to preserve integer precision.
- The `mosStatus` values `chargeSw` and `dischargeSw` are mapped as `1 = on`, `0 = off`. The exact polarity still needs confirmation on real hardware.
- The `fault` value is exposed as a raw integer and as a list of set bit positions. The meaning of individual bits is not claimed until it is confirmed for this logger.
- `protection` is exposed as a raw value. `balance` is shown as `balancing` when it is non-zero and `idle` otherwise; the meaning of non-zero values is not confirmed. `EquilibriumState` is exposed as a flag. Their semantics are firmware-dependent.
- The pack serial number and firmware version come from the `get_pack_sn` and `get_version` replies. These packets arrive only about every 25 minutes, and the reply format is not confirmed on hardware, so the values can stay unknown for a while after a restart.
- GPS data from `LocationReport` is parsed for diagnostics but is not exposed as sensors.
- `get_pack_sn` and `get_version` replies are used for the pack serial number and firmware version. The raw payload of `get_inverter_protocol` is kept only in diagnostics.
- Other unknown packet identifiers are counted and shown in the last-packet attributes and diagnostics rather than being treated as errors. Their latest raw payloads are also stored in diagnostics (`raw_payloads`).

The integration does not assume that any write command is required to start notifications. If a logger turns out to require a handshake, notifications will simply stay empty and the connection will remain available for further investigation.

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

Інтеграція працює лише на читання: вона не надсилає команди керування чи налаштування.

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

## Сутності

### Сенсори

| Сутність | Одиниця | Примітки |
| --- | --- | --- |
| Заряд акумулятора (SOC) | % | `RackSOC` |
| Стан здоров'я акумулятора (SOH) | % | `RackSOH` |
| Напруга акумулятора | В | `RackTotalVoltage` |
| Струм акумулятора | А | Додатний = заряджання, від'ємний = розряджання |
| Потужність акумулятора | Вт | Напруга × струм, зі знаком |
| Залишкова ємність | А·год | `remain_capacity` |
| Повна ємність | А·год | `capacity` |
| Температура плати BMS | °C | `boardTemp` |
| Температура навколишнього середовища | °C | `envTemp` |
| Напруга комірок 1-16 | В | `V1`-`V16`, перерахунок з мВ |
| Мінімальна напруга комірки | В | Найнижча комірка |
| Максимальна напруга комірки | В | Найвища комірка |
| Різниця напруг комірок | мВ | Максимум мінус мінімум |
| Індекс комірки з мінімальною напругою | - | Діагностика |
| Індекс комірки з максимальною напругою | - | Діагностика |
| Температура T1-T4 | °C | `T1`-`T4` |
| Код несправності | - | Діагностика, сире значення `fault` |
| Стан захисту | - | Діагностика, сире значення |
| Стан балансування | - | Діагностика, `idle` або `balancing`; сирі значення `balance` і `EquilibriumState` в атрибутах |
| Серійний номер батареї | - | Діагностика, з відповіді `get_pack_sn` |
| Версія прошивки | - | Діагностика, з відповіді `get_version`; також показується на сторінці пристрою |
| Останні дані отримано | час | Діагностика |

### Бінарні сенсори

| Сутність | Примітки |
| --- | --- |
| Bluetooth-з'єднання | Завжди доступна, показує стан BLE-з'єднання |
| MOS заряду | Діагностика; сире значення `chargeSw` в атрибутах |
| MOS розряду | Діагностика; сире значення `dischargeSw` в атрибутах |
| Попередження про температуру | Діагностичний сенсор проблеми з пакета аварій |
| Блокування за високою напругою | Діагностичний сенсор проблеми з пакета аварій |
| Балансування активне | Діагностика; прапорець `EquilibriumState` з пакета аварій |

Сторінка пристрою описує батарею: модель `B-LFP48`, серійний номер батареї та версію прошивки батареї. Серійний номер логера доступний в атрибутах **Останні дані отримано** та в діагностиці.

## Семантика даних і обмеження

- `Current` вважається додатним під час заряджання та від'ємним під час розряджання.
- Відсотки передаються без перерахунку.
- Напруги комірок перераховуються з мілівольт у вольти.
- Різниця напруг комірок показується в мілівольтах для збереження точності.
- Значення `chargeSw` і `dischargeSw` відображаються як `1 = увімкнено`, `0 = вимкнено`. Точна полярність ще потребує перевірки на реальному пристрої.
- `fault` показується як сире ціле число та список встановлених бітів. Значення окремих бітів не трактується без підтвердження.
- `protection` показується як сире значення. `balance` показується як `balancing`, якщо воно не нульове, і `idle` в іншому випадку; значення ненульових варіантів не підтверджене. `EquilibriumState` показується як прапорець.
- Серійний номер і версія прошивки беруться з відповідей `get_pack_sn` і `get_version`. Ці пакети приходять приблизно раз на 25 хвилин, а формат відповіді не підтверджений на реальному пристрої, тому після перезапуску значення деякий час можуть бути невідомими.
- GPS з `LocationReport` розбирається для діагностики, але не виноситься в сенсори.
- Відповіді `get_pack_sn` і `get_version` використовуються для серійного номера батареї та версії прошивки. Сирий вміст `get_inverter_protocol` зберігається лише в діагностиці.
- Інші невідомі ідентифікатори пакетів підраховуються та показуються в атрибутах останнього пакета й діагностиці. Їхній останній сирий вміст також зберігається в діагностиці (`raw_payloads`).

Інтеграція не припускає, що для запуску повідомлень потрібна команда запису. Якщо конкретний логер вимагає рукостискання, значення просто не з'являться, а з'єднання залишиться доступним для подальшого аналізу.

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
