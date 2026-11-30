"""The temperature and humidity offsets, shared with the LumeAir app."""

from __future__ import annotations

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.lumeair.const import SCAN_INTERVAL

from .conftest import LATEST, mock_sensor

TEMP = "number.bedroom_temperature_offset"
HUMIDITY = "number.bedroom_humidity_offset"


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def set_value(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
    )


async def test_offsets_show_the_sensors_values(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    mock_sensor(aioclient_mock)
    await setup(hass, config_entry)
    temp = hass.states.get(TEMP)
    assert temp is not None
    assert float(temp.state) == -8.1
    assert temp.attributes["unit_of_measurement"] == "°C"
    assert (temp.attributes["min"], temp.attributes["max"]) == (-20.0, 20.0)
    assert float(hass.states.get(HUMIDITY).state) == 0.0


async def test_older_firmware_has_no_offsets(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    latest = {
        k: v for k, v in LATEST.items() if k not in ("temp_offset", "humidity_offset")
    }
    mock_sensor(aioclient_mock, latest=latest)
    await setup(hass, config_entry)
    assert hass.states.get(TEMP) is None
    assert hass.states.get(HUMIDITY) is None
    assert hass.states.get("sensor.bedroom_temperature") is not None


async def test_setting_an_offset_changes_it_on_the_sensor(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    sensor = mock_sensor(aioclient_mock)
    await setup(hass, config_entry)

    await set_value(hass, TEMP, -4.0)
    # Only the one offset is sent, signed; the other keeps its value.
    assert sensor.calibration_posts == [{"temp_offset": "-4.0"}]
    assert sensor.plain_keys == 0
    assert float(hass.states.get(TEMP).state) == -4.0

    await set_value(hass, HUMIDITY, 2.5)
    assert sensor.calibration_posts[-1] == {"humidity_offset": "2.5"}
    assert float(hass.states.get(HUMIDITY).state) == 2.5
    assert float(hass.states.get(TEMP).state) == -4.0


async def test_a_change_made_in_the_app_shows_after_the_next_poll(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    sensor = mock_sensor(aioclient_mock)
    await setup(hass, config_entry)
    # The app sets it on the sensor directly.
    sensor.latest = {**sensor.latest, "temp_offset": -6.1}
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert float(hass.states.get(TEMP).state) == -6.1


async def test_a_refused_offset_is_explained(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """The sensor's own range check. Home Assistant's service checks min and
    max first, so this calls the entity directly."""
    mock_sensor(aioclient_mock)
    await setup(hass, config_entry)
    entity = hass.data["entity_components"]["number"].get_entity(TEMP)
    with pytest.raises(HomeAssistantError) as err:
        await entity.async_set_native_value(25.0)
    assert err.value.translation_key == "invalid_offset"
    assert float(hass.states.get(TEMP).state) == -8.1
