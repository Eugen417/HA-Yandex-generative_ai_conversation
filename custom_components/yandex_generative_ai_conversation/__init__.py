"""The Yandex AI Studio integration."""

import logging
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
    llm,
)

from .const import (
    CHAT_MODELS,
    CONF_CHAT_MODEL,
    CONF_IMAGE_MODEL,
    CONF_LLM_HASS_API,
    CONF_MAX_TOKENS,
    CONF_PROMPT,
    CONF_RECOMMENDED,
    CONF_TEMPERATURE,
    CONF_TTS_EMOTION,
    CONF_TTS_SPEED,
    CONF_TTS_VOICE,
    DEFAULT_AI_TASK_EVALUATE_NAME,
    DEFAULT_AI_TASK_IMAGE_NAME,
    DEFAULT_AI_TASK_NAME,
    DEFAULT_CHAT_MODEL,
    DEFAULT_CONVERSATION_NAME,
    DEFAULT_IMAGE_MODEL,
    DEFAULT_PROMPT,
    DEFAULT_STT_NAME,
    DEFAULT_TTS_EMOTION,
    DEFAULT_TTS_NAME,
    DEFAULT_TTS_SPEED,
    DEFAULT_TTS_VOICE,
    DOMAIN,
    PLATFORMS,
    RECOMMENDED_AI_TASK_EVALUATE_OPTIONS,
    RECOMMENDED_AI_TASK_IMAGE_OPTIONS,
    RECOMMENDED_AI_TASK_OPTIONS,
    RECOMMENDED_CONVERSATION_OPTIONS,
    RECOMMENDED_EVALUATE_MAX_TOKENS,
    RECOMMENDED_MAX_TOKENS,
    RECOMMENDED_STT_OPTIONS,
    RECOMMENDED_TEMPERATURE,
    RECOMMENDED_TTS_OPTIONS,
    SUBENTRY_TYPE_AI_TASK_EVALUATE,
    get_recommended_model,
)
from .helpers import is_disabled_chat_model, migrate_disabled_chat_model

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Yandex AI Studio from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = entry.data

    # Clean up legacy shared hub device so each subentry owns its own service device
    device_registry = dr.async_get(hass)
    for dev in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if (DOMAIN, entry.entry_id) in dev.identifiers:
            device_registry.async_remove_device(dev.id)

    entity_registry = er.async_get(hass)
    for ent in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        if ent.config_subentry_id is None or ent.config_subentry_id not in entry.subentries:
            entity_registry.async_remove(ent.entity_id)

    existing_types = {sub.subentry_type for sub in entry.subentries.values()}

    if "conversation" not in existing_types:
        raw_api = entry.options.get(CONF_LLM_HASS_API, [llm.LLM_API_ASSIST])
        if isinstance(raw_api, str):
            llm_apis = [raw_api] if raw_api != "none" else [llm.LLM_API_ASSIST]
        elif isinstance(raw_api, list) and raw_api and raw_api != ["none"]:
            llm_apis = raw_api
        else:
            llm_apis = [llm.LLM_API_ASSIST]

        conv_opts = {
            **RECOMMENDED_CONVERSATION_OPTIONS,
            CONF_LLM_HASS_API: llm_apis,
            CONF_CHAT_MODEL: entry.options.get(CONF_CHAT_MODEL, DEFAULT_CHAT_MODEL),
            CONF_PROMPT: entry.options.get(CONF_PROMPT, DEFAULT_PROMPT),
            CONF_TEMPERATURE: entry.options.get(CONF_TEMPERATURE, RECOMMENDED_TEMPERATURE),
            CONF_MAX_TOKENS: entry.options.get(CONF_MAX_TOKENS, RECOMMENDED_MAX_TOKENS),
        }
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(conv_opts),
                subentry_type="conversation",
                title=DEFAULT_CONVERSATION_NAME,
                unique_id=None,
            ),
        )
    else:
        for sub in list(entry.subentries.values()):
            if sub.subentry_type == "conversation":
                new_data = dict(sub.data)
                changed = False
                api_val = new_data.get(CONF_LLM_HASS_API)
                if api_val in ("none", ["none"]):
                    new_data[CONF_LLM_HASS_API] = [llm.LLM_API_ASSIST]
                    changed = True
                elif isinstance(api_val, str):
                    new_data[CONF_LLM_HASS_API] = [api_val]
                    changed = True
                if changed:
                    hass.config_entries.async_update_subentry(entry, sub, data=new_data)

    if "stt" not in existing_types:
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(RECOMMENDED_STT_OPTIONS),
                subentry_type="stt",
                title=DEFAULT_STT_NAME,
                unique_id=None,
            ),
        )
    else:
        for sub in list(entry.subentries.values()):
            if sub.subentry_type == "stt" and not sub.data:
                hass.config_entries.async_update_subentry(
                    entry, sub, data=dict(RECOMMENDED_STT_OPTIONS)
                )

    if "tts" not in existing_types:
        tts_opts = {
            **RECOMMENDED_TTS_OPTIONS,
            CONF_TTS_VOICE: entry.options.get(CONF_TTS_VOICE, DEFAULT_TTS_VOICE),
            CONF_TTS_EMOTION: entry.options.get(CONF_TTS_EMOTION, DEFAULT_TTS_EMOTION),
            CONF_TTS_SPEED: entry.options.get(CONF_TTS_SPEED, DEFAULT_TTS_SPEED),
        }
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(tts_opts),
                subentry_type="tts",
                title=DEFAULT_TTS_NAME,
                unique_id=None,
            ),
        )

    if "ai_task_data" not in existing_types:
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(RECOMMENDED_AI_TASK_OPTIONS),
                subentry_type="ai_task_data",
                title=DEFAULT_AI_TASK_NAME,
                unique_id=None,
            ),
        )
    else:
        for sub in list(entry.subentries.values()):
            if sub.subentry_type == "ai_task_data" and not sub.data:
                hass.config_entries.async_update_subentry(
                    entry, sub, data=dict(RECOMMENDED_AI_TASK_OPTIONS)
                )

    if "ai_task_image" not in existing_types:
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(RECOMMENDED_AI_TASK_IMAGE_OPTIONS),
                subentry_type="ai_task_image",
                title=DEFAULT_AI_TASK_IMAGE_NAME,
                unique_id=None,
            ),
        )
    else:
        for sub in list(entry.subentries.values()):
            if sub.subentry_type == "ai_task_image":
                if not sub.data or (
                    sub.data.get(CONF_RECOMMENDED, True)
                    and str(sub.data.get(CONF_IMAGE_MODEL, "")).startswith(
                        "yandex-art"
                    )
                ):
                    hass.config_entries.async_update_subentry(
                        entry,
                        sub,
                        data=dict(RECOMMENDED_AI_TASK_IMAGE_OPTIONS),
                    )

    if SUBENTRY_TYPE_AI_TASK_EVALUATE not in existing_types:
        hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(RECOMMENDED_AI_TASK_EVALUATE_OPTIONS),
                subentry_type=SUBENTRY_TYPE_AI_TASK_EVALUATE,
                title=DEFAULT_AI_TASK_EVALUATE_NAME,
                unique_id=None,
            ),
        )
    else:
        for sub in list(entry.subentries.values()):
            if sub.subentry_type == SUBENTRY_TYPE_AI_TASK_EVALUATE:
                if not sub.data:
                    hass.config_entries.async_update_subentry(
                        entry,
                        sub,
                        data=dict(RECOMMENDED_AI_TASK_EVALUATE_OPTIONS),
                    )
                elif int(sub.data.get(CONF_MAX_TOKENS, 0) or 0) in (
                    RECOMMENDED_MAX_TOKENS,
                    4096,
                ):
                    updated_eval = dict(sub.data)
                    updated_eval[CONF_MAX_TOKENS] = RECOMMENDED_EVALUATE_MAX_TOKENS
                    hass.config_entries.async_update_subentry(
                        entry,
                        sub,
                        data=updated_eval,
                    )

    canonical_bases = {m.removesuffix("/latest"): m for m in CHAT_MODELS}
    for sub in list(entry.subentries.values()):
        if sub.subentry_type in (
            "conversation",
            "ai_task_data",
            SUBENTRY_TYPE_AI_TASK_EVALUATE,
        ):
            rec_for_sub = get_recommended_model(sub.subentry_type)
            raw_m = str(sub.data.get(CONF_CHAT_MODEL, "")).strip()
            if sub.data.get(CONF_RECOMMENDED, True):
                if raw_m != rec_for_sub:
                    updated_sub = dict(sub.data)
                    updated_sub[CONF_CHAT_MODEL] = rec_for_sub
                    hass.config_entries.async_update_subentry(
                        entry, sub, data=updated_sub
                    )
            elif raw_m:
                migrated = migrate_disabled_chat_model(raw_m)
                base_m = migrated.removesuffix("/latest")
                if base_m in canonical_bases:
                    migrated = canonical_bases[base_m]
                if migrated != raw_m:
                    _LOGGER.info(
                        "Migrated subentry '%s' model from '%s' to '%s'",
                        sub.title,
                        raw_m,
                        migrated,
                    )
                    updated_sub = dict(sub.data)
                    updated_sub[CONF_CHAT_MODEL] = migrated
                    hass.config_entries.async_update_subentry(
                        entry, sub, data=updated_sub
                    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Ensure device registry model labels match current subentry models
    entry_devices = dr.async_entries_for_config_entry(
        device_registry, entry.entry_id
    )
    for sub in entry.subentries.values():
        dev = next(
            (
                d
                for d in entry_devices
                if (DOMAIN, sub.subentry_id) in d.identifiers
            ),
            None,
        )
        if dev is not None:
            rec_for_sub = get_recommended_model(sub.subentry_type)
            if sub.subentry_type == "ai_task_image":
                dev_model = str(sub.data.get("image_model") or DEFAULT_IMAGE_MODEL)
            elif sub.subentry_type == "stt":
                dev_model = str(sub.data.get("stt_model") or "general")
            elif sub.subentry_type == "tts":
                dev_model = str(sub.data.get(CONF_TTS_VOICE) or DEFAULT_TTS_VOICE)
            elif sub.data.get("recommended"):
                dev_model = rec_for_sub
            else:
                dev_model = str(sub.data.get(CONF_CHAT_MODEL) or rec_for_sub)
            if dev.model != dev_model:
                device_registry.async_update_device(dev.id, model=dev_model)

    entry.async_on_unload(entry.add_update_listener(async_update_options))

    return True


async def async_update_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok

