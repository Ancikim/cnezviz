"""Support for EZVIZ camera."""

import logging

from .pyezvizapi_cn.client import EzvizClient
from .pyezvizapi_cn.exceptions import HTTPError, InvalidURL, PyEzvizError

from homeassistant.const import (
    CONF_PASSWORD,
    CONF_TIMEOUT,
    CONF_TYPE,
    CONF_URL,
    CONF_USERNAME,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er

from .const import (
    ATTR_TYPE_CAMERA,
    ATTR_TYPE_CLOUD,
    CONF_FFMPEG_ARGUMENTS,
    CONF_RFSESSION_ID,
    CONF_SESSION_ID,
    DEFAULT_FFMPEG_ARGUMENTS,
    DEFAULT_TIMEOUT,
    DOMAIN,
)
from .coordinator import EzvizConfigEntry, EzvizDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS_BY_TYPE: dict[str, list] = {
    ATTR_TYPE_CAMERA: [],
    ATTR_TYPE_CLOUD: [
        # 已停用：ALARM_CONTROL_PANEL / IMAGE
        # 这些平台在萤石云 C6C 上产生的实体（EZVIZ Alarm、最近报警图片）
        # 没有实际用途，不再创建。需要恢复时把对应 Platform 加回本列表即可。
        # 二进制传感器只保留「运动检测」，见 binary_sensor.py。
        # 开关只保留「红外灯」「全天录像」，见 switch.py。
        Platform.BINARY_SENSOR,
        Platform.BUTTON,
        Platform.CAMERA,
        Platform.LIGHT,
        Platform.SENSOR,
        Platform.SWITCH,
        Platform.UPDATE,
    ],
}


async def async_setup_entry(hass: HomeAssistant, entry: EzvizConfigEntry) -> None:
    """Set up EZVIZ from a config entry."""
    sensor_type: str = entry.data[CONF_TYPE]
    ezviz_client = None

    if not entry.options:
        options = {
            CONF_FFMPEG_ARGUMENTS: DEFAULT_FFMPEG_ARGUMENTS,
            CONF_TIMEOUT: DEFAULT_TIMEOUT,
        }

        hass.config_entries.async_update_entry(entry, options=options)

    # Initialize EZVIZ cloud entities
    if PLATFORMS_BY_TYPE[sensor_type]:
        # Initiate reauth config flow if account token if not present.
        if not entry.data.get(CONF_SESSION_ID):
            raise ConfigEntryAuthFailed

        ezviz_client = EzvizClient(
            account=entry.data.get(CONF_USERNAME) or entry.title,
            password=entry.data.get(CONF_PASSWORD),
            url=entry.data.get(CONF_URL),
            token={
                CONF_SESSION_ID: entry.data.get(CONF_SESSION_ID),
                CONF_RFSESSION_ID: entry.data.get(CONF_RFSESSION_ID),
                "api_url": entry.data.get(CONF_URL),
            },
            timeout=entry.options.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
        )

        coordinator = EzvizDataUpdateCoordinator(
            hass, entry, api=ezviz_client, api_timeout=entry.options[CONF_TIMEOUT]
        )

        try:
            await coordinator.async_config_entry_first_refresh()
        except (InvalidURL, HTTPError, PyEzvizError) as error:
            raise ConfigEntryNotReady(
                f"Unable to connect to Ezviz service: {error}"
            ) from error

        entry.runtime_data = coordinator

    # Check EZVIZ cloud account entity is present, reload
    # cloud account entities for camera entity change
    # to take effect.
    # Cameras are accessed via local RTSP stream with unique credentials per camera.
    # Separate camera entities allow for credential changes per camera.
    if sensor_type == ATTR_TYPE_CAMERA:
        for item in hass.config_entries.async_loaded_entries(domain=DOMAIN):
            if item.data.get(CONF_TYPE) == ATTR_TYPE_CLOUD:
                _LOGGER.debug("Reload Ezviz main account with camera entry")
                await hass.config_entries.async_reload(item.entry_id)
                return

    await hass.config_entries.async_forward_entry_setups(
        entry, PLATFORMS_BY_TYPE[sensor_type]
    )

    # Remove any existing sensor entities that were migrated away.
    if sensor_type == ATTR_TYPE_CLOUD:
        entity_registry = er.async_get(hass)
        entries = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        legacy_suffixes = (".last_alarm_pic", ".alarm_sound_mod")
        removed_platforms = ("select", "number", "siren")
        for entity_entry in entries:
            unique_id = entity_entry.unique_id
            if entity_entry.domain in removed_platforms:
                entity_registry.async_remove(entity_entry.entity_id)
                _LOGGER.debug(
                    "Removed legacy %s entity: %s",
                    entity_entry.domain,
                    entity_entry.entity_id,
                )
            elif (
                entity_entry.domain == "sensor"
                and unique_id is not None
                and unique_id.endswith(legacy_suffixes)
            ):
                entity_registry.async_remove(entity_entry.entity_id)
                _LOGGER.debug(
                    "Removed legacy sensor entity: %s", entity_entry.entity_id
                )


async def async_unload_entry(hass: HomeAssistant, entry: EzvizConfigEntry) -> None:
    """Unload a config entry."""
    sensor_type = entry.data[CONF_TYPE]

    await hass.config_entries.async_unload_platforms_or_raise(
        entry, PLATFORMS_BY_TYPE[sensor_type]
    )
