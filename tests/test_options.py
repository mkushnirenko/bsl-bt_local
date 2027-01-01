"""Exercise the native Home Assistant options flow when HA is installed."""

import asyncio
from types import SimpleNamespace

import pytest


def test_home_assistant_options():
    pytest.importorskip("homeassistant")
    import voluptuous as vol

    from custom_components.bsl_bt_local.config_flow import BSLBTConfigFlow

    async def run():
        entry = SimpleNamespace(options={})
        for interval in (3, 5, 10):
            flow = BSLBTConfigFlow.async_get_options_flow(entry)
            first = await flow.async_step_init()
            assert first["step_id"] == "init"
            assert first["data_schema"]({}) == {"update_mode": "passive"}
            assert (await flow.async_step_init({"update_mode": "passive"}))["data"] == {
                "update_mode": "passive"
            }
            second = await flow.async_step_init(first["data_schema"]({"update_mode": "active"}))
            assert second["step_id"] == "interval"
            assert second["data_schema"]({}) == {"poll_interval": "5"}
            with pytest.raises(vol.Invalid):
                second["data_schema"]({"poll_interval": "4"})
            selection = second["data_schema"]({"poll_interval": str(interval)})
            saved = await flow.async_step_interval(selection)
            assert saved["data"] == {"update_mode": "active", "poll_interval": interval}
            reopened = BSLBTConfigFlow.async_get_options_flow(
                SimpleNamespace(options=saved["data"])
            )
            assert (await reopened.async_step_init())["data_schema"]({}) == {
                "update_mode": "active"
            }
            assert (await reopened.async_step_interval())["data_schema"]({}) == selection

    asyncio.run(run())
