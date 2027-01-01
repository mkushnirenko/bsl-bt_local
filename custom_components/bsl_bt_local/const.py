"""Constants for the BSL-BT Local integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "bsl_bt_local"
MANUFACTURER = "BSL BATT"
MODEL = "B-LFP48"
DEFAULT_NAME = "BSL Battery Logger"

CONF_ADDRESS = "address"
CONF_NAME = "name"
CONF_UPDATE_MODE = "update_mode"
CONF_POLL_INTERVAL = "poll_interval"
MODE_PASSIVE = "passive"
MODE_ACTIVE = "active"
POLL_INTERVALS = (3, 5, 10)
DEFAULT_POLL_INTERVAL = 5

SERVICE_UUID_DATA = "000000ff-0000-1000-8000-00805f9b34fb"
SERVICE_UUID_SECONDARY = "000000ee-0000-1000-8000-00805f9b34fb"
CHARACTERISTIC_UUID_DATA = "0000ff01-0000-1000-8000-00805f9b34fb"
CCCD_UUID = "00002902-0000-1000-8000-00805f9b34fb"

ADVERTISED_SERVICE_UUIDS = frozenset({SERVICE_UUID_DATA, SERVICE_UUID_SECONDARY})
LOCAL_NAME_PREFIX = "wl1001_"

EXPECTED_CELL_COUNT = 16
EXPECTED_TEMPERATURE_COUNT = 4

MAX_JSON_BUFFER = 65536
MAX_SEEN_PACKETS = 512
MAX_UNKNOWN_IDENTIFIERS = 32

MIN_RECONNECT_DELAY = 1
MAX_RECONNECT_DELAY = 60
CONNECT_TIMEOUT = 20

STALE_AFTER = timedelta(minutes=5)
BALANCE_HISTORY_SIZE = 240

IDENTIFIER_RACK_INFORMATION = "RackInformationRequest"
IDENTIFIER_CELL_VOLTAGE = "CellVolUpdate"
IDENTIFIER_TEMPERATURE = "TempUpdate"
IDENTIFIER_MOS_STATUS = "mosStatus"
IDENTIFIER_ALARM = "RackAlarmRequest"
IDENTIFIER_LOCATION = "LocationReport"
IDENTIFIER_PACK_SN = "get_pack_sn"
IDENTIFIER_VERSION = "get_version"
IDENTIFIER_INVERTER_PROTOCOL = "get_inverter_protocol"

KNOWN_IDENTIFIERS = frozenset(
    {
        IDENTIFIER_RACK_INFORMATION,
        IDENTIFIER_CELL_VOLTAGE,
        IDENTIFIER_TEMPERATURE,
        IDENTIFIER_MOS_STATUS,
        IDENTIFIER_ALARM,
        IDENTIFIER_LOCATION,
        IDENTIFIER_PACK_SN,
        IDENTIFIER_VERSION,
        IDENTIFIER_INVERTER_PROTOCOL,
    }
)

MAX_RAW_PAYLOAD_CHARS = 2000

# Alarm packet flags exposed as binary sensors (raw non-zero = on).
ALARM_FLAG_KEYS = (
    "HighVolLock",
    "EquilibriumState",
    "TempWarning",
)

RACK_KEYS = (
    "Current",
    "RackTotalVoltage",
    "RackSOC",
    "RackSOH",
    "remain_capacity",
    "capacity",
    "boardTemp",
    "envTemp",
)

GATEWAY_SERIAL_KEYS = ("gw_sn", "GatewaySN", "gateway_sn", "GW_SN")
