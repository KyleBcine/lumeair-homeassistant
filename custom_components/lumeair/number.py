"""LumeAir temperature and humidity offsets.

The sensor sits in its case, which runs warm, so its readings are corrected
by a temperature offset and a humidity offset. They are kept on the sensor
itself (firmware 0.9.0+), so the LumeAir app and Home Assistant always show
and change the same values.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import CannotConnect, InvalidAuth, InvalidOffset, LumeAirClient
from .const import DOMAIN
from .coordinator import LumeAirConfigEntry, LumeAirCoordinator
from .entity import LumeAirEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class LumeAirOffsetDescription(NumberEntityDescription):
    """One offset: where /latest reports it, and how to set it."""

    latest_key: str
    set_fn: Callable[[LumeAirClient, float], object]


OFFSETS: tuple[LumeAirOffsetDescription, ...] = (
    # A temperature difference, not a temperature: no device class, so Home
    # Assistant never converts it as if it were one (-8.1 °C isn't 17.4 °F).
    LumeAirOffsetDescription(
        key="temp_offset",
        translation_key="temp_offset",
        latest_key="temp_offset",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=-20.0,
        native_max_value=20.0,
        native_step=0.1,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        set_fn=lambda client, value: client.set_calibration(temp_offset=value),
    ),
    LumeAirOffsetDescription(
        key="humidity_offset",
        translation_key="humidity_offset",
        latest_key="humidity_offset",
        native_unit_of_measurement=PERCENTAGE,
        native_min_value=-30.0,
        native_max_value=30.0,
        native_step=0.5,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
        set_fn=lambda client, value: client.set_calibration(humidity_offset=value),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LumeAirConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the offsets, when the sensor's firmware has them (0.9.0+)."""
    coordinator = entry.runtime_data
    async_add_entities(
        LumeAirOffset(coordinator, description)
        for description in OFFSETS
        if description.latest_key in coordinator.data.latest
    )


class LumeAirOffset(LumeAirEntity, NumberEntity):
    """One of the sensor's offsets."""

    entity_description: LumeAirOffsetDescription

    def __init__(
        self, coordinator: LumeAirCoordinator, description: LumeAirOffsetDescription
    ) -> None:
        """Set up the offset described by description."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """The offset the sensor uses now."""
        value = self.coordinator.data.latest.get(self.entity_description.latest_key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Set the offset on the sensor, then read it back."""
        try:
            await self.entity_description.set_fn(self.coordinator.client, value)
        except InvalidOffset as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_offset",
            ) from err
        except InvalidAuth as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except CannotConnect as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        # At once, not debounced, so the new value shows straight away.
        await self.coordinator.async_refresh()
