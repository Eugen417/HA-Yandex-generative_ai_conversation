"""Config flow for Yandex AI Studio integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

import voluptuous as vol

try:
    import probatio
    from homeassistant import data_entry_flow as _data_entry_flow

    _HAS_FIELD_VISIBILITY = hasattr(_data_entry_flow, "Optional")
except ImportError:
    probatio = None  # type: ignore[assignment]
    _data_entry_flow = None  # type: ignore[assignment]
    _HAS_FIELD_VISIBILITY = False

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_API_KEY, CONF_LLM_HASS_API, CONF_NAME, CONF_PROMPT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CHAT_MODEL_LABELS,
    CHAT_MODELS,
    CONF_CHAT_MODEL,
    CONF_DISABLE_DATA_LOGGING,
    CONF_FOLDER_ID,
    CONF_IMAGE_MODEL,
    CONF_IMAGE_SEARCH,
    CONF_MAX_TOKENS,
    CONF_REASONING_EFFORT,
    CONF_RECOMMENDED,
    CONF_STREAMING,
    CONF_STT_LANGUAGE,
    CONF_STT_MODEL,
    CONF_TEMPERATURE,
    CONF_TTS_EMOTION,
    CONF_TTS_PITCH_SHIFT,
    CONF_TTS_SPEED,
    CONF_TTS_VOICE,
    CONF_WEB_SEARCH,
    DEFAULT_AI_TASK_EVALUATE_NAME,
    DEFAULT_AI_TASK_IMAGE_NAME,
    DEFAULT_AI_TASK_NAME,
    DEFAULT_CHAT_MODEL,
    DEFAULT_CONVERSATION_NAME,
    DEFAULT_DISABLE_DATA_LOGGING,
    DEFAULT_IMAGE_MODEL,
    DEFAULT_IMAGE_SEARCH,
    DEFAULT_PROMPT,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_STREAMING,
    DEFAULT_STT_LANGUAGE,
    DEFAULT_STT_MODEL,
    DEFAULT_STT_NAME,
    DEFAULT_TITLE,
    DEFAULT_TTS_EMOTION,
    DEFAULT_TTS_NAME,
    DEFAULT_TTS_PITCH_SHIFT,
    DEFAULT_TTS_SPEED,
    DEFAULT_TTS_VOICE,
    DEFAULT_WEB_SEARCH,
    DOMAIN,
    IMAGE_MODEL_LABELS,
    IMAGE_MODELS,
    REASONING_EFFORT_OPTIONS,
    RECOMMENDED_AI_TASK_EVALUATE_OPTIONS,
    RECOMMENDED_AI_TASK_IMAGE_OPTIONS,
    RECOMMENDED_AI_TASK_OPTIONS,
    RECOMMENDED_CONVERSATION_OPTIONS,
    RECOMMENDED_EVALUATE_MAX_TOKENS,
    RECOMMENDED_EVALUATE_TEMPERATURE,
    RECOMMENDED_MAX_TOKENS,
    RECOMMENDED_STT_OPTIONS,
    RECOMMENDED_TEMPERATURE,
    RECOMMENDED_TTS_OPTIONS,
    STT_LANGUAGES,
    STT_MODELS,
    SUBENTRY_TYPE_AI_TASK_EVALUATE,
    TTS_EMOTION_OPTIONS,
    TTS_VOICE_OPTIONS,
    get_recommended_model,
)
from .helpers import (
    YandexAuthError,
    YandexConnectionError,
    async_validate_credentials_and_fetch_models,
    is_disabled_chat_model,
    migrate_disabled_chat_model,
    normalize_discovered_models,
)

_NOT_RECOMMENDED_CONDITION: dict[str, Any] = {
    "field": CONF_RECOMMENDED,
    "value": False,
}


def _schema_req(key: str, *, default: Any = vol.UNDEFINED) -> Any:
    """Build a Required marker compatible with probatio (HA 2026.11+) or voluptuous."""
    if _HAS_FIELD_VISIBILITY and probatio is not None:
        if default is vol.UNDEFINED:
            return probatio.Required(key)
        return probatio.Required(key, default=default)
    if default is vol.UNDEFINED:
        return vol.Required(key)
    return vol.Required(key, default=default)


def _schema_opt(
    key: str,
    *,
    default: Any = vol.UNDEFINED,
    description: dict[str, Any] | None = None,
    visible_when_not_recommended: bool = False,
) -> Any:
    """Build an Optional marker with client-side visibility on HA 2026.11+."""
    kwargs: dict[str, Any] = {}
    if default is not vol.UNDEFINED:
        kwargs["default"] = default
    if description is not None:
        kwargs["description"] = description
    if _HAS_FIELD_VISIBILITY and _data_entry_flow is not None:
        if visible_when_not_recommended:
            kwargs["visible"] = dict(_NOT_RECOMMENDED_CONDITION)
        return _data_entry_flow.Optional(key, **kwargs)
    return vol.Optional(key, **kwargs)


def _wrap_subentry_schema(schema: dict[Any, Any]) -> Any:
    """Wrap subentry schema in probatio.Schema (HA 2026.11+) or vol.Schema."""
    if _HAS_FIELD_VISIBILITY and probatio is not None:
        return probatio.Schema(schema)
    return vol.Schema(schema)


class YandexAIConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Yandex AI Studio."""

    VERSION = 1

    @staticmethod
    def _build_main_schema(defaults: Mapping[str, Any], *, include_name: bool) -> vol.Schema:
        """Build schema for initial setup or reconfigure step."""
        fields_dict: dict[Any, Any] = {}
        if include_name:
            fields_dict[
                vol.Required("name", default=defaults.get("name", DEFAULT_TITLE))
            ] = TextSelector()
        fields_dict.update(
            {
                vol.Required(
                    CONF_FOLDER_ID, default=defaults.get(CONF_FOLDER_ID, "")
                ): TextSelector(),
                vol.Required(
                    CONF_API_KEY, default=defaults.get(CONF_API_KEY, "")
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Optional(
                    CONF_DISABLE_DATA_LOGGING,
                    default=defaults.get(
                        CONF_DISABLE_DATA_LOGGING, DEFAULT_DISABLE_DATA_LOGGING
                    ),
                ): BooleanSelector(),
            }
        )
        return vol.Schema(fields_dict)

    async def _async_validate_form_input(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, dict[str, str]]:
        """Validate Folder ID and API Key / IAM token against Yandex API."""
        errors: dict[str, str] = {}
        clean_folder = str(user_input[CONF_FOLDER_ID]).strip()
        clean_key = str(user_input[CONF_API_KEY]).strip()
        disable_logging = bool(
            user_input.get(CONF_DISABLE_DATA_LOGGING, DEFAULT_DISABLE_DATA_LOGGING)
        )
        try:
            await async_validate_credentials_and_fetch_models(
                self.hass,
                clean_key,
                clean_folder,
                disable_data_logging=disable_logging,
            )
        except YandexAuthError:
            errors["base"] = "invalid_auth"
        except YandexConnectionError:
            errors["base"] = "cannot_connect"
        except Exception:  # noqa: BLE001
            errors["base"] = "unknown"
        else:
            return (
                {
                    CONF_FOLDER_ID: clean_folder,
                    CONF_API_KEY: clean_key,
                    CONF_DISABLE_DATA_LOGGING: disable_logging,
                },
                errors,
            )
        return None, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step with live credential validation."""
        errors: dict[str, str] = {}
        if user_input is not None:
            clean_folder = str(user_input[CONF_FOLDER_ID]).strip()
            for existing in self._async_current_entries():
                if str(existing.data.get(CONF_FOLDER_ID, "")).strip() == clean_folder:
                    return self.async_abort(reason="already_configured")

            entry_data, errors = await self._async_validate_form_input(user_input)
            if entry_data is not None:
                name = str(user_input.get("name") or DEFAULT_TITLE).strip()
                return self.async_create_entry(
                    title=name,
                    data=entry_data,
                    subentries=[
                        {
                            "subentry_type": "conversation",
                            "data": RECOMMENDED_CONVERSATION_OPTIONS,
                            "title": DEFAULT_CONVERSATION_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "tts",
                            "data": RECOMMENDED_TTS_OPTIONS,
                            "title": DEFAULT_TTS_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "ai_task_data",
                            "data": RECOMMENDED_AI_TASK_OPTIONS,
                            "title": DEFAULT_AI_TASK_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "ai_task_image",
                            "data": RECOMMENDED_AI_TASK_IMAGE_OPTIONS,
                            "title": DEFAULT_AI_TASK_IMAGE_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": SUBENTRY_TYPE_AI_TASK_EVALUATE,
                            "data": RECOMMENDED_AI_TASK_EVALUATE_OPTIONS,
                            "title": DEFAULT_AI_TASK_EVALUATE_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "stt",
                            "data": RECOMMENDED_STT_OPTIONS,
                            "title": DEFAULT_STT_NAME,
                            "unique_id": None,
                        },
                    ],
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self._build_main_schema(user_input or {}, include_name=True),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow updating Folder ID, API Key, and data logging privacy flag."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            entry_data, errors = await self._async_validate_form_input(user_input)
            if entry_data is not None:
                return self.async_update_and_abort(
                    reconfigure_entry,
                    data_updates=entry_data,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._build_main_schema(
                user_input or reconfigure_entry.data, include_name=False
            ),
            errors=errors,
        )

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentries supported by this integration."""
        return {
            "conversation": YandexAISubentryFlowHandler,
            "stt": YandexAISubentryFlowHandler,
            "tts": YandexAISubentryFlowHandler,
            "ai_task_data": YandexAISubentryFlowHandler,
            "ai_task_image": YandexAISubentryFlowHandler,
            SUBENTRY_TYPE_AI_TASK_EVALUATE: YandexAISubentryFlowHandler,
        }




class YandexAISubentryFlowHandler(ConfigSubentryFlow):
    """Flow for managing Yandex AI Studio subentries."""

    last_rendered_recommended: bool = True
    _discovered_models: list[str] | None = None

    @property
    def _is_new(self) -> bool:
        """Return if this is a new subentry."""
        return self.source == "user"

    async def _async_get_discovered_models(self) -> list[str]:
        """Fetch live models list from /v1/models once per subentry flow."""
        if self._discovered_models is not None:
            return self._discovered_models
        if self._subentry_type not in (
            "conversation",
            "ai_task_data",
            "ai_task_image",
            SUBENTRY_TYPE_AI_TASK_EVALUATE,
        ):
            self._discovered_models = []
            return []

        entry = self._get_entry()
        try:
            raw_ids = await async_validate_credentials_and_fetch_models(
                self.hass,
                str(entry.data.get(CONF_API_KEY, "")),
                str(entry.data.get(CONF_FOLDER_ID, "")),
                disable_data_logging=bool(
                    entry.data.get(
                        CONF_DISABLE_DATA_LOGGING, DEFAULT_DISABLE_DATA_LOGGING
                    )
                ),
            )
            prefix = "art" if self._subentry_type == "ai_task_image" else "gpt"
            self._discovered_models = normalize_discovered_models(
                raw_ids, str(entry.data.get(CONF_FOLDER_ID, "")), prefix
            )
        except Exception:  # noqa: BLE001
            self._discovered_models = []
        return self._discovered_models

    async def async_step_set_options(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Set subentry options."""
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        discovered = await self._async_get_discovered_models()

        if user_input is None:
            if self._is_new:
                if self._subentry_type == "tts":
                    options = RECOMMENDED_TTS_OPTIONS.copy()
                elif self._subentry_type == "stt":
                    options = RECOMMENDED_STT_OPTIONS.copy()
                elif self._subentry_type == "ai_task_data":
                    options = RECOMMENDED_AI_TASK_OPTIONS.copy()
                elif self._subentry_type == "ai_task_image":
                    options = RECOMMENDED_AI_TASK_IMAGE_OPTIONS.copy()
                elif self._subentry_type == SUBENTRY_TYPE_AI_TASK_EVALUATE:
                    options = RECOMMENDED_AI_TASK_EVALUATE_OPTIONS.copy()
                else:
                    options = RECOMMENDED_CONVERSATION_OPTIONS.copy()
            else:
                options = self._get_reconfigure_subentry().data.copy()

            self.last_rendered_recommended = bool(
                options.get(CONF_RECOMMENDED, True)
            )
        else:
            if (
                not _HAS_FIELD_VISIBILITY
                and CONF_RECOMMENDED in user_input
                and bool(user_input[CONF_RECOMMENDED]) != self.last_rendered_recommended
            ):
                self.last_rendered_recommended = bool(user_input[CONF_RECOMMENDED])
                base_opts = (
                    {}
                    if self._is_new
                    else self._get_reconfigure_subentry().data.copy()
                )
                options = {**base_opts, **user_input}
                if (
                    self._subentry_type == "conversation"
                    and CONF_LLM_HASS_API not in user_input
                ):
                    options[CONF_LLM_HASS_API] = []
                schema = _yandex_config_option_schema(
                    self.hass,
                    self._is_new,
                    self._subentry_type,
                    options,
                    discovered,
                )
                return self.async_show_form(
                    step_id="set_options",
                    data_schema=_wrap_subentry_schema(schema),
                )

            if self._subentry_type == "conversation":
                user_input[CONF_LLM_HASS_API] = list(
                    user_input.get(CONF_LLM_HASS_API) or []
                )
            elif user_input.get(CONF_LLM_HASS_API) is None:
                user_input.pop(CONF_LLM_HASS_API, None)

            if user_input.get(CONF_RECOMMENDED):
                rec_model = get_recommended_model(self._subentry_type)
                if self._subentry_type in ("conversation", "ai_task_data"):
                    user_input[CONF_CHAT_MODEL] = rec_model
                    user_input[CONF_TEMPERATURE] = RECOMMENDED_TEMPERATURE
                    user_input[CONF_MAX_TOKENS] = RECOMMENDED_MAX_TOKENS
                    user_input[CONF_REASONING_EFFORT] = DEFAULT_REASONING_EFFORT
                elif self._subentry_type == "ai_task_image":
                    user_input[CONF_IMAGE_MODEL] = DEFAULT_IMAGE_MODEL
                elif self._subentry_type == SUBENTRY_TYPE_AI_TASK_EVALUATE:
                    user_input[CONF_CHAT_MODEL] = rec_model
                    user_input[CONF_TEMPERATURE] = RECOMMENDED_EVALUATE_TEMPERATURE
                    user_input[CONF_MAX_TOKENS] = RECOMMENDED_EVALUATE_MAX_TOKENS
                    user_input[CONF_REASONING_EFFORT] = DEFAULT_REASONING_EFFORT

            if self._is_new:
                return self.async_create_entry(
                    title=user_input.pop(CONF_NAME),
                    data=user_input,
                )

            entry = self._get_entry()
            return self.async_update_and_abort(
                entry,
                self._get_reconfigure_subentry(),
                data=user_input,
            )

        schema = _yandex_config_option_schema(
            self.hass, self._is_new, self._subentry_type, options, discovered
        )
        return self.async_show_form(
            step_id="set_options",
            data_schema=_wrap_subentry_schema(schema),
        )

    async_step_reconfigure = async_step_set_options
    async_step_user = async_step_set_options


def _yandex_config_option_schema(
    hass: HomeAssistant,
    is_new: bool,
    subentry_type: str,
    options: Mapping[str, Any],
    discovered_models: list[str] | None = None,
) -> dict[Any, Any]:
    """Return a schema for Yandex AI Studio subentry options."""
    if is_new:
        if subentry_type == "tts":
            default_name = DEFAULT_TTS_NAME
        elif subentry_type == "stt":
            default_name = DEFAULT_STT_NAME
        elif subentry_type == "ai_task_data":
            default_name = DEFAULT_AI_TASK_NAME
        elif subentry_type == "ai_task_image":
            default_name = DEFAULT_AI_TASK_IMAGE_NAME
        elif subentry_type == SUBENTRY_TYPE_AI_TASK_EVALUATE:
            default_name = DEFAULT_AI_TASK_EVALUATE_NAME
        else:
            default_name = DEFAULT_CONVERSATION_NAME
        schema: dict[Any, Any] = {
            _schema_req(CONF_NAME, default=default_name): str,
        }
    else:
        schema = {}

    merged_chat_models = list(CHAT_MODELS)
    merged_image_models = list(IMAGE_MODELS)
    canonical_bases = {m.removesuffix("/latest"): m for m in merged_chat_models}
    seen_chat_bases = set(canonical_bases.keys())

    raw_current = str(options.get(CONF_CHAT_MODEL, "")).strip()
    current_model = migrate_disabled_chat_model(raw_current) if raw_current else ""
    if current_model:
        cur_base = current_model.removesuffix("/latest")
        if cur_base in canonical_bases:
            current_model = canonical_bases[cur_base]
        elif (
            current_model not in merged_chat_models
            and not is_disabled_chat_model(current_model)
        ):
            merged_chat_models.insert(0, current_model)
            seen_chat_bases.add(cur_base)

    for dm in discovered_models or []:
        if subentry_type == "ai_task_image":
            if dm not in merged_image_models:
                merged_image_models.append(dm)
        else:
            if is_disabled_chat_model(dm) or dm in ("yandexgpt/latest", "yandexgpt/rc"):
                continue
            dm_base = dm.removesuffix("/latest")
            if dm not in merged_chat_models and dm_base not in seen_chat_bases:
                merged_chat_models.append(dm)
                seen_chat_bases.add(dm_base)

    chat_model_choices = [
        SelectOptionDict(label=CHAT_MODEL_LABELS.get(m, m), value=m)
        for m in merged_chat_models
    ]
    image_model_choices = [
        SelectOptionDict(label=IMAGE_MODEL_LABELS.get(m, m), value=m)
        for m in merged_image_models
    ]

    is_recommended = bool(options.get(CONF_RECOMMENDED, True))
    show_model_fields = _HAS_FIELD_VISIBILITY or not is_recommended
    rec_chat_model = get_recommended_model(subentry_type)
    selected_chat_model = (
        rec_chat_model
        if is_recommended
        else (current_model or rec_chat_model)
    )
    selected_image_model = (
        DEFAULT_IMAGE_MODEL
        if is_recommended
        else str(options.get(CONF_IMAGE_MODEL) or DEFAULT_IMAGE_MODEL)
    )
    selected_reasoning = (
        DEFAULT_REASONING_EFFORT
        if is_recommended
        else str(options.get(CONF_REASONING_EFFORT) or DEFAULT_REASONING_EFFORT)
    )
    selected_conv_temp = (
        RECOMMENDED_TEMPERATURE
        if is_recommended
        else options.get(CONF_TEMPERATURE, RECOMMENDED_TEMPERATURE)
    )
    selected_conv_max_tokens = (
        RECOMMENDED_MAX_TOKENS
        if is_recommended
        else options.get(CONF_MAX_TOKENS, RECOMMENDED_MAX_TOKENS)
    )
    selected_eval_temp = (
        RECOMMENDED_EVALUATE_TEMPERATURE
        if is_recommended
        else options.get(CONF_TEMPERATURE, RECOMMENDED_EVALUATE_TEMPERATURE)
    )
    selected_eval_max_tokens = (
        RECOMMENDED_EVALUATE_MAX_TOKENS
        if is_recommended
        else options.get(CONF_MAX_TOKENS, RECOMMENDED_EVALUATE_MAX_TOKENS)
    )

    if subentry_type == "conversation":
        hass_apis = [
            SelectOptionDict(label=api.name, value=api.id)
            for api in llm.async_get_apis(hass)
        ]
        suggested_apis = options.get(CONF_LLM_HASS_API)
        if isinstance(suggested_apis, str):
            suggested_apis = [suggested_apis] if suggested_apis != "none" else []
        elif not isinstance(suggested_apis, list):
            suggested_apis = []
        known_apis = {api.id for api in llm.async_get_apis(hass)}
        suggested_apis = [a for a in suggested_apis if a in known_apis]

        schema.update(
            {
                _schema_opt(
                    CONF_PROMPT,
                    description={
                        "suggested_value": options.get(CONF_PROMPT, DEFAULT_PROMPT)
                    },
                    default=options.get(CONF_PROMPT, DEFAULT_PROMPT),
                ): TemplateSelector(),
                _schema_opt(
                    CONF_LLM_HASS_API,
                    description={"suggested_value": suggested_apis},
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=hass_apis,
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                _schema_opt(
                    CONF_WEB_SEARCH,
                    default=bool(options.get(CONF_WEB_SEARCH, DEFAULT_WEB_SEARCH)),
                ): BooleanSelector(),
                _schema_opt(
                    CONF_IMAGE_SEARCH,
                    default=bool(options.get(CONF_IMAGE_SEARCH, DEFAULT_IMAGE_SEARCH)),
                ): BooleanSelector(),
                _schema_opt(
                    CONF_STREAMING,
                    default=bool(options.get(CONF_STREAMING, DEFAULT_STREAMING)),
                ): BooleanSelector(),
                _schema_opt(
                    CONF_RECOMMENDED,
                    default=is_recommended,
                ): bool,
            }
        )
        if show_model_fields:
            schema.update(
                {
                    _schema_opt(
                        CONF_CHAT_MODEL,
                        description={"suggested_value": selected_chat_model},
                        default=selected_chat_model,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=chat_model_choices,
                            mode=SelectSelectorMode.DROPDOWN,
                            custom_value=True,
                        )
                    ),
                    _schema_opt(
                        CONF_REASONING_EFFORT,
                        description={"suggested_value": selected_reasoning},
                        default=selected_reasoning,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=REASONING_EFFORT_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key=CONF_REASONING_EFFORT,
                        )
                    ),
                    _schema_opt(
                        CONF_TEMPERATURE,
                        description={"suggested_value": selected_conv_temp},
                        default=selected_conv_temp,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0.0, max=1.0, step=0.05, mode=NumberSelectorMode.SLIDER
                        )
                    ),
                    _schema_opt(
                        CONF_MAX_TOKENS,
                        description={"suggested_value": selected_conv_max_tokens},
                        default=selected_conv_max_tokens,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=100, max=8000, step=100, mode=NumberSelectorMode.BOX
                        )
                    ),
                }
            )

    elif subentry_type == "stt":
        stt_model_choices = [SelectOptionDict(label=m, value=m) for m in STT_MODELS]
        stt_lang_choices = [
            SelectOptionDict(label=lang, value=lang) for lang in STT_LANGUAGES
        ]
        schema.update(
            {
                _schema_opt(
                    CONF_STT_MODEL,
                    default=options.get(CONF_STT_MODEL, DEFAULT_STT_MODEL),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=stt_model_choices,
                        mode=SelectSelectorMode.DROPDOWN,
                        custom_value=True,
                    )
                ),
                _schema_opt(
                    CONF_STT_LANGUAGE,
                    default=options.get(CONF_STT_LANGUAGE, DEFAULT_STT_LANGUAGE),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=stt_lang_choices,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
    elif subentry_type == "tts":
        schema.update(
            {
                _schema_opt(
                    CONF_TTS_VOICE,
                    default=options.get(CONF_TTS_VOICE, DEFAULT_TTS_VOICE),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=TTS_VOICE_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key=CONF_TTS_VOICE,
                    )
                ),
                _schema_opt(
                    CONF_TTS_EMOTION,
                    default=options.get(CONF_TTS_EMOTION, DEFAULT_TTS_EMOTION),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=TTS_EMOTION_OPTIONS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key=CONF_TTS_EMOTION,
                    )
                ),
                _schema_opt(
                    CONF_TTS_SPEED,
                    default=options.get(CONF_TTS_SPEED, DEFAULT_TTS_SPEED),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=3.0, step=0.1, mode=NumberSelectorMode.SLIDER
                    )
                ),
                _schema_opt(
                    CONF_TTS_PITCH_SHIFT,
                    default=options.get(CONF_TTS_PITCH_SHIFT, DEFAULT_TTS_PITCH_SHIFT),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=-1000,
                        max=1000,
                        step=50,
                        unit_of_measurement="Hz",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
            }
        )
    elif subentry_type == "ai_task_data":
        schema.update(
            {
                _schema_opt(
                    CONF_WEB_SEARCH,
                    default=bool(options.get(CONF_WEB_SEARCH, DEFAULT_WEB_SEARCH)),
                ): BooleanSelector(),
                _schema_opt(
                    CONF_IMAGE_SEARCH,
                    default=bool(options.get(CONF_IMAGE_SEARCH, DEFAULT_IMAGE_SEARCH)),
                ): BooleanSelector(),
                _schema_opt(
                    CONF_RECOMMENDED,
                    default=is_recommended,
                ): bool,
            }
        )
        if show_model_fields:
            schema.update(
                {
                    _schema_opt(
                        CONF_CHAT_MODEL,
                        description={"suggested_value": selected_chat_model},
                        default=selected_chat_model,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=chat_model_choices,
                            mode=SelectSelectorMode.DROPDOWN,
                            custom_value=True,
                        )
                    ),
                    _schema_opt(
                        CONF_REASONING_EFFORT,
                        description={"suggested_value": selected_reasoning},
                        default=selected_reasoning,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=REASONING_EFFORT_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key=CONF_REASONING_EFFORT,
                        )
                    ),
                    _schema_opt(
                        CONF_TEMPERATURE,
                        description={"suggested_value": selected_conv_temp},
                        default=selected_conv_temp,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0.0, max=1.0, step=0.05, mode=NumberSelectorMode.SLIDER
                        )
                    ),
                    _schema_opt(
                        CONF_MAX_TOKENS,
                        description={"suggested_value": selected_conv_max_tokens},
                        default=selected_conv_max_tokens,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=100, max=8000, step=100, mode=NumberSelectorMode.BOX
                        )
                    ),
                }
            )
    elif subentry_type == "ai_task_image":
        schema.update(
            {
                _schema_opt(
                    CONF_RECOMMENDED,
                    default=is_recommended,
                ): bool,
            }
        )
        if show_model_fields:
            schema.update(
                {
                    _schema_opt(
                        CONF_IMAGE_MODEL,
                        description={"suggested_value": selected_image_model},
                        default=selected_image_model,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=image_model_choices,
                            mode=SelectSelectorMode.DROPDOWN,
                            custom_value=True,
                        )
                    ),
                }
            )
    elif subentry_type == SUBENTRY_TYPE_AI_TASK_EVALUATE:
        schema.update(
            {
                _schema_opt(
                    CONF_RECOMMENDED,
                    default=is_recommended,
                ): bool,
            }
        )
        if show_model_fields:
            schema.update(
                {
                    _schema_opt(
                        CONF_CHAT_MODEL,
                        description={"suggested_value": selected_chat_model},
                        default=selected_chat_model,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=chat_model_choices,
                            mode=SelectSelectorMode.DROPDOWN,
                            custom_value=True,
                        )
                    ),
                    _schema_opt(
                        CONF_REASONING_EFFORT,
                        description={"suggested_value": selected_reasoning},
                        default=selected_reasoning,
                        visible_when_not_recommended=True,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=REASONING_EFFORT_OPTIONS,
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key=CONF_REASONING_EFFORT,
                        )
                    ),
                    _schema_opt(
                        CONF_TEMPERATURE,
                        description={"suggested_value": selected_eval_temp},
                        default=selected_eval_temp,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0.0, max=1.0, step=0.05, mode=NumberSelectorMode.SLIDER
                        )
                    ),
                    _schema_opt(
                        CONF_MAX_TOKENS,
                        description={"suggested_value": selected_eval_max_tokens},
                        default=selected_eval_max_tokens,
                        visible_when_not_recommended=True,
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=100, max=8000, step=100, mode=NumberSelectorMode.BOX
                        )
                    ),
                }
            )

    return schema

