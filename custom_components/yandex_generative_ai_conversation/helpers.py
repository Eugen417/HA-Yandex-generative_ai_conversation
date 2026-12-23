"""Shared API helpers for Yandex AI Studio (auth, models discovery, web search)."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Iterable
import io
import json
import logging
from pathlib import Path
import re
from typing import Any

import aiohttp

try:
    from PIL import Image
except ImportError:
    Image = None  # type: ignore[assignment]

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    DEFAULT_CHAT_MODEL,
    DEFAULT_VISION_MODEL,
    DISABLED_CHAT_MODEL_PREFIXES,
)

_LOGGER = logging.getLogger(__name__)

_IAM_TOKEN_RE = re.compile(r"^t\d\.")

CHAT_COMPLETIONS_URL = "https://llm.api.cloud.yandex.net/v1/chat/completions"
MODELS_LIST_URLS = (
    "https://llm.api.cloud.yandex.net/v1/models",
    "https://ai.api.cloud.yandex.net/v1/models",
)
GEN_SEARCH_URL = "https://searchapi.api.cloud.yandex.net/v2/gen/search"
IMAGE_BY_IMAGE_URL = "https://searchapi.api.cloud.yandex.net/v2/image/search_by_image"
RESPONSES_URL = "https://ai.api.cloud.yandex.net/v1/responses"

_INLINE_IMAGE_TAG_RE = re.compile(r"\[image:\s*([^\]]+?)\s*\]", flags=re.IGNORECASE)
_ALLOWED_LOCAL_IMAGE_DIRS = ("/config", "/media", "/share", "/tmp")


class YandexAuthError(Exception):
    """Raised when Yandex API rejects credentials or folder access."""


class YandexConnectionError(Exception):
    """Raised when Yandex API cannot be reached."""


def format_auth_header(raw_key: str) -> str:
    """Build Authorization header value supporting both Api-Key and IAM tokens."""
    clean_key = raw_key.strip()
    if clean_key.lower().startswith(("api-key ", "bearer ")):
        return clean_key
    if _IAM_TOKEN_RE.match(clean_key):
        return f"Bearer {clean_key}"
    return f"Api-Key {clean_key}"


def build_yandex_headers(
    api_key: str,
    folder_id: str,
    *,
    disable_data_logging: bool = True,
    include_content_type: bool = True,
    include_openai_project: bool = False,
) -> dict[str, str]:
    """Construct standard headers for Yandex AI Studio HTTP endpoints."""
    clean_folder = folder_id.strip()
    headers: dict[str, str] = {
        "Authorization": format_auth_header(api_key),
        "x-folder-id": clean_folder,
    }
    if include_openai_project:
        headers["OpenAI-Project"] = clean_folder
    if include_content_type:
        headers["Content-Type"] = "application/json"
    if disable_data_logging:
        headers["x-data-logging-enabled"] = "false"
    return headers


def build_model_uri(folder_id: str, model_name: str, prefix: str = "gpt") -> str:
    """Build full Yandex model URI (ensuring /latest version segment for gpt:// models)."""
    clean_model = model_name.strip()
    if "://" in clean_model:
        if prefix == "gpt":
            scheme, _, rest = clean_model.partition("://")
            parts = rest.split("/")
            if scheme == "gpt" and len(parts) == 2 and parts[0] and parts[1]:
                return f"gpt://{parts[0]}/{parts[1]}/latest"
        return clean_model
    if prefix == "gpt" and "/" not in clean_model:
        clean_model = f"{clean_model}/latest"
    clean_folder = folder_id.strip()
    return f"{prefix}://{clean_folder}/{clean_model}"


async def async_validate_credentials_and_fetch_models(
    hass: HomeAssistant,
    api_key: str,
    folder_id: str,
    *,
    disable_data_logging: bool = True,
) -> list[str]:
    """Validate credentials against Yandex AI Studio /v1/models and return model IDs."""
    clean_key = api_key.strip()
    clean_folder = folder_id.strip()
    if not clean_key or not clean_folder:
        raise YandexAuthError("Empty API key or Folder ID")

    headers = build_yandex_headers(
        clean_key,
        clean_folder,
        disable_data_logging=disable_data_logging,
        include_content_type=False,
        include_openai_project=True,
    )
    session = async_get_clientsession(hass)
    last_err: Exception | None = None

    for url in MODELS_LIST_URLS:
        try:
            async with session.get(
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status in (401, 403):
                    body = await resp.text()
                    _LOGGER.warning(
                        "Yandex AI Studio auth check failed (%s): %s",
                        resp.status,
                        body[:200],
                    )
                    raise YandexAuthError(f"HTTP {resp.status}")
                if resp.status == 200:
                    payload = await resp.json()
                    raw_items = payload.get("data", [])
                    models: list[str] = []
                    if isinstance(raw_items, list):
                        for item in raw_items:
                            if isinstance(item, dict) and isinstance(
                                mid := item.get("id"), str
                            ):
                                models.append(mid)
                    return models
                body = await resp.text()
                _LOGGER.debug(
                    "Models endpoint %s returned HTTP %s: %s",
                    url,
                    resp.status,
                    body[:200],
                )
        except YandexAuthError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            last_err = err
            _LOGGER.debug("Error connecting to %s: %s", url, err)

    if last_err is not None:
        raise YandexConnectionError(str(last_err)) from last_err
    return []


def is_disabled_chat_model(model_id: str) -> bool:
    """Return True if a model URI/name has been decommissioned or is not a Chat Completions LLM."""
    short = model_id.strip().lower()
    if "://" in short:
        parts = short.split("://", 1)[1].split("/", 1)
        short = parts[1] if len(parts) == 2 else parts[0]
    if not short:
        return True
    if (
        "@" in short
        or short.endswith("/deprecated")
        or short.startswith(("speech-realtime", "text-embeddings", "text-search-"))
    ):
        return True
    base = short.split("/", 1)[0]
    return base.startswith(DISABLED_CHAT_MODEL_PREFIXES)


def migrate_disabled_chat_model(model_id: str) -> str:
    """Map decommissioned Yandex model IDs to active base-instance replacements."""
    clean = model_id.strip()
    if not clean:
        return DEFAULT_CHAT_MODEL
    if not is_disabled_chat_model(clean):
        return clean
    lowered = clean.lower()
    if "lite" in lowered or "deepseek" in lowered:
        return "deepseek-v4.1-flash/latest"
    if "gemma" in lowered or "qwen" in lowered:
        return DEFAULT_VISION_MODEL
    return DEFAULT_CHAT_MODEL


def normalize_discovered_models(
    raw_model_ids: list[str],
    folder_id: str,
    prefix: str = "gpt",
) -> list[str]:
    """Extract active short model names belonging to the configured folder_id."""
    clean_folder = folder_id.strip()
    folder_prefix = f"{prefix}://{clean_folder}/"
    normalized: list[str] = []

    for mid in raw_model_ids:
        if not mid.startswith(folder_prefix):
            continue
        short = mid.removeprefix(folder_prefix).strip()
        if not short:
            continue
        if prefix == "gpt" and is_disabled_chat_model(short):
            continue
        if short not in normalized:
            normalized.append(short)
    _LOGGER.debug("Discovered active %s models from /v1/models: %s", prefix, normalized)
    return normalized


_TOOL_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "HassMediaPlay": ("HassMediaUnpause",),
    "HassMediaResume": ("HassMediaUnpause",),
    "HassMediaUnpause": ("HassMediaResume", "HassMediaPlay"),
    "HassMediaStop": ("HassMediaPause",),
    "HassMediaNextTrack": ("HassMediaNext",),
    "HassMediaPreviousTrack": ("HassMediaPrevious",),
    "GetDateTime": ("HassGetCurrentTime", "HassGetCurrentDate"),
}

_PREFERRED_TOOL_PREFIXES = (
    "intent__",
    "assist__",
    "homeassistant__",
    "media_player__",
    "light__",
    "climate__",
)


def resolve_declared_tool_name(
    raw_name: str, declared_names: Iterable[str]
) -> str | None:
    """Resolve an LLM-emitted tool name against declared tools (HA 2026.12+ domain__ prefixes)."""
    cleaned = raw_name.strip()
    if not cleaned:
        return None
    declared = [str(name) for name in declared_names if name]
    if not declared:
        return None

    if cleaned in declared:
        return cleaned

    lower_cleaned = cleaned.lower()
    for name in declared:
        if name.lower() == lower_cleaned:
            return name

    tail = cleaned.rsplit("__", 1)[-1]
    if "." in tail and "__" not in cleaned:
        tail = tail.rsplit(".", 1)[-1]

    for cand_tail in (tail, *_TOOL_NAME_ALIASES.get(tail, ())):
        if cand_tail in declared:
            return cand_tail
        matches = [
            name
            for name in declared
            if name == cand_tail or name.endswith(f"__{cand_tail}")
        ]
        if not matches:
            cand_lower = cand_tail.lower()
            matches = [
                name
                for name in declared
                if name.lower() == cand_lower
                or name.lower().endswith(f"__{cand_lower}")
            ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            for pref in _PREFERRED_TOOL_PREFIXES:
                for match in matches:
                    if match.startswith(pref):
                        return match
            return matches[0]

    return None


def extract_inline_image_tags(text: str) -> tuple[str, list[str]]:
    """Extract `[image: <url_or_path>]` tags from chat text and return (clean_text, sources)."""
    if not text or "[image:" not in text.lower():
        return text, []
    sources = [m.strip() for m in _INLINE_IMAGE_TAG_RE.findall(text) if m.strip()]
    cleaned = _INLINE_IMAGE_TAG_RE.sub("", text).strip()
    return cleaned, sources


def detect_image_mime(raw_bytes: bytes, default: str = "image/png") -> str:
    """Detect image MIME type from magic bytes (JPEG, PNG, WEBP, GIF)."""
    if raw_bytes.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if raw_bytes.startswith(b"\x89PNG"):
        return "image/png"
    if raw_bytes[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    return default


def _normalize_image_bytes(
    raw_bytes: bytes, mime_hint: str = "image/jpeg", max_bytes: int = 2_500_000
) -> tuple[bytes, str]:
    """Ensure image fits Yandex SearchByImage (<=3MB) and Vision API limits."""
    if not raw_bytes:
        raise ValueError("Empty image bytes")

    detected_mime = detect_image_mime(raw_bytes, mime_hint)

    if (
        Image is not None
        and (
            len(raw_bytes) > max_bytes
            or detected_mime not in ("image/jpeg", "image/png")
        )
    ):
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            rgb.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=88, optimize=True)
            return out.getvalue(), "image/jpeg"

    return raw_bytes, detected_mime


def read_and_normalize_image_path(
    path: Path, mime_hint: str = "image/jpeg"
) -> tuple[bytes, str]:
    """Read an attachment image path and normalize size/format for Yandex Vision."""
    return _normalize_image_bytes(path.read_bytes(), mime_hint)


def _read_local_image_sync(hass_config_dir: str, raw_path: str) -> tuple[bytes, str]:
    """Read and normalize a local image file from allowed HA directories."""
    p = Path(raw_path).expanduser().resolve()
    allowed_roots = [
        Path(hass_config_dir).resolve(),
        *(Path(d).resolve() for d in _ALLOWED_LOCAL_IMAGE_DIRS if Path(d).exists()),
    ]
    if not any(p == root or root in p.parents for root in allowed_roots):
        raise ValueError(f"Image path outside allowed directories: {raw_path}")
    return _normalize_image_bytes(p.read_bytes())


async def async_load_image_source(
    hass: HomeAssistant, source: str
) -> tuple[bytes, str] | None:
    """Load an image from HTTP(S) URL (e.g. VK CDN) or local HA path (e.g. Telegram download)."""
    clean_src = source.strip()
    if not clean_src:
        return None
    try:
        if clean_src.startswith(("http://", "https://")):
            session = async_get_clientsession(hass)
            async with session.get(
                clean_src,
                timeout=aiohttp.ClientTimeout(total=25),
            ) as resp:
                if resp.status != 200:
                    _LOGGER.warning(
                        "Failed to fetch chat image URL %s: HTTP %s",
                        clean_src[:80],
                        resp.status,
                    )
                    return None
                content_len = resp.headers.get("Content-Length")
                if content_len and content_len.isdigit() and int(content_len) > 15_000_000:
                    _LOGGER.warning(
                        "Chat image Content-Length too large (>15MB): %s", content_len
                    )
                    return None
                mime = (
                    (resp.headers.get("Content-Type") or "image/jpeg")
                    .split(";")[0]
                    .strip()
                    .lower()
                )
                raw = await resp.content.read(15_000_001)
                if len(raw) > 15_000_000:
                    _LOGGER.warning("Chat image stream exceeded 15MB limit")
                    return None
                if not mime.startswith("image/") and not raw.startswith(
                    (b"\xff\xd8", b"\x89PNG\r\n\x1a\n", b"GIF8", b"RIFF")
                ):
                    _LOGGER.warning(
                        "URL %s did not return an image (Content-Type: %s)",
                        clean_src[:80],
                        mime,
                    )
                    return None
                return await hass.async_add_executor_job(
                    _normalize_image_bytes,
                    raw,
                    mime if mime.startswith("image/") else "image/jpeg",
                )

        config_dir = hass.config.config_dir if hasattr(hass, "config") else "/config"
        return await hass.async_add_executor_job(
            _read_local_image_sync, config_dir, clean_src
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Failed to load chat image '%s': %s", clean_src[:80], err)
        return None


def _parse_gen_search_payload(raw_text: str) -> tuple[str, list[dict[str, str]]]:
    """Parse JSON or NDJSON stream returned by /v2/gen/search."""
    text_answer = ""
    sources: list[dict[str, str]] = []
    chunks: list[Any] = []
    stripped = raw_text.strip()
    if not stripped:
        return "", []

    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, list):
            chunks.extend(parsed)
        else:
            chunks.append(parsed)
    except json.JSONDecodeError:
        for line in stripped.splitlines():
            if line := line.strip():
                try:
                    chunks.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    for item in chunks:
        if not isinstance(item, dict):
            continue
        node = item.get("result", item)
        if not isinstance(node, dict):
            continue
        msg = node.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("content"), str):
            text_answer = msg["content"].strip()
        raw_sources = node.get("sources")
        if isinstance(raw_sources, list):
            collected: list[dict[str, str]] = []
            for src in raw_sources:
                if not isinstance(src, dict):
                    continue
                url = str(src.get("url") or "").strip()
                title = str(src.get("title") or "").strip()
                if url and (src.get("used", True) or len(collected) < 5):
                    collected.append({"title": title or url, "url": url})
            if collected:
                sources = collected

    return text_answer, sources


async def async_yandex_web_search(
    hass: HomeAssistant,
    *,
    api_key: str,
    folder_id: str,
    query: str,
    model_name: str = DEFAULT_CHAT_MODEL,
    disable_data_logging: bool = True,
) -> dict[str, Any]:
    """Execute Yandex Web Search via Search API v2 (/v2/gen/search) with /v1/responses fallback."""
    clean_query = query.strip()
    if not clean_query:
        return {"error": "Empty search query"}

    session = async_get_clientsession(hass)
    headers = build_yandex_headers(
        api_key,
        folder_id,
        disable_data_logging=disable_data_logging,
    )
    gen_payload = {
        "folderId": folder_id.strip(),
        "messages": [{"content": clean_query, "role": "ROLE_USER"}],
        "fixMisspell": True,
    }
    gen_status: int | None = None
    gen_err_text = ""

    try:
        async with session.post(
            GEN_SEARCH_URL,
            headers=headers,
            json=gen_payload,
            timeout=aiohttp.ClientTimeout(total=35),
        ) as resp:
            raw_body = await resp.text()
            gen_status = resp.status
            if resp.status == 200:
                answer, sources = _parse_gen_search_payload(raw_body)
                if answer:
                    return {
                        "answer": answer,
                        "sources": sources[:6],
                        "provider": "yandex_gen_search",
                    }
            else:
                gen_err_text = raw_body[:300]
                _LOGGER.debug(
                    "Yandex GenSearch HTTP %s: %s", resp.status, gen_err_text
                )
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        gen_err_text = str(err)
        _LOGGER.debug("Yandex GenSearch request error: %s", err)

    responses_payload = {
        "model": build_model_uri(folder_id, model_name, "gpt"),
        "input": clean_query,
        "tools": [{"type": "web_search"}],
    }
    responses_headers = build_yandex_headers(
        api_key,
        folder_id,
        disable_data_logging=disable_data_logging,
        include_openai_project=True,
    )
    try:
        async with session.post(
            RESPONSES_URL,
            headers=responses_headers,
            json=responses_payload,
            timeout=aiohttp.ClientTimeout(total=40),
        ) as resp:
            if resp.status == 200:
                res_json = await resp.json()
                output_text = str(res_json.get("output_text") or "").strip()
                sources_list: list[dict[str, str]] = []
                for out_item in res_json.get("output", []) or []:
                    if not isinstance(out_item, dict):
                        continue
                    for part in out_item.get("content", []) or []:
                        if not isinstance(part, dict):
                            continue
                        if not output_text and isinstance(part.get("text"), str):
                            output_text = part["text"].strip()
                        for ann in part.get("annotations", []) or []:
                            if isinstance(ann, dict) and ann.get("url"):
                                sources_list.append(
                                    {
                                        "title": str(ann.get("title") or ann["url"]),
                                        "url": str(ann["url"]),
                                    }
                                )
                if output_text:
                    return {
                        "answer": output_text,
                        "sources": sources_list[:6],
                        "provider": "yandex_responses_web_search",
                    }
            else:
                _LOGGER.debug(
                    "Yandex Responses fallback HTTP %s: %s",
                    resp.status,
                    (await resp.text())[:300],
                )
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        _LOGGER.debug("Yandex Responses fallback error: %s", err)

    if gen_status in (401, 403):
        return {
            "error": (
                "Нет доступа к Yandex Search API (HTTP 403). "
                "Назначьте сервисному аккаунту в Yandex Cloud роль "
                "'search-api.webSearch.user' (или 'ai.editor')."
            )
        }
    return {
        "error": f"Не удалось выполнить поиск Yandex Search ({gen_status or 'timeout'}): {gen_err_text}"
    }


async def async_yandex_image_search(
    hass: HomeAssistant,
    *,
    api_key: str,
    folder_id: str,
    image_bytes: bytes,
    site: str = "",
    disable_data_logging: bool = True,
) -> dict[str, Any]:
    """Execute reverse image search via Yandex Search API v2 (/v2/image/search_by_image)."""
    if not image_bytes:
        return {"error": "Empty image data"}

    norm_bytes, _ = await hass.async_add_executor_job(
        _normalize_image_bytes, image_bytes
    )
    headers = build_yandex_headers(
        api_key,
        folder_id,
        disable_data_logging=disable_data_logging,
    )
    payload: dict[str, Any] = {
        "folderId": folder_id.strip(),
        "data": base64.b64encode(norm_bytes).decode("ascii"),
        "familyMode": "FAMILY_MODE_MODERATE",
    }
    if site.strip():
        payload["site"] = site.strip()

    session = async_get_clientsession(hass)
    try:
        async with session.post(
            IMAGE_BY_IMAGE_URL,
            headers=headers,
            json=payload,
            timeout=aiohttp.ClientTimeout(total=35),
        ) as resp:
            if resp.status == 200:
                res_json = await resp.json()
                raw_images = res_json.get("images") or []
                matches: list[dict[str, str]] = []
                for item in raw_images:
                    if not isinstance(item, dict):
                        continue
                    page_url = str(item.get("pageUrl") or item.get("page_url") or "").strip()
                    page_title = str(
                        item.get("pageTitle") or item.get("page_title") or ""
                    ).strip()
                    passage = str(item.get("passage") or "").strip()
                    host = str(item.get("host") or "").strip()
                    if page_url or page_title or passage:
                        matches.append(
                            {
                                "title": page_title or host or page_url,
                                "snippet": passage,
                                "host": host,
                                "url": page_url,
                            }
                        )
                    if len(matches) >= 8:
                        break
                return {
                    "matches": matches,
                    "cbir_id": str(res_json.get("id") or ""),
                    "provider": "yandex_search_by_image",
                }
            if resp.status in (401, 403):
                return {
                    "error": (
                        "Нет доступа к Yandex Search API по картинке (HTTP 403). "
                        "Назначьте сервисному аккаунту роль 'search-api.webSearch.user'."
                    )
                }
            err_body = (await resp.text())[:300]
            return {
                "error": f"Ошибка поиска по картинке Yandex ({resp.status}): {err_body}"
            }
    except (aiohttp.ClientError, asyncio.TimeoutError) as err:
        return {"error": f"Ошибка соединения с Yandex Image Search: {err}"}



