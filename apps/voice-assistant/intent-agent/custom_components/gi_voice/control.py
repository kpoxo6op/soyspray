"""Resolve one currently exposed device and execute a bounded local command."""

import asyncio
import os
import re

import voluptuous as vol
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

APPS = {
    "youtube": "app.smarttube.fdroid",
    "jellyfin": "org.jellyfin.androidtv",
    "twitch": "com.fgl27.twitch",
}
ACTIONS = {
    "light_on",
    "light_off",
    "brightness",
    "tv_on",
    "tv_off",
    "pause",
    "resume",
    "louder",
    "quieter",
    "mute",
    "next",
    "previous",
    "app",
    "channel",
    "vacuum_room",
    "vacuum_all",
    "vacuum_stop",
    "vacuum_home",
    "fan_on",
    "fan_off",
    "fan_speed",
    "fan_swing_on",
    "fan_swing_off",
    "fan_timer",
    "fan_timer_off",
}
BLOCKED = re.compile(
    r"\b(don['’]?t|do not|never|no|not|нет|не|tomorrow|later|unless|except|without|"
    r"said|says|saying|if|would happen|could happen|might|yesterday|никогда|нельзя|завтра|потом|если|сказал|сказала|говорил|говорила)\b",
    re.I,
)


def normalize(value):
    return " ".join(re.sub(r"[^\w\s]", " ", value.casefold()).split())


def catalog(hass):
    """No saved device allowlist: names, areas and eligibility come from HA."""
    entities, devices = er.async_get(hass), dr.async_get(hass)
    areas = ar.async_get(hass)
    result = {}
    for state in hass.states.async_all():
        domain = state.domain
        if domain not in {"light", "vacuum", "media_player", "fan"}:
            continue
        if domain == "media_player" and state.attributes.get("device_class") != "tv":
            continue
        if not async_should_expose(hass, "conversation", state.entity_id):
            continue
        entry = entities.async_get(state.entity_id)
        device = devices.async_get(entry.device_id) if entry and entry.device_id else None
        if not isinstance(state.name, str):
            continue
        if state.state in {"unavailable", "unknown"} and domain != "media_player":
            continue
        area_id = (entry.area_id if entry else None) or (device.area_id if device else None)
        area = areas.async_get_area(area_id) if area_id else None
        result[state.entity_id] = {
            "name": state.name,
            "aliases": sorted(a for a in entry.aliases if isinstance(a, str)) if entry else [],
            "domain": domain,
            "area_id": area_id,
            "area": area.name if area else "",
            "platform": entry.platform if entry else None,
        }
    return result


def resolve(hass, action, target_name="", preferred_area_id="", area=""):
    if action.startswith("fan_"):
        domain = "fan"
    elif action.startswith("light_") or action == "brightness":
        domain = "light"
    elif action.startswith("vacuum_"):
        domain = "vacuum"
    else:
        domain = "media_player"
    candidates = {eid: item for eid, item in catalog(hass).items() if item["domain"] == domain}
    if target_name:
        wanted = normalize(target_name)
        candidates = {
            eid: item
            for eid, item in candidates.items()
            if wanted in {normalize(n) for n in [item["name"], *item["aliases"]]}
        }
    if area:
        registry = ar.async_get(hass)
        matches = [
            a.id
            for a in registry.areas.values()
            if normalize(area) in {normalize(a.name), *(normalize(x) for x in a.aliases)}
        ]
        candidates = {eid: item for eid, item in candidates.items() if item["area_id"] in matches}
    elif preferred_area_id:
        nearby = {
            eid: item for eid, item in candidates.items() if item["area_id"] == preferred_area_id
        }
        if nearby:
            candidates = nearby
    if len(candidates) != 1:
        raise HomeAssistantError("Say the device name or room; I cannot choose one safely.")
    return next(iter(candidates))


async def wake_tv(hass, eid, context):
    """Wake the registered TV's network interface before reconnecting ADB."""
    entity = er.async_get(hass).async_get(eid)
    device = dr.async_get(hass).async_get(entity.device_id) if entity and entity.device_id else None
    mac = (
        next((value for kind, value in device.connections if kind == "mac"), None)
        if device
        else None
    )
    if mac:
        await hass.services.async_call(
            "wake_on_lan",
            "send_magic_packet",
            {
                "mac": mac,
                "broadcast_address": os.environ.get(
                    "GI_VOICE_BROADCAST_ADDRESS", "255.255.255.255"
                ),
            },
            blocking=True,
            context=context,
        )
    for attempt in range(3):
        await hass.services.async_call(
            "homeassistant", "update_entity", {"entity_id": eid}, blocking=True, context=context
        )
        if hass.states.get(eid).state not in {"unavailable", "unknown"}:
            return
        if attempt < 2:
            await asyncio.sleep(0.5)
    raise HomeAssistantError("The TV is not reachable yet. Please try again.")


async def execute(hass, data, context):
    action = data["command"]
    if action not in ACTIONS:
        raise HomeAssistantError("Unsupported voice action")
    eid = resolve(
        hass,
        action,
        data.get("target_name", ""),
        data.get("preferred_area_id", ""),
        data.get("area", ""),
    )
    if action in {"tv_on", "app", "channel"} and hass.states.get(eid).state in {
        "off",
        "unavailable",
        "unknown",
    }:
        await wake_tv(hass, eid, context)
    elif hass.states.get(eid).state in {"unavailable", "unknown"}:
        raise HomeAssistantError("The device is not reachable.")
    value = data.get("value", "")
    domain, service, payload = None, None, {"entity_id": eid}
    if action in {"light_on", "light_off", "brightness"}:
        domain, service = "light", "turn_off" if action == "light_off" else "turn_on"
        if action == "brightness":
            if (
                isinstance(value, bool)
                or not str(value).replace(".", "", 1).isdigit()
                or not float(value).is_integer()
                or not 1 <= float(value) <= 100
            ):
                raise HomeAssistantError("Choose brightness from 1 to 100 percent.")
            payload["brightness_pct"] = int(float(value))
    elif action.startswith("fan_"):
        domain = "fan"
        if action in {"fan_on", "fan_off"}:
            service = "turn_on" if action == "fan_on" else "turn_off"
        elif action == "fan_speed":
            speed = {"low": 33, "medium": 66, "high": 100}.get(str(value))
            if speed is None:
                raise HomeAssistantError("Choose low, medium or high speed.")
            service = "set_percentage"
            payload["percentage"] = speed
        elif action in {"fan_swing_on", "fan_swing_off"}:
            service = "oscillate"
            payload["oscillating"] = action == "fan_swing_on"
        else:
            if action == "fan_timer_off":
                preset = "Timer off"
            else:
                # Hassil recognizes spoken number words as integers and digits
                # as floats. Both describe whole-hour timer settings.
                if type(value) not in (int, float) or not 1 <= value <= 10 or value != int(value):
                    raise HomeAssistantError("Choose between one and ten hours.")
                hours = int(value)
                preset = f"{hours} hour" if hours == 1 else f"{hours} hours"
            if preset not in hass.states.get(eid).attributes.get("preset_modes", []):
                raise HomeAssistantError("This fan does not support that timer setting.")
            service = "set_preset_mode"
            payload["preset_mode"] = preset
    elif action.startswith("vacuum_"):
        domain = "vacuum"
        service = {
            "vacuum_all": "start",
            "vacuum_stop": "stop",
            "vacuum_home": "return_to_base",
        }.get(action)
        if action == "vacuum_room":
            state = hass.states.get(eid)
            room = normalize(str(value))
            room = {"dining room": "dining hall", "lounge": "living room"}.get(room, room)
            rooms = state.attributes.get("rooms", {}).get(state.attributes.get("selected_map"), [])
            segments = [r["id"] for r in rooms if normalize(r["name"]) == room]
            if len(segments) != 1 or catalog(hass)[eid]["platform"] != "dreame_vacuum":
                raise HomeAssistantError("That vacuum room is not available.")
            domain, service = "dreame_vacuum", "vacuum_clean_segment"
            payload["segments"] = segments
    elif action in {"tv_on", "tv_off", "mute"}:
        domain = "media_player"
        service = {"tv_on": "turn_on", "tv_off": "turn_off", "mute": "volume_mute"}[action]
        if action == "mute":
            payload["is_volume_muted"] = True
    else:
        if catalog(hass)[eid]["platform"] != "androidtv":
            raise HomeAssistantError("This TV does not support these Android TV commands.")
        domain, service = "androidtv", "adb_command"
        keys = {
            "pause": 127,
            "resume": 126,
            "louder": 24,
            "quieter": 25,
            "next": 166,
            "previous": 167,
        }
        if action in keys:
            payload["command"] = "input keyevent " + str(keys[action])
        elif action == "app":
            if str(value).casefold() not in APPS:
                raise HomeAssistantError("That TV app is not supported.")
            payload["command"] = (
                "monkey -p "
                + APPS[str(value).casefold()]
                + " -c android.intent.category.LEANBACK_LAUNCHER 1"
            )
        elif action == "channel":
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", str(value)):
                raise HomeAssistantError("Invalid catalog channel")
            payload["command"] = (
                "am start -n vip.soyspray.home/.HomeActivity --es play_channel " + str(value)
            )
    # Exposure and identity may change during a wake-up call.
    if eid != resolve(
        hass,
        action,
        data.get("target_name", ""),
        data.get("preferred_area_id", ""),
        data.get("area", ""),
    ):
        raise HomeAssistantError("The device is no longer exposed to voice.")
    if action in {"app", "channel"}:
        # HA can still report idle after the screen sleeps. KEYCODE_WAKEUP is
        # idempotent; unlike POWER it cannot turn an already awake screen off.
        await hass.services.async_call(
            "androidtv",
            "adb_command",
            {"entity_id": eid, "command": "input keyevent 224"},
            blocking=True,
            context=context,
        )
    if action == "channel":
        await hass.services.async_call(
            "media_player",
            "volume_mute",
            {"entity_id": eid, "is_volume_muted": False},
            blocking=True,
            context=context,
        )
    await hass.services.async_call(domain, service, payload, blocking=True, context=context)
    return {"speech": "Done.", "entity_id": eid, "command": action}


def setup_service(hass):
    async def handle(call):
        try:
            return await execute(hass, call.data, call.context)
        except HomeAssistantError as error:
            return {"speech": str(error), "error": True}

    hass.services.async_register(
        "gi_voice",
        "command",
        handle,
        schema=vol.Schema(
            {
                vol.Required("command"): vol.In(ACTIONS),
                vol.Optional("target_name", default=""): str,
                vol.Optional("preferred_area_id", default=""): str,
                vol.Optional("area", default=""): str,
                vol.Optional("value", default=""): vol.Any(str, int, float),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
