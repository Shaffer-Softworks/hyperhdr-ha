"""Safe writes to the HyperHDR instance config (config getconfig/setconfig).

HyperHDR's ``config setconfig`` validates the payload as the *entire* instance
config. Any section that is left out is recreated with its defaults and saved:
the LED device becomes ``file``, the LED layout becomes a single LED, and so on
(#137). So a write must read the full config, change one section and send the
whole object back. HyperHDR only rewrites sections whose content changed, so
the LED device is not restarted by an unrelated change.
"""

from __future__ import annotations

import copy
import logging
from typing import Any

from hyperhdr import client

_LOGGER = logging.getLogger(__name__)

# Sections every HyperHDR instance config has. If getconfig does not return
# them, the response is not a full config and writing it back would reset the
# instance, so nothing is written.
INSTANCE_CONFIG_REQUIRED_KEYS = ("device", "leds")


def full_instance_config(response: Any) -> dict[str, Any] | None:
    """Return a copy of the complete instance config in a getconfig response."""
    if not isinstance(response, dict) or not client.ResponseOK(response):
        return None
    info = response.get("info")
    if not isinstance(info, dict):
        return None
    if not all(key in info for key in INSTANCE_CONFIG_REQUIRED_KEYS):
        return None
    return copy.deepcopy(info)


async def async_write_config_section(
    hyperhdr_client: client.HyperHDRClient,
    section: str,
    value: Any,
    *,
    current_config: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Replace one section of the instance config and save the whole config.

    ``current_config`` is a config just read with :func:`full_instance_config`;
    without it the config is read here. Returns the config that was written,
    or None when nothing was saved. The caller must already be authorized for
    config get/set (admin login).
    """
    if current_config is None:
        current = full_instance_config(await hyperhdr_client.async_get_config())
    elif all(key in current_config for key in INSTANCE_CONFIG_REQUIRED_KEYS):
        current = copy.deepcopy(current_config)
    else:
        current = None
    if current is None:
        _LOGGER.warning(
            "Not changing HyperHDR config section %s: could not read the full "
            "instance config",
            section,
        )
        return None

    current[section] = copy.deepcopy(value)
    response = await hyperhdr_client.async_set_config(config=current)
    if not client.ResponseOK(response):
        _LOGGER.warning(
            "Failed to save HyperHDR config section %s: %s",
            section,
            (response or {}).get("error") if isinstance(response, dict) else None,
        )
        return None
    return current
