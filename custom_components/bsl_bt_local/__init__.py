"""The BSL-BT Local integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[Any],
) -> bool:
    """Set up a BSL battery logger from a config entry."""
    from .const import CONF_ADDRESS
    from .coordinator import BSLDataUpdateCoordinator
    from .platforms import PLATFORMS

    address: str = entry.data[CONF_ADDRESS]
    coordinator = BSLDataUpdateCoordinator(hass, entry, address, entry.title)
    entry.runtime_data = coordinator
    entry.async_on_unload(coordinator.async_shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_update_options))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await coordinator.async_start()
    return True


async def _async_update_options(hass: HomeAssistant, entry: ConfigEntry[Any]) -> None:
    """Apply changes to the existing subscription."""
    coordinator = entry.runtime_data
    coordinator.poller.configure(entry.options)
    coordinator.async_update_listeners()


async def async_unload_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[Any],
) -> bool:
    """Unload a BSL battery logger config entry."""
    from .platforms import PLATFORMS

    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry[Any]) -> None:
    """Discard saved readings when the logger is removed."""
    from .coordinator import balance_store

    await balance_store(hass, entry).async_remove()
