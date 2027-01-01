"""Verify the wire format and scheduling independently of Home Assistant."""

import asyncio
import json

import pytest

from custom_components.bsl_bt_local import polling
from custom_components.bsl_bt_local.parser import JSONStreamParser, ParsedPacket

GATEWAY = "12345678901A"
ACTIVE = {"update_mode": "active", "poll_interval": 5}


def reply(identifier, mi, gateway=GATEWAY):
    return ParsedPacket(identifier, {"mi": mi, "gw_sn": gateway}, 123.0)


@pytest.mark.parametrize(
    ("identifier", "mi"),
    [
        ("RackInformationRequest", 111),
        ("CellVolUpdate", 1),
        ("TempUpdate", 2),
        ("RackAlarmRequest", 3),
        ("mosStatus", 10),
        ("get_version", 7),
        ("get_pack_sn", 11),
        ("get_inverter_protocol", 9),
    ],
)
def test_framing(identifier, mi):
    frame = polling.build_request(identifier, GATEWAY, 1700000000089)
    assert frame == (
        b"\x60"
        + f'{{"identifier":"{identifier}","mi":{mi},'.encode()
        + b'"sn":"12345678901A_bms","timestamp":1700000000.089}\x27'
    )


def test_only_known_queries_and_valid_serials():
    with pytest.raises(KeyError):
        polling.build_request("unrecognized", GATEWAY, 1000)
    with pytest.raises(ValueError):
        polling.build_request("TempUpdate", 'bad"_sn', 1000)


def test_acknowledgement_is_not_a_measurement_or_parse_error():
    parser = JSONStreamParser()
    ack = b'{"data_type":"service","mi":3,"status":1,"time":123}'
    assert not parser.feed(ack[:10])
    packets = parser.feed(ack[10:] + b'{"identifier":"RackAlarmRequest","mi":3,"balance":1}')
    assert len(packets) == 1
    assert packets[0].values["balance"] == 1
    assert parser.stats.acknowledgements == 1
    assert parser.stats.parse_errors == 0
    assert not parser.feed(b'{"time":123,"status":1}')
    assert parser.stats.parse_errors == 1


@pytest.mark.parametrize("interval", [3, 5, 10])
def test_cycle_order_interval_and_metadata(interval):
    async def run():
        poller = polling.TelemetryPoller({**ACTIVE, "poll_interval": interval})
        poller.observe(reply("TempUpdate", 12345))
        commands = []
        delays = []
        done = asyncio.Event()

        async def write(payload):
            request = json.loads(payload[1:-1])
            commands.append(request["identifier"])
            # Notifications can arrive before write_gatt_char completes.
            poller.observe(reply(request["identifier"], request["mi"]))

        async def record_delay(delay):
            delays.append(delay)
            if len(delays) == 4:
                done.set()
                await asyncio.Event().wait()

        poller._wait = record_delay
        task = asyncio.create_task(poller.run(write))
        await asyncio.wait_for(done.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        expected = []
        for extra in [*polling.DEVICE_INFO, None]:
            expected.extend(polling.TELEMETRY)
            if extra:
                expected.append(extra)
        assert commands == expected
        assert all(interval - 0.5 < delay <= interval for delay in delays)
        assert poller.stats.replies == len(expected)

    asyncio.run(run())


def test_wait_for_matching_notification_and_allow_mode_switch():
    async def run():
        poller = polling.TelemetryPoller({})
        sent = asyncio.Queue()

        async def write(payload):
            sent.put_nowait(json.loads(payload[1:-1]))

        task = asyncio.create_task(poller.run(write))
        await asyncio.sleep(0)
        assert poller.status == "passive"
        poller.configure(ACTIVE)
        poller.observe(reply("TempUpdate", 12, ""))
        await asyncio.sleep(0)
        assert sent.empty()
        assert poller.status == "waiting_for_gateway"
        poller.observe(reply("TempUpdate", 12))
        request = await asyncio.wait_for(sent.get(), 1)
        assert request["identifier"] == "RackInformationRequest"
        poller.observe(reply("RackAlarmRequest", 111))
        poller.observe(reply("RackInformationRequest", 3456))
        poller.observe(reply("RackInformationRequest", 111, "other"))
        await asyncio.sleep(0)
        assert sent.empty()
        assert not poller.stats.replies
        poller.observe(reply("RackInformationRequest", 111))
        second = await asyncio.wait_for(sent.get(), 1)
        assert second["identifier"] == "RackAlarmRequest"
        poller.configure({"update_mode": "passive", "poll_interval": 3})
        poller.observe(reply("RackAlarmRequest", 3))
        await asyncio.sleep(0)
        assert poller.mode == "passive"
        assert sent.empty()
        assert poller.stats.replies == 2
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())


def test_timeouts_and_write_errors_temporarily_pause_polling(monkeypatch):
    monkeypatch.setattr(polling, "REQUEST_TIMEOUT", 0.01)
    monkeypatch.setattr(polling, "RETRY_DELAY", 0.02)

    async def run():
        poller = polling.TelemetryPoller(ACTIVE)
        poller.observe(reply("CellVolUpdate", 100))
        paused = asyncio.Event()
        retried = asyncio.Event()

        async def write(payload):
            if poller.stats.requests == 1:
                return  # No telemetry after a successful GATT write.
            if poller.stats.requests == 3:
                paused.set()
            if poller.stats.requests > 3:
                retried.set()
                await asyncio.Event().wait()
            raise OSError("no connection")

        task = asyncio.create_task(poller.run(write))
        await asyncio.wait_for(paused.wait(), 1)
        assert poller.status == "retry_delay"
        assert poller.stats.timeouts == 1
        assert poller.stats.write_errors == 2
        await asyncio.wait_for(retried.wait(), 1)
        assert poller.status == "polling"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())


def test_manual_request_brings_forward_one_cycle_without_interrupting_current_cycle():
    async def run():
        poller = polling.TelemetryPoller(ACTIVE)
        poller.observe(reply("TempUpdate", 12345))
        sent = []
        finished = asyncio.Event()

        async def write(payload):
            request = json.loads(payload[1:-1])
            sent.append(request["identifier"])
            if len(sent) == 1:
                poller.request_refresh()
                poller.request_refresh()
            poller.observe(reply(request["identifier"], request["mi"]))
            if len(sent) == 12:
                finished.set()

        task = asyncio.create_task(poller.run(write))
        await asyncio.wait_for(finished.wait(), 1)
        assert sent == [*polling.TELEMETRY, "get_version", *polling.TELEMETRY, "get_pack_sn"]
        poller.configure({})
        poller.request_refresh()
        await asyncio.sleep(0)
        assert len(sent) == 12
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
