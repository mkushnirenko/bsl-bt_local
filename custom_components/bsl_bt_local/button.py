"""Manual telemetry refresh for actively polled loggers."""

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_UPDATE_MODE, MODE_ACTIVE
from .coordinator import BSLDataUpdateCoordinator
from .entity import BSLDeviceEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Only add the button once the user has enabled active polling."""
    coordinator: BSLDataUpdateCoordinator = entry.runtime_data

    added = False

    async def add_when_active(hass: HomeAssistant, entry: ConfigEntry) -> None:
        nonlocal added
        if not added and entry.options.get(CONF_UPDATE_MODE) == MODE_ACTIVE:
            async_add_entities([BSLRefreshButton(coordinator)])
            added = True

    await add_when_active(hass, entry)
    if not added:
        entry.async_on_unload(entry.add_update_listener(add_when_active))


class BSLRefreshButton(BSLDeviceEntity, ButtonEntity):
    """Request a complete cycle without bypassing the sequential polling loop."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: BSLDataUpdateCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_refresh"

    @property
    def available(self) -> bool:
        return self.coordinator.connected and self.coordinator.poller.status == "polling"

    async def async_press(self) -> None:
        self.coordinator.poller.request_refresh()
