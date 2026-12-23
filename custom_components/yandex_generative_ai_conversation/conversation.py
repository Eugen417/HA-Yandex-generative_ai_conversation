"""Conversation support for the Yandex AI Studio integration."""

import logging
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT, MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DEFAULT_CHAT_MODEL, DOMAIN
from .entity import YandexAIBaseLLMEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up conversation entities."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type != "conversation":
            continue

        async_add_entities(
            [YandexAIConversationEntity(config_entry, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class YandexAIConversationEntity(
    conversation.ConversationEntity,
    conversation.AbstractConversationAgent,
    YandexAIBaseLLMEntity,
):
    """Yandex AI Studio conversation agent."""

    _attr_supports_streaming = True

    def __init__(self, entry: ConfigEntry, subentry: ConfigSubentry) -> None:
        """Initialize the agent."""
        super().__init__(entry, subentry, DEFAULT_CHAT_MODEL)
        llm_hass_api = self.subentry.data.get(CONF_LLM_HASS_API)
        if llm_hass_api and llm_hass_api != "none" and llm_hass_api != ["none"]:
            self._attr_supported_features = (
                conversation.ConversationEntityFeature.CONTROL
            )

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Return a list of supported languages."""
        return MATCH_ALL

    def _is_primary_conversation_subentry(self) -> bool:
        """Return True if this entity belongs to the first conversation subentry."""
        first_conv = next(
            (
                sub.subentry_id
                for sub in self.entry.subentries.values()
                if sub.subentry_type == "conversation"
            ),
            None,
        )
        return first_conv == self.subentry.subentry_id

    async def async_added_to_hass(self) -> None:
        """When entity is added to Home Assistant."""
        await super().async_added_to_hass()
        if self._is_primary_conversation_subentry():
            conversation.async_set_agent(self.hass, self.entry, self)

    async def async_will_remove_from_hass(self) -> None:
        """When entity will be removed from Home Assistant."""
        if self._is_primary_conversation_subentry():
            conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    async def _async_filter_llm_apis_for_context(
        self,
        raw_apis: list[str] | str | None,
        llm_context: llm.LLMContext,
    ) -> list[str] | None:
        """Drop admin-only LLM APIs when invoked from a non-admin voice satellite."""
        api_list: list[str] = []
        if isinstance(raw_apis, list):
            api_list = [a for a in raw_apis if a and a != "none"]
        elif isinstance(raw_apis, str) and raw_apis and raw_apis != "none":
            api_list = [raw_apis]

        if not api_list:
            return None

        is_admin = False
        if (
            llm_context.context is not None
            and llm_context.context.user_id is not None
            and (
                user := await self.hass.auth.async_get_user(
                    llm_context.context.user_id
                )
            )
            is not None
        ):
            is_admin = bool(user.is_admin)

        if is_admin:
            return api_list

        registered = {api.id: api for api in llm.async_get_apis(self.hass)}
        allowed: list[str] = []
        skipped: list[str] = []
        for api_id in api_list:
            api_obj = registered.get(api_id)
            if api_obj is not None and getattr(api_obj, "requires_admin", False):
                skipped.append(api_id)
            else:
                allowed.append(api_id)

        if skipped:
            _LOGGER.debug(
                "Skipping admin-only LLM APIs %s for non-admin voice satellite request",
                skipped,
            )

        return allowed or None

    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Call the API."""
        options = self.subentry.data
        llm_context = user_input.as_llm_context(DOMAIN)
        llm_apis = await self._async_filter_llm_apis_for_context(
            options.get(CONF_LLM_HASS_API),
            llm_context,
        )

        try:
            await chat_log.async_provide_llm_data(
                llm_context,
                llm_apis,
                options.get(CONF_PROMPT),
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            return err.as_conversation_result()

        await self._async_handle_chat_log(chat_log)

        return conversation.async_get_result_from_chat_log(user_input, chat_log)

