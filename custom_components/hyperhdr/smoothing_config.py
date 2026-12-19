"""Helpers for HyperHDR v22 smoothing config (config get/set)."""

from __future__ import annotations

import logging
from typing import Any

from hyperhdr import client

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .config_write import async_write_config_section, full_instance_config
from .const import (
    CONF_INSTANCE_CLIENTS,
    CONF_SMOOTHING_CONFIGS,
    DOMAIN,
    SIGNAL_SMOOTHING_CONFIG,
)


def _device_id(server_id: str, instance_num: int) -> str:
    return f"{server_id}_{instance_num}"


_LOGGER = logging.getLogger(__name__)


async def async_ensure_config_auth(
    hyperhdr_client: client.HyperHDRClient,
    *,
    admin_password: str | None,
) -> bool:
    """Ensure the client can call config get/set.

    When an admin password is configured, log in with it before calling
    getconfig. Probing getconfig first makes HyperHDR answer "No
    Authorization", which the client library logs as a WARNING even though
    the login that follows succeeds (#129). Without a password, getconfig is
    tried as-is (works when HyperHDR does not require admin auth).
    """
    if admin_password:
        login_resp = await hyperhdr_client.async_login(password=admin_password)
        if not client.LoginResponseOK(login_resp):
            # The password may be wrong but unnecessary (admin auth disabled on
            # the server), so still try getconfig before giving up.
            response = await hyperhdr_client.async_get_config()
            if client.ResponseOK(response):
                _LOGGER.debug(
                    "HyperHDR admin password login failed, but config is "
                    "readable without it"
                )
                return True
            _LOGGER.warning(
                "HyperHDR admin password login failed; smoothing config controls "
                "will be unavailable"
            )
            return False

        response = await hyperhdr_client.async_get_config()
        if client.ResponseOK(response):
            return True

        _LOGGER.warning(
            "HyperHDR config getconfig failed after admin login: %s",
            (response or {}).get("error") if isinstance(response, dict) else None,
        )
        return False

    response = await hyperhdr_client.async_get_config()
    if client.ResponseOK(response):
        return True

    _LOGGER.debug(
        "HyperHDR config getconfig failed and no admin password is set: %s",
        (response or {}).get("error") if isinstance(response, dict) else None,
    )
    return False


async def async_load_smoothing_config(
    hyperhdr_client: client.HyperHDRClient,
    *,
    admin_password: str | None,
) -> dict[str, Any] | None:
    """Authenticate if needed and return the smoothing config object."""
    if not await async_ensure_config_auth(
        hyperhdr_client, admin_password=admin_password
    ):
        return None
    return await hyperhdr_client.async_get_smoothing_config()


async def _async_write_smoothing_fields(
    hyperhdr_client: client.HyperHDRClient, **fields: Any
) -> dict[str, Any] | None:
    """Merge ``fields`` into smoothing and save the full instance config.

    hyperhdr-py 0.2.3's ``async_update_smoothing_config`` sends only the
    smoothing section, which makes HyperHDR reset every other section to its
    defaults (#137), so the write is done here with the full config.
    """
    current = full_instance_config(await hyperhdr_client.async_get_config())
    smoothing = current.get("smoothing") if current else None
    if not isinstance(smoothing, dict):
        return None
    merged = {**smoothing, **fields}
    if (
        await async_write_config_section(
            hyperhdr_client, "smoothing", merged, current_config=current
        )
        is None
    ):
        return None
    # Re-read so server-side normalization is reflected; this also refreshes
    # the client's cached smoothing object.
    refreshed = await hyperhdr_client.async_get_smoothing_config()
    return refreshed if refreshed is not None else merged


async def async_patch_smoothing_config(
    hass: HomeAssistant,
    entry_id: str,
    server_id: str,
    instance_num: int,
    **fields: Any,
) -> bool:
    """Merge-patch smoothing config and notify entities."""
    entry_data = hass.data[DOMAIN][entry_id]
    hyperhdr_client: client.HyperHDRClient = entry_data[CONF_INSTANCE_CLIENTS][
        instance_num
    ]
    updated = await _async_write_smoothing_fields(hyperhdr_client, **fields)
    if updated is None:
        _LOGGER.warning(
            "Failed to update HyperHDR smoothing config fields %s",
            list(fields),
        )
        return False

    entry_data.setdefault(CONF_SMOOTHING_CONFIGS, {})[instance_num] = updated
    async_dispatcher_send(
        hass,
        SIGNAL_SMOOTHING_CONFIG.format(_device_id(server_id, instance_num)),
    )
    return True


def smoothing_config_available(entry_data: dict[str, Any], instance_num: int) -> bool:
    """Return True when smoothing config was loaded for this instance."""
    configs = entry_data.get(CONF_SMOOTHING_CONFIGS) or {}
    return instance_num in configs and configs[instance_num] is not None
