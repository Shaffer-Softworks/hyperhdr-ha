# Issue #137: HDR Tone Mapping "Auto" resets the LED controller and layout

**GitHub:** [Shaffer-Softworks/hyperhdr-ha#137](https://github.com/Shaffer-Softworks/hyperhdr-ha/issues/137) (open)

**Reported by:** @incarvr6. HyperHDR 22.0.0 (arm64), HA 2026.12.2, integration v1.3.3. The instance used DDP to WLED with 274 LEDs. After choosing **Auto** in **HDR Tone Mapping Mode**, HyperHDR saved the default `file` LED device and a one-LED layout. Other sections (colour, video capture) were also recreated with defaults.

## Symptoms

HyperHDR log right after the change:

```text
[INSTANCE_CFG0] Config Fix: [root].device: Create property: device with value: {"colorOrder":"rgb","refreshTime":0,"type":"file"}
[INSTANCE_CFG0] Config Fix: [root].leds: Create property: leds with value: [{"group":0,"hmax":1,"hmin":0,"vmax":0.08,"vmin":0}]
```

## Root cause

HyperHDR `config` / `setconfig` (`HyperAPI::handleConfigSetCommand` → `InstanceConfig::saveSettings(config, correct=true)`) validates the payload as the **entire instance config**. When it fails validation, HyperHDR auto-corrects it by creating every missing section with schema defaults, then saves each top-level key whose content changed. This is the same in v20, v21 and v22.

- [HyperAPI.cpp (v22)](https://github.com/awawa-dev/HyperHDR/blob/v22.0.0.0/sources/api/HyperAPI.cpp)
- [InstanceConfig.cpp (v22)](https://github.com/awawa-dev/HyperHDR/blob/v22.0.0.0/sources/base/InstanceConfig.cpp)

The integration sent fragments:

| Control | Payload sent | Where |
|---|---|---|
| HDR Tone Mapping Mode: Auto, and Auto → On/Off | `{"automaticToneMapping": {...}}` | `select.py` `_async_set_auto_enabled` |
| v22 smoothing numbers, Smoothing Type select, Anti-flicker / Continuous Output switches | `{"smoothing": {...}}` | hyperhdr-py 0.2.3 `async_update_smoothing_config`, called from `smoothing_config.py` |

So every one of those controls could reset the LED device and layout. This is probably also why the LED device on a HyperHDR 22 setup went back to `file` / 1 LED more than once.

The separate HDR switch and Off/On (`videomodehdr` runtime command) never used setconfig and were not affected.

## Fix (integration)

- **New file:** `custom_components/hyperhdr/config_write.py`
  - `full_instance_config(response)` returns a copy of getconfig's `info`, but only when it contains `device` and `leds`. Otherwise the response is not a full config and nothing is written.
  - `async_write_config_section(client, section, value, current_config=None)` reads the full config (or uses the one just read), replaces one section, and sends the **whole** config to setconfig.
- **`select.py`:** Auto / leaving Auto reads the config fresh and writes it through `async_write_config_section`. It no longer uses the cached `automaticToneMapping` copy, so changes made in the web UI since HA started are not reverted.
- **`smoothing_config.py`:** `async_patch_smoothing_config` writes through `_async_write_smoothing_fields` (full config) instead of the lib's fragment writer, then re-reads smoothing so the lib cache and entities update.

HyperHDR compares each section with the stored one and only saves/emits the changed ones, so sending the full config does not restart the LED device.

This works with hyperhdr-py 0.2.3, so it can ship without waiting for a lib release.

## Fix (library, hyperhdr-py)

- New `HyperHDRClient.async_update_config_section(section, value, *, current_config=None)` with the same full-config logic and guard.
- `async_update_smoothing_config` now uses it.
- `async_set_config` docstring and README warn that it takes the whole instance config.
- Tests added in `tests/test_smoothing_config.py`.

Once that ships, the integration can switch to the lib helper and drop `config_write.py`.

## Testing

- Throwaway pytest (HA 2026.2 test harness, lib 0.2.3): Auto, Auto → On, smoothing writes all send every section unchanged except the target. A partial or failed getconfig sends nothing. A failed setconfig leaves state unchanged.
- hyperhdr-py: full suite passes (19 tests).
- **Still to do:** test against a real HyperHDR 22 instance. Back up the config first, toggle Auto / On / Off and a smoothing slider, then check that LED Hardware and the layout are unchanged and that the log has no `Config Fix` lines.

## Workaround for affected users (until released)

Don't use **Auto** in HDR Tone Mapping Mode or the smoothing controls. To recover, restore a HyperHDR config backup if you have one, or re-enter the LED device and layout. Close old HyperHDR web UI tabs first, because they can save stale config over the fix.
