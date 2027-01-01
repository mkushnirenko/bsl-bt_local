"""Verify the wire format and scheduling independently of Home Assistant."""

import asyncio
import json

import pytest

from custom_components.bsl_bt_local import polling
from custom_components.bsl_bt_local.parser import JSONStreamParser, ParsedPacket

GATEWAY = "12345678901A"
ACTIVE = {"update_mode": "active", "poll_interval": 5}
CYCLE = ["RackInformationRequest", "RackAlarmRequest", "CellVolUpdate", "TempUpdate", "mosStatus"]
INFO = ["get_version", "get_pack_sn", "get_inverter_protocol"]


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


@pytest.mark.parametrize("identifier", CYCLE + INFO)
def test_active_accepts_only_the_first_matching_reply(identifier):
    async def run():
        poller = polling.TelemetryPoller(ACTIVE)
        mi = polling.REQUEST_IDS[identifier]
        # A broadcast can supply the serial even when writes are unavailable.
        assert not poller.observe(reply(identifier, mi))
        assert poller.status == "write_unavailable"
        results = []

        async def write(payload):
            for packet in (
                reply(identifier, 99999),
                reply(identifier, mi, "OTHER"),
                reply(identifier, mi, ""),
                reply(identifier, None),
                reply(identifier, True),
                reply("LocationReport", mi),
                reply(identifier, mi),
                reply(identifier, mi),
            ):
                results.append(poller.observe(packet))

        await asyncio.wait_for(poller._request(write, identifier), 1)
        assert results == [False] * 6 + [True, False]
        assert not poller.observe(reply(identifier, mi))
        assert poller.stats.replies == 1
        assert poller.stats.unmatched_packets == 9
        poller.configure({})
        assert poller.observe(reply(identifier, 99999))
        assert poller.observe(ParsedPacket(identifier, {}, None))

    asyncio.run(run())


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
def test_startup_requests_once_without_shortening_spacing(interval, monkeypatch):
    async def run():
        poller = polling.TelemetryPoller({**ACTIVE, "poll_interval": interval})
        poller.observe(reply("TempUpdate", 12345))
        commands = []
        starts = []
        cycles = 0
        now = 0.0
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: now)

        async def write(payload):
            nonlocal now
            request = json.loads(payload[1:-1])
            commands.append(request["identifier"])
            starts.append(now)
            now += 0.2  # Response time is part of each slot.
            # Notifications can arrive before write_gatt_char completes.
            poller.observe(reply(request["identifier"], request["mi"]))

        async def advance(delay, *, between_requests=False):
            nonlocal now, cycles
            now += delay
            if not between_requests:
                cycles += 1
                if cycles == 4:
                    raise asyncio.CancelledError

        poller._wait = advance
        with pytest.raises(asyncio.CancelledError):
            await poller.run(write)
        assert commands == [cmd for info in INFO for cmd in [*CYCLE, info]] + CYCLE
        assert starts == pytest.approx([interval * i / 5 for i in range(23)])
        assert now == pytest.approx(23 * interval / 5)
        assert poller.stats.replies == 23

    asyncio.run(run())


def test_slow_response_shifts_later_requests_without_catch_up(monkeypatch):
    async def run():
        poller = polling.TelemetryPoller({**ACTIVE, "poll_interval": 3})
        poller.observe(reply("TempUpdate", 12345))
        starts = []
        now = 0.0
        monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: now)

        async def write(payload):
            nonlocal now
            request = json.loads(payload[1:-1])
            starts.append(now)
            if len(starts) == 2:
                now += 1.8
            poller.observe(reply(request["identifier"], request["mi"]))

        async def advance(delay, *, between_requests=False):
            nonlocal now
            now += delay
            if not between_requests:
                raise asyncio.CancelledError

        poller._wait = advance
        with pytest.raises(asyncio.CancelledError):
            await poller.run(write, received_info=INFO)
        assert starts == pytest.approx([0, 0.6, 2.4, 3.0, 3.6])
        assert now == pytest.approx(4.2)

    asyncio.run(run())


def test_device_details_already_received_in_passive_mode_skip_redundant_query():
    async def run():
        poller = polling.TelemetryPoller({})
        assert poller.observe(reply("get_pack_sn", 12345))
        assert poller.observe(reply("get_version", 12346))
        received = {"get_pack_sn", "get_version"}
        poller.configure(ACTIVE)
        sent = []

        async def write(payload):
            request = json.loads(payload[1:-1])
            sent.append(request["identifier"])
            poller.observe(reply(request["identifier"], request["mi"]))

        async def advance(delay, *, between_requests=False):
            if not between_requests and len(sent) >= 15:
                raise asyncio.CancelledError

        poller._wait = advance
        with pytest.raises(asyncio.CancelledError):
            await poller.run(write, received_info=received)
        assert sent == [*CYCLE, "get_inverter_protocol", *CYCLE, *CYCLE]

    asyncio.run(run())


def test_failed_info_is_attempted_once_until_reconnect_even_after_interval_change():
    async def run():
        poller = polling.TelemetryPoller(ACTIVE)
        sent = []

        async def write(payload):
            request = json.loads(payload[1:-1])
            identifier = request["identifier"]
            sent.append(identifier)
            if identifier == "get_version":
                poller.configure({**ACTIVE, "poll_interval": 3})
                raise OSError("write failed")
            poller.observe(reply(identifier, request["mi"]))

        async def advance(delay, *, between_requests=False):
            if not between_requests and len(sent) >= 11:
                raise asyncio.CancelledError

        poller._wait = advance
        for _ in range(2):
            sent.clear()
            poller.reset_connection()
            poller.observe(reply("TempUpdate", 12345))
            with pytest.raises(asyncio.CancelledError):
                await poller.run(write)
            assert sent == [*CYCLE, "get_version", *CYCLE, "get_pack_sn"]

    asyncio.run(run())


def test_switch_to_passive_interrupts_spacing():
    async def run():
        poller = polling.TelemetryPoller({**ACTIVE, "poll_interval": 10})
        poller.observe(reply("TempUpdate", 12345))
        sent = asyncio.Queue()

        async def write(payload):
            request = json.loads(payload[1:-1])
            sent.put_nowait(request["identifier"])
            poller.observe(reply(request["identifier"], request["mi"]))

        task = asyncio.create_task(poller.run(write))
        assert await asyncio.wait_for(sent.get(), 1) == "RackInformationRequest"
        assert sent.empty()
        poller.configure({})
        await asyncio.sleep(0)
        assert sent.empty()
        poller.configure({**ACTIVE, "poll_interval": 3})
        assert await asyncio.wait_for(sent.get(), 1) == "RackInformationRequest"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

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
        second = await asyncio.wait_for(sent.get(), 2)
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
        await asyncio.wait_for(paused.wait(), 3)
        assert poller.status == "retry_delay"
        assert not poller.observe(reply("RackInformationRequest", 111))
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
        waits = []

        async def short_wait(delay, *, between_requests=False):
            waits.append(between_requests)
            if not between_requests:
                await asyncio.Event().wait()

        poller._wait = short_wait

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
        assert sent == [*CYCLE, "get_version", *CYCLE, "get_pack_sn"]
        assert waits == [True] * 10 + [False]
        poller.configure({})
        poller.request_refresh()
        await asyncio.sleep(0)
        assert len(sent) == 12
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
