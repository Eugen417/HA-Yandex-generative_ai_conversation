"""AI Task integration for Yandex AI Studio."""

import base64
from json import JSONDecodeError
import logging
from typing import override

import aiohttp

from homeassistant.components import ai_task, conversation
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.json import json_loads

from .const import (
    CONF_IMAGE_MODEL,
    CONF_RECOMMENDED,
    DEFAULT_CHAT_MODEL,
    DEFAULT_IMAGE_MODEL,
    DOMAIN,
    IMAGE_GENERATION_COST_RUB,
)
from .entity import YandexAIBaseLLMEntity
from .helpers import build_yandex_headers, detect_image_mime

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AI Task entities."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type not in ("ai_task_data", "ai_task_image"):
            continue
        async_add_entities(
            [YandexAITaskEntity(config_entry, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class YandexAITaskEntity(ai_task.AITaskEntity, YandexAIBaseLLMEntity):
    """Yandex AI Studio AI Task entity."""

    def __init__(self, entry: ConfigEntry, subentry: ConfigSubentry) -> None:
        """Initialize the entity."""
        default_model = (
            DEFAULT_IMAGE_MODEL
            if subentry.subentry_type == "ai_task_image"
            else DEFAULT_CHAT_MODEL
        )
        super().__init__(entry, subentry, default_model)
        if subentry.subentry_type == "ai_task_image":
            self._attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_IMAGE
        else:
            self._attr_supported_features = (
                ai_task.AITaskEntityFeature.GENERATE_DATA
                | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
            )

    @override
    async def _async_generate_data(
        self,
        task: ai_task.GenDataTask,
        chat_log: conversation.ChatLog,
    ) -> ai_task.GenDataTaskResult:
        """Handle a generate data task (including structured output, search, and camera Vision)."""
        for item in chat_log.content:
            if isinstance(item, conversation.UserContent):
                for att in getattr(item, "attachments", None) or []:
                    mime = str(getattr(att, "mime_type", ""))
                    if not mime.startswith("image/"):
                        raise HomeAssistantError(
                            translation_domain=DOMAIN,
                            translation_key="unsupported_attachment_type",
                            translation_placeholders={"mime_type": mime or "unknown"},
                        )

        await self._async_handle_chat_log(chat_log, task.structure)
        if not chat_log.content or not isinstance(
            chat_log.content[-1], conversation.AssistantContent
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="empty_response",
            )
        text = (chat_log.content[-1].content or "").strip()

        if not task.structure:
            return ai_task.GenDataTaskResult(
                conversation_id=chat_log.conversation_id,
                data=text,
            )

        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        try:
            data = json_loads(text)
        except JSONDecodeError as err:
            _LOGGER.error("Failed to parse JSON response: %s. Response: %s", err, text)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_json_response",
            ) from err

        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id,
            data=data,
        )

    @override
    async def _async_generate_image(
        self,
        task: ai_task.GenImageTask,
        chat_log: conversation.ChatLog,
    ) -> ai_task.GenImageTaskResult:
        """Handle a generate image task via Yandex AI Studio Images API (Alice AI ART)."""
        user_message = chat_log.content[-1]
        assert isinstance(user_message, conversation.UserContent)

        prompt = user_message.content.strip()
        if len(prompt) > 500:
            cut = prompt[:499].rsplit(" ", 1)[0]
            prompt = f"{cut or prompt[:499]}…"

        if self.subentry.data.get(CONF_RECOMMENDED):
            image_model = DEFAULT_IMAGE_MODEL
        else:
            image_model = str(
                self.subentry.data.get(CONF_IMAGE_MODEL, DEFAULT_IMAGE_MODEL)
            ).strip()
        if not image_model or image_model.startswith("yandex-art"):
            image_model = DEFAULT_IMAGE_MODEL

        model_uri = (
            image_model
            if image_model.startswith("art://")
            else f"art://{self.folder_id}/{image_model}"
        )

        headers = build_yandex_headers(
            self.api_key,
            self.folder_id,
            disable_data_logging=self.disable_data_logging,
            include_openai_project=True,
        )

        payload = {
            "model": model_uri,
            "prompt": prompt,
            "size": "1024x1024",
        }

        try:
            session = async_get_clientsession(self.hass)
            async with session.post(
                "https://ai.api.cloud.yandex.net/v1/images/generations",
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=120),
            ) as resp:
                if resp.status != 200:
                    err = await resp.text()
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="image_generation_error",
                        translation_placeholders={"details": f"HTTP {resp.status}: {err[:200]}"},
                    )

                res_data = await resp.json()
                items = res_data.get("data", [])
                if not items or not items[0].get("b64_json"):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="empty_image_response",
                    )

                image_data = base64.b64decode(items[0]["b64_json"])
                mime_type = detect_image_mime(image_data, "image/png")

                if self.hass is not None:
                    async_dispatcher_send(
                        self.hass,
                        f"{DOMAIN}_usage_{self.subentry.subentry_id}",
                        {
                            "images": 1,
                            "cost_rub": IMAGE_GENERATION_COST_RUB,
                            "model": image_model,
                        },
                    )

                chat_log.async_add_assistant_content_without_tools(
                    conversation.AssistantContent(
                        agent_id=self.entity_id,
                        content="OK",
                    )
                )

                return ai_task.GenImageTaskResult(
                    image_data=image_data,
                    conversation_id=chat_log.conversation_id,
                    mime_type=mime_type,
                    model=image_model.partition("/")[0],
                )

        except HomeAssistantError:
            raise
        except Exception as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="image_generation_error",
                translation_placeholders={"details": str(err)},
            ) from err


