"""Real HA conversation -> YAML script -> device service boundary.

Existing light-only tests do not own TV packages, vacuum segments, room routing,
or misheard-name repair. These checks catch cross-room dispatch, silent expansion
from a room clean to a whole-house clean and a repaired name reaching the wrong
light, without running hardware or any network service.
"""

from pathlib import Path

import pytest
import yaml
from custom_components.gi_voice.const import DOMAIN
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry


@pytest.fixture
async def everyday(hass):
    await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, data={"api_key": "test", "lights": ["light.top"]})
    entry.add_to_hass(hass)
    areas = ar.async_get(hass)
    bedroom = areas.async_create("Bedroom")
    living = areas.async_create("Living Room")
    entities, devices = er.async_get(hass), dr.async_get(hass)
    definitions = [
        ("media_player", "androidtv", "TV", living.id, {"device_class": "tv"}),
        (
            "vacuum",
            "dreame_vacuum",
            "vacuum",
            living.id,
            {
                "selected_map": "Map 1",
                "rooms": {
                    "Map 1": [
                        {"id": 1, "name": "Dining Hall"},
                        {"id": 2, "name": "Bathroom"},
                        {"id": 3, "name": "Living Room"},
                    ]
                },
            },
        ),
        (
            "fan",
            "test",
            "Bedroom Fan",
            bedroom.id,
            {
                "preset_modes": ["Timer off", "1 hour", "2 hours"],
            },
        ),
        ("light", "test", "Top", bedroom.id, {}),
        ("light", "test", "Middle", bedroom.id, {}),
        ("light", "test", "Bottom", bedroom.id, {}),
        ("light", "group", "Peanut", bedroom.id, {}),
    ]
    ids = {}
    for domain, platform, name, area, attrs in definitions:
        device = devices.async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={(DOMAIN, name)}
        )
        devices.async_update_device(device.id, area_id=area)
        entity = entities.async_get_or_create(
            domain,
            platform,
            name,
            suggested_object_id=name,
            original_name=name,
            device_id=device.id,
        )
        hass.states.async_set(entity.entity_id, "on", {"friendly_name": name, **attrs})
        async_expose_entity(hass, "conversation", entity.entity_id, True)
        ids[name] = entity.entity_id
    # How Boris's "peanut" is usually heard; a registry alias, never code.
    entities.async_update_entity(ids["Peanut"], aliases=[None, "Pinette"])
    satellite = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "satellite")}
    )
    devices.async_update_device(satellite.id, area_id=bedroom.id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    config = await hass.async_add_executor_job(
        lambda: yaml.safe_load(
            (Path(__file__).parents[1] / "custom_components/gi_voice/intents.yaml").read_text()
        )
    )
    assert await async_setup_component(hass, "intent_script", {"intent_script": config})
    calls = []

    async def capture(call):
        calls.append((call.domain, call.service, dict(call.data)))

    for domain, services in {
        "light": ["turn_on", "turn_off"],
        "fan": ["turn_on", "turn_off", "set_percentage", "oscillate", "set_preset_mode"],
        "media_player": ["turn_on", "turn_off", "volume_mute"],
        "wake_on_lan": ["send_magic_packet"],
        "androidtv": ["adb_command"],
        "vacuum": ["start", "stop", "return_to_base"],
        "dreame_vacuum": ["vacuum_clean_segment"],
    }.items():
        for service in services:
            hass.services.async_register(domain, service, capture)
    await hass.async_block_till_done()
    for _domain, _platform, name, _area, attrs in definitions:
        hass.states.async_set(ids[name], "on", {"friendly_name": name, **attrs})
    return entry, ids, satellite.id, calls


async def say(hass, text, device=None):
    return await conversation.async_converse(
        hass,
        text,
        None,
        Context(),
        language="en",
        agent_id="conversation.gi_everyday",
        device_id=device,
    )


@pytest.mark.parametrize(
    "text,domain,service,data",
    [
        ("top on", "light", "turn_on", {"entity_id": "light.top"}),
        (
            "fan power one",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 33},
        ),
        (
            "fan power 1",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 33},
        ),
        ("фанспит ту", "fan", "set_percentage", {"entity_id": "fan.bedroom_fan", "percentage": 66}),
        ("darn fan on", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        ("dar on fan", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        (
            "fan power 2",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 66},
        ),
        (
            "fan power three",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 100},
        ),
        (
            "fan power too",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 66},
        ),
        ("fan power off", "fan", "turn_off", {"entity_id": "fan.bedroom_fan"}),
        ("включи вентилятор", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        ("пожалуйста выключи fan", "fan", "turn_off", {"entity_id": "fan.bedroom_fan"}),
        ("turn on вентилятор", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        (
            "поставь вентилятор на вторую скорость",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 66},
        ),
        (
            "включи поворот вентилятора",
            "fan",
            "oscillate",
            {"entity_id": "fan.bedroom_fan", "oscillating": True},
        ),
        (
            "установи таймер вентилятора на два часа",
            "fan",
            "set_preset_mode",
            {"entity_id": "fan.bedroom_fan", "preset_mode": "2 hours"},
        ),
        ("turn on the fan", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        ("I want some fresh air", "fan", "turn_on", {"entity_id": "fan.bedroom_fan"}),
        ("turn the bedroom fan off", "fan", "turn_off", {"entity_id": "fan.bedroom_fan"}),
        (
            "set fan speed to medium",
            "fan",
            "set_percentage",
            {"entity_id": "fan.bedroom_fan", "percentage": 66},
        ),
        (
            "make the fan swing",
            "fan",
            "oscillate",
            {"entity_id": "fan.bedroom_fan", "oscillating": True},
        ),
        (
            "stop fan swinging",
            "fan",
            "oscillate",
            {"entity_id": "fan.bedroom_fan", "oscillating": False},
        ),
        (
            "set fan timer for two hours",
            "fan",
            "set_preset_mode",
            {"entity_id": "fan.bedroom_fan", "preset_mode": "2 hours"},
        ),
        (
            "set fan timer for 2 hours",
            "fan",
            "set_preset_mode",
            {"entity_id": "fan.bedroom_fan", "preset_mode": "2 hours"},
        ),
        (
            "установи таймер вентилятора на 2 часа",
            "fan",
            "set_preset_mode",
            {"entity_id": "fan.bedroom_fan", "preset_mode": "2 hours"},
        ),
        (
            "cancel fan timer",
            "fan",
            "set_preset_mode",
            {"entity_id": "fan.bedroom_fan", "preset_mode": "Timer off"},
        ),
        (
            "middle to 30 percent",
            "light",
            "turn_on",
            {"entity_id": "light.middle", "brightness_pct": 30},
        ),
        (
            "Middle to 30%.",
            "light",
            "turn_on",
            {"entity_id": "light.middle", "brightness_pct": 30},
        ),
        ("TV off", "media_player", "turn_off", {"entity_id": "media_player.tv"}),
        (
            "T V louder.",
            "androidtv",
            "adb_command",
            {"entity_id": "media_player.tv", "command": "input keyevent 24"},
        ),
        (
            "vacuum the living room",
            "dreame_vacuum",
            "vacuum_clean_segment",
            {"entity_id": "vacuum.vacuum", "segments": [3]},
        ),
        (
            "vacuum the dining room",
            "dreame_vacuum",
            "vacuum_clean_segment",
            {"entity_id": "vacuum.vacuum", "segments": [1]},
        ),
        (
            "vacuum the bathroom",
            "dreame_vacuum",
            "vacuum_clean_segment",
            {"entity_id": "vacuum.vacuum", "segments": [2]},
        ),
        ("vacuum go home", "vacuum", "return_to_base", {"entity_id": "vacuum.vacuum"}),
        (
            "YouTube",
            "androidtv",
            "adb_command",
            {
                "entity_id": "media_player.tv",
                "command": "monkey -p app.smarttube.fdroid -c android.intent.category.LEANBACK_LAUNCHER 1",
            },
        ),
        (
            "oh teh veh prim",
            "androidtv",
            "adb_command",
            {
                "entity_id": "media_player.tv",
                "command": "am start -n vip.soyspray.home/.HomeActivity --es play_channel otv-prim",
            },
        ),
    ],
)
async def test_starters_reach_the_exact_device_service(
    hass, everyday, aioclient_mock, text, domain, service, data
):
    _, _, device, calls = everyday
    result = await say(hass, text, device)
    assert result.response.speech["plain"]["speech"] == "Done."
    expected = [(domain, service, data)]
    if text == "oh teh veh prim":
        # The app's player unmute cannot clear the TV's system mute.
        expected.insert(
            0,
            (
                "media_player",
                "volume_mute",
                {"entity_id": "media_player.tv", "is_volume_muted": False},
            ),
        )
    if text in {"YouTube", "oh teh veh prim"}:
        # The fixture reports on. A real TV may already be asleep before HA
        # updates, so app/channel launch must wake it without toggling power.
        expected.insert(
            0,
            (
                "androidtv",
                "adb_command",
                {"entity_id": "media_player.tv", "command": "input keyevent 224"},
            ),
        )
    assert calls == expected
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    "text",
    [
        "don't turn on top",
        "don't turn on the fan",
        "не включай вентилятор",
        "завтра включи вентилятор",
        "fan on fan off",
        "fan of",
        "выключи вентилятор потом",
        "включи поворот",
        "поставь вторую скорость",
        "set fan speed to high tomorrow",
        "set fan timer to 20 hours",
        "set fan timer to 2.5 hours",
        "No turn on top.",
        "нет включи TV",
        "не включай TV",
        "top on tomorrow",
        "do not set middle to 30%",
        "vacuum everywhere later",
        "my friend said TV on",
        "turn it on",
        "turn it off",
    ],
)
async def test_negation_future_and_pronouns_never_dispatch(hass, everyday, aioclient_mock, text):
    await say(hass, text)
    assert everyday[3] == []
    assert aioclient_mock.call_count == 0


async def test_fan_commands_respect_exposure_and_available_timer_presets(hass, everyday):
    _, ids, satellite, calls = everyday
    result = await say(hass, "set fan timer for four hours", satellite)
    assert "does not support" in result.response.speech["plain"]["speech"]
    assert calls == []
    async_expose_entity(hass, "conversation", ids["Bedroom Fan"], False)
    await say(hass, "turn on the fan", satellite)
    assert calls == []


async def test_second_room_prefers_its_tv_and_ambiguity_never_broadcasts(
    hass, everyday, aioclient_mock
):
    entry, ids, satellite, calls = everyday
    area = dr.async_get(hass).async_get(satellite).area_id
    entity = er.async_get(hass).async_get_or_create(
        "media_player", "androidtv", "second", suggested_object_id="second_tv", original_name="TV"
    )
    er.async_get(hass).async_update_entity(entity.entity_id, area_id=area)
    hass.states.async_set(entity.entity_id, "on", {"friendly_name": "TV", "device_class": "tv"})
    async_expose_entity(hass, "conversation", entity.entity_id, True)
    await say(hass, "TV off", satellite)
    assert calls[-1][2]["entity_id"] == entity.entity_id
    calls.clear()
    await say(hass, "TV off")
    assert calls == []
    async_expose_entity(hass, "conversation", entity.entity_id, False)
    await say(hass, "TV off", satellite)
    assert calls[-1][2]["entity_id"] == ids["TV"]


@pytest.mark.parametrize(
    "text,service,target",
    [
        ("Turn off PNET", "turn_off", "Peanut"),
        ("Turn on key net.", "turn_on", "Peanut"),
        ("Turn off in it.", "turn_off", "Peanut"),
        ("Darn on Pinette.", "turn_on", "Peanut"),
        ("Yeah. Turn on peanut.", "turn_on", "Peanut"),
        ("Turn of pinette.", "turn_off", "Peanut"),
        ("GI, turn on the middle light please", "turn_on", "Middle"),
        ("Could you switch the top light on for me?", "turn_on", "Top"),
        ("Turn off button", "turn_off", "Bottom"),
    ],
)
async def test_heard_light_commands_act_locally(
    hass, everyday, aioclient_mock, text, service, target
):
    """Real transcripts of Boris's speech; exact-grammar tests never see these."""
    _, ids, device, calls = everyday
    result = await say(hass, text, device)
    assert result.response.speech["plain"]["speech"] == "Done."
    assert calls == [("light", service, {"entity_id": ids[target]})]
    assert everyday[0].runtime_data.audit[-1]["route"] in {"local", "repaired"}
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    "text",
    [
        "Turn on the head.",
        "Turn on the internet.",
        "Turn off stop",
        "Turn on the tip.",
        "Turn off tap",
        "Go on, Peanut.",
        "Turn off Turn on Pet.",
        "There are no peanuts.",
        "Turn on PNET tomorrow",
        "Give the top light some power",
        "Peanut!",
        "The TV says turn on Pinette",
    ],
)
async def test_unclear_or_unknown_speech_never_acts_or_calls_out(
    hass, everyday, aioclient_mock, text
):
    """Only a clear name match is repaired; unmatched text has no cloud fallback."""
    _, _, device, calls = everyday
    result = await say(hass, text, device)
    assert calls == []
    assert everyday[0].runtime_data.audit[-1]["route"] == "declined"
    assert "haven't changed anything" in result.response.speech["plain"]["speech"]
    assert aioclient_mock.call_count == 0


async def test_a_name_that_sounds_like_two_lights_is_never_guessed(hass, everyday):
    _, _, device, calls = everyday
    entity = er.async_get(hass).async_get_or_create(
        "light", "test", "pinot", suggested_object_id="pinot", original_name="Pinot"
    )
    hass.states.async_set(entity.entity_id, "on", {"friendly_name": "Pinot"})
    async_expose_entity(hass, "conversation", entity.entity_id, True)
    await say(hass, "Turn off PNET", device)
    assert calls == []
    await say(hass, "Turn off Pinot", device)
    assert calls == [("light", "turn_off", {"entity_id": entity.entity_id})]


@pytest.mark.parametrize(
    "text,domain,service",
    [
        ("Shut the television down.", "media_player", "turn_off"),
        ("Put the middle light at 30%.", "light", "turn_on"),
        ("Clean the lounge", "dreame_vacuum", "vacuum_clean_segment"),
        ("Send the vacuum back to its dock", "vacuum", "return_to_base"),
        ("I want to watch O TV Prim", "androidtv", "adb_command"),
        ("Open Jellyfin on the TV please", "androidtv", "adb_command"),
    ],
)
async def test_common_phrasings_need_no_language_model(
    hass, everyday, aioclient_mock, text, domain, service
):
    """These used to go to DeepSeek; the starter grammar covers them locally."""
    _, _, device, calls = everyday
    result = await say(hass, text, device)
    assert result.response.speech["plain"]["speech"] == "Done."
    assert calls[-1][:2] == (domain, service)
    assert aioclient_mock.call_count == 0


async def test_unavailable_tv_wakes_only_its_registered_mac(hass, everyday, monkeypatch):
    """A sleeping TV must reconnect before power-on; ordinary awake service tests cannot own this."""
    _, ids, device, calls = everyday
    eid = ids["TV"]
    entry = er.async_get(hass).async_get(eid)
    dr.async_get(hass).async_update_device(
        entry.device_id, merge_connections={("mac", "00:11:22:33:44:55")}
    )
    attrs = dict(hass.states.get(eid).attributes)
    hass.states.async_set(eid, "unavailable", attrs)
    monkeypatch.setenv("GI_VOICE_BROADCAST_ADDRESS", "192.0.2.255")

    async def reconnect(call):
        assert call.data["entity_id"] == eid
        hass.states.async_set(eid, "off", attrs)

    hass.services.async_register("homeassistant", "update_entity", reconnect)
    result = await say(hass, "TV on", device)
    assert result.response.speech["plain"]["speech"] == "Done."
    assert calls == [
        (
            "wake_on_lan",
            "send_magic_packet",
            {"mac": "00:11:22:33:44:55", "broadcast_address": "192.0.2.255"},
        ),
        ("media_player", "turn_on", {"entity_id": eid}),
    ]
