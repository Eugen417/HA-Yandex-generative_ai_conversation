# Changelog

Все значимые изменения проекта документируются в этом файле.

## [1.4.0b1] - 2026-12-03

### Служба оценки и решений `Yandex AI Task evaluate` (`LLM-as-a-Judge`) и рефакторинг `ai_task.py`
- **Новая 6-я служба `Yandex AI Task evaluate` (`ai_task_evaluate`, по аналогии с `OpenAI`) для `ai_task.evaluate` и системного поля «Решения» (`Decisions`)**:
  - Добавлен класс `YandexAIEvaluationEntity` (`AITaskEntityFeature.EVALUATE | SUPPORT_ATTACHMENTS`) с безопасной обратной совместимостью для `Home Assistant 2025.8+` и нативной активацией в `HA 2026.11+ / 2026.12+`.
  - Реализована методология **Yandex AI Studio `LLM-as-a-Judge`** (`temperature = 0.0`, `RECOMMENDED_EVALUATE_MAX_TOKENS = 4096`, отключение холостых размышлений `/no_think` + адаптивный `reasoning_effort` для `Qwen3.6 Vision`, изоляция оцениваемых данных `<evaluated_state>` от prompt-инъекций, компактная строгая схема `json_schema` с автоповтором `json_object` и расширенная валидация ответов с диагностикой `{details}`).
  - Поддержаны все 3 типа вопросов Home Assistant (`noul`, `choice`, `score`), мультимодальные вложения камер (`attachments` с автопереключением на `Qwen3.6 35B Vision`) и диагностические сенсоры расхода токенов и стоимости (`RUB`).
  - Добавлена полная RU/EN локализация сабэнтри `ai_task_evaluate` и исключения `invalid_evaluation_response` (`160/160` ключей в `strings.json`, `en.json`, `ru.json`).
- **Рефакторинг и чистота кода `ai_task.py` и `__init__.py` (`Refs #1`)**:
  - Очистка Markdown-блоков JSON вынесена в регулярное выражение `_strip_markdown_code_fence`, `assert` в `_async_generate_image` заменён на явную проверку с `HomeAssistantError`, убрано искусственное усечение промпта до 500 символов при генерации изображений, сохранён пользовательский выбор `image_model` при `recommended = False`.
- **Документация и примеры (`README.md`, `README.en.md`, `examples/ai_task_examples.yaml`, `Refs #3`)**:
  - Добавлено подробное руководство по использованию `ai_task.evaluate`, настройке поля **«Решения» (`Decisions`)**, готовые YAML-примеры и развёрнутый блок предостережений по режиму `LLM-as-a-Judge` (подбор порога на своих данных, запрет на безнадзорное управление замками/воротами/охраной, обработка ошибок судьи и тарификация).

## [1.3.3] - 2026-11-29

### Локализация, оптимизация движка `AI Task`, стандарты Marketplace `2026.11+` и документация
- **Нативная локализация селекторов и исключений по стандарту Google Gemini / Ollama (`config_flow.py`, `sensor.py`, `strings.json`, `en.json`, `ru.json` — `146/146` ключей)**:
  - Списки режимов рассуждений (`reasoning_effort`), всех 37 голосов (`tts_voice`), 13 эмоций/ролей (`tts_emotion`) и 5 диагностических сенсоров переведены на штатный `translation_key` с полным переводом на русский и английский языки.
  - Все ошибки `HomeAssistantError` в `entity.py`, `ai_task.py` и `tts.py` переведены на `translation_domain=DOMAIN` + `translation_key` (секция `"exceptions"`).
  - Добавлен голос `Lola (uz-UZ)` и отдельный атрибут `search_calls_count` на сенсоре расхода токенов.
- **Перехват этического фильтра (`content_filter`) и форматы изображений (`entity.py`, `ai_task.py`, `helpers.py`)**:
  - В потоковом (`SSE`) и синхронном режимах `entity.py` добавлена явная обработка `finish_reason == "content_filter"` с возвратом локализованной ошибки `ethics_filter` вместо пустого ответа.
  - В `ai_task.py` и `helpers.py` вынесен общий детектор `detect_image_mime` с поддержкой `image/webp` и `image/gif` помимо `image/jpeg` и `image/png`.
- **Единый движок `AI Task` Vision, JSON Schema и Поиска (`ai_task.py`, `entity.py`, `helpers.py`)**:
  - Убран устаревший дублирующий метод `_async_analyze_attachments` с лишним запросом `GET /v1/models` перед каждым кадром камеры; все вызовы `ai_task.generate_data` с вложениями переведены на единый движок `_async_handle_chat_log` со сжатием 4K-камер до `<= 2.5 МБ JPEG`, поддержкой `task.structure` и переключателей `web_search` / `image_search`.
  - Добавлен кэш изображений (`image_cache`) вне цикла `MAX_TOOL_ITERATIONS`, автопереключение с legacy `Gemma 3` на `Qwen3.6 35B Vision` при включённых `tools`, дочитывание хвоста буфера `SSE`, потоковый лимит `15 МБ` при чтении фото по URL и передача `OpenAI-Project` только на `/v1/*`.
- **Чистота аудио/речи, сабэнтри и приватность диагностики (`stt.py`, `tts.py`, `conversation.py`, `diagnostics.py`)**:
  - В `stt.py` добавлено снятие `RIFF/WAVE`-заголовка при передаче `.wav` в `lpcm`, в `tts.py` — очистка Markdown-ссылок и сырых URL перед озвучкой, в `conversation.py` привязка `async_set_agent` ограничена основным сабэнтри.
  - В `diagnostics.py` добавлена сквозная маскировка `CONF_FOLDER_ID` и `CONF_PROMPT` во всех `subentries`.
- **Документация и каталог HACS Default / HA Marketplace (`2026.11+`)**:
  - В `README.md` и `README.en.md` добавлен раздел настройки системного окна **«Предложения от ИИ» (`✨ AI Task`)** в Home Assistant со скриншотом (`images/ai_suggestions.png`).
  - В `manifest.json` добавлены категории каталога (`ai_voice.ai_models`, `ai_voice.speech`, `ai_voice.voice_assistants`), иконки оставлены строго в `custom_components/yandex_generative_ai_conversation/brand/`.

## [1.3.2] - 2026-11-19

### Стабильный релиз (объединяет возможности 1.3.0 и 1.3.1)
- Финальный стабильный выпуск для каталога **HACS Default / Home Assistant Marketplace**, объединяющий сквозной потоковый режим (`SSE` + `WAV PCM TTS`), линейку моделей `YandexGPT Pro 5.1` / `Qwen3.6 35B Vision` / `DeepSeek V4.1 Flash` / `Alice AI LLM Flash`, голоса 4-го поколения `LiveTTS`, независимые инструменты текстового Поиска Яндекса и Поиска по картинке (`CBIR`), живую проверку ключей (`reconfigure`), двуязычную документацию и готовые 100% UI-автоматизации (`examples/` и `examples/en/`).

## [1.3.1] - 2026-11-19

### Добавлено и обновлено
- **Новое поколение базовых моделей Yandex AI Studio и точная тарификация с НДС (`const.py`, `entity.py`, `ai_task.py`)**:
  - Добавлена поддержка флагманской линейки моделей базового инстанса: **`YandexGPT Pro 5.1`** (`yandexgpt-5.1/latest`), сверхбыстрой разговорной **`Alice AI LLM Flash`** (`aliceai-llm-flash/latest`, 64k), **`Alice AI LLM`** (`aliceai-llm/latest`, 128k), агентской **`DeepSeek V4.1 Flash`** (`deepseek-v4.1-flash/latest`, контекст **1M токенов**) и мультимодальной **`Qwen3.6 35B Vision`** (`qwen3.6-35b-a3b/latest`, 256k), а также `YandexGPT Pro 5` (`yandexgpt-5-pro/latest`).
  - Внедрён точный раздельный подсчёт входных и выходных токенов (`input_tokens` / `output_tokens`), вызовов поиска и синтеза речи по актуальным тарифам AI Studio (с НДС).
- **Обратный поиск по картинке («Умная камера Яндекса») и Vision в диалогах (`helpers.py`, `entity.py`, `config_flow.py`)**:
  - Добавлен независимый от текстового поиска переключатель **«Поиск по картинке (Умная камера — Yandex Images)» (`image_search`)** на базе `Yandex Search API v2` (`/v2/image/search_by_image` CBIR) для распознавания растений, товаров, моделей техники и деталей со ссылками на сайты и магазины (когда выключен — фото осматривает только `Qwen3.6 35B Vision` за `0 ₽` поиска).
  - В `conversation.process` добавлен приём фотографий из чат-ботов ВКонтакте и Telegram через тег **`[image: <URL_или_локальный_путь>]`** с автоматической нормализацией до `JPEG <= 2.5 МБ`, автопереключением текстовых моделей на `Qwen3.6 35B Vision` и сохранением контекста беседы (`conversation_id`).
- **Голоса 4-го поколения `LiveTTS` и расширение SpeechKit API v3 (`const.py`, `tts.py`)**:
  - Добавлены все 6 нейросетевых голосов 4-го поколения **`LiveTTS`** (*Ирина, Софья, Вера, Денис, Василий, Сергей*) с разговорными амплуа (`casual`, `narrator`, `formal`, `support`, `sales`, `neutral`), а также новые голоса SpeechKit v3 (*Замира, Жанар, Сауле, Юлдуз, Мади*) и `naomi` (`modern` / `classic`) для `he-IL`.
- **Готовые двуязычные автоматизации (100% UI-блоки HA) и расширенная документация (`examples/`, `README.md`, `README.en.md`)**:
  - Все готовые автоматизации для **ВКонтакте (`VK Notify`)**, **Telegram (`telegram_bot`, схема HA 2026+)** и **`AI Task`** выделены в папку **`examples/`** (на русском) и **`examples/en/`** (на английском) в формате 100% визуальных UI-карточек Home Assistant.
  - В `README.md` и `README.en.md` добавлено подробное руководство по требованиям к моделям и настройке `Conversation` для веб-поиска, Vision и обратного поиска по картинке с живыми примерами работы.

## [1.3.0] - 2026-11-19

### Добавлено и обновлено
- **Сквозной потоковый режим: SSE-стриминг LLM + потоковый синтез речи по предложениям (`entity.py`, `tts.py`)**:
  - Диалоговый движок переведён на единый OpenAI-совместимый эндпоинт `/v1/chat/completions` с потоковой передачей текста в `chat_log.async_add_delta_content_stream` и сборкой дроблёных вызовов инструментов через `_ToolCallsBuffer`.
  - В `Yandex AI TTS` реализован потоковый синтез речи по предложениям (`async_stream_tts_audio`) в единый бесшовный поток `WAV PCM` (`LINEAR16_PCM`: `22050 Гц` для голосов 3-го поколения и `48000 Гц` `lpcm` для классических голосов v1) — голосовые колонки (`ESP32-S3-Box-3`, `Voice PE`, `Wyoming`) начинают произносить первое предложение сразу по мере генерации ответа моделью.
- **Подключаемый Поиск в интернете (`Yandex Search`, `helpers.py`, `entity.py`, `config_flow.py`)**:
  - В настройки `Conversation` и `AI Task` добавлен переключатель **«Поиск в интернете (Yandex Search)»** (по умолчанию выключен для быстрого управления умным домом; включается в 1 клик на отдельном агенте для мессенджеров).
  - Работает через нативный `Yandex Search API v2` (`/v2/gen/search`, роль `search-api.webSearch.user`) с возвратом актуальных фактов и ссылок на источники (`sources`) и резервным фоллбэком на `/v1/responses`.
- **Разблокировка всех моделей в чате и режим рассуждений (`Reasoning`)**:
  - Снят принудительный сброс `Qwen3 235B` (`qwen3-235b-a22b-fp8/latest`), `Gemma 3 27B Vision` (`gemma-3-27b-it/latest`) и `YandexGPT Lite` (`yandexgpt-lite/latest`) в диалоге, добавлена поддержка мультимодальных фото-вложений в чате и выбор глубины рассуждений `reasoning_effort` (`none`, `low`, `medium`, `high`).
  - Разрешено полное очищение поля `AI tools` (`llm_hass_api = []`) для создания изолированных чат-ботов без доступа к управлению устройствами дома.
- **Проверка ключей при настройке, перенастройка (`reconfigure`), динамические модели и приватность (`helpers.py`, `config_flow.py`)**:
  - При первичном подключении и через новую кнопку **«Перенастроить» (`reconfigure`)** выполняется живая проверка `Folder ID` и `API-ключа` / `IAM-токена` через `/v1/models`, а список моделей автоматически дополняется доступными моделями каталога.
  - Добавлен переключаемый заголовок приватности `x-data-logging-enabled: false` (`disable_data_logging`, по умолчанию включён), запрещающий сохранение промптов дома и снимков камер для дообучения моделей.
- **Улучшения SpeechKit STT/TTS и кросс-версионность HA 2025.8 – 2026.11+**:
  - Исправлен код иврита в `STT` на официальный `he-IL` (с обратной совместимостью `he-HE`).
  - Добавлена настройка сдвига высоты голоса `tts_pitch_shift` (`-1000..+1000 Гц`) для голосов SpeechKit v3.
  - Обеспечена совместимость `ToolResultContent` без предупреждений об устаревании на HA `2025.8`–`2026.11+`.
- **Документация и готовые автоматизации (`README.md`, `README.en.md`, `API_KEY_GUIDE.md`)**:
  - Добавлены готовые защищённые YAML-примеры чат-ботов для **ВКонтакте (`VK Notify`)** и **Telegram (`telegram_bot`, схема HA 2026)** с живым диалогом в ЛС и обращением по имени в беседах, таблица влияния опций на расход токенов и памятка по правам `Home Assistant` на голосовых колонках.

## [1.2.6] - 2026-11-17

### Добавлено и обновлено
- **Упаковка релизного архива `yandex_generative_ai_conversation.zip` (`zip_release: true` в `hacs.json`)**: включено формирование ZIP-ассета в GitHub Releases для учёта и отображения счётчика скачиваний в **HACS / Marketplace** и быстрой установки без скачивания ресурсов документации.
- **Документация (`README.md`, `README.en.md`)**: актуализирована инструкция установки из официального каталога HACS / Marketplace и значки совместимости (`Home Assistant 2025.8+ | 2026.x`).

## [1.2.5] - 2026-11-17

### Обновлено
- **`hacs.json` и документация**: минимальная требуемая версия Home Assistant уточнена до **`2025.8.0`** (первый релиз с платформой `ai_task` — по рекомендации `@frenck` при включении интеграции в официальный каталог **HACS Default**).

## [1.2.4] - 2026-11-16

### Добавлено
- **Документация на английском языке (`README.en.md`)** и переключатель языка (`🇷🇺 Русский | 🇬🇧 English`) в шапке документации для публикации в официальном каталоге HACS.

## [1.2.3] - 2026-11-16

### Исправлено и улучшено
- **Обратная совместимость с Home Assistant `2025.7`–`2026.8` и `2026.9+` (`entity.py`)**: добавлен автоматический фоллбэк с `probatio.to_openapi` на `voluptuous_openapi.convert`, устраняющий ошибки `No module named 'probatio'` и `Platform ...conversation not found` на версиях HA до `2026.9`.
- **Общий пул HTTP/TLS-сессий Home Assistant (`async_get_clientsession`)**: все платформы (`entity.py`, `ai_task.py`, `stt.py`, `tts.py`) переведены на переиспользование соединений ядра HA, что ускоряет отклик ассистента.
- **Чистка предупреждений HA 2027.8 и точность сенсоров (`__init__.py`, `config_flow.py`, `sensor.py`)**:
  - Заменён устаревший вызов `device_registry.async_get_device` на `async_entries_for_config_entry` в `__init__.py` и убрана двойная перезагрузка в `config_flow.py`.
  - Устранено накопление погрешности округления в сенсоре затрат (`sensor.py`).

## [1.2.2] - 2026-11-09

### Исправлено и улучшено
- **Мультивыбор инструментов ИИ (`AI tools` / `llm_hass_api`) по аналогии с Google Gemini и Ollama**:
  - Устранён принудительный сброс списка `llm_hass_api` при выборе нескольких провайдеров одновременно (теперь `Device control`, `Home Assistant`, `HA-MCP Server (tool search)` и другие MCP-серверы сохраняются и работают вместе).
  - Добавлена дедупликация имён инструментов при объединении нескольких LLM API в `entity.py`.
  - Добавлены описания полей (`data_description`) в настройках диалогового агента (`translations/ru.json` и `translations/en.json`), поясняющие разницу между `Device control` и `Home Assistant`.

## [1.2.1] - 2026-11-01

### Исправлено
- **`Yandex AI Task` / `Yandex AI Conversation` (`entity.py`)**: исправлена ошибка `400 unknown model 'gpt://gemma-3-27b-it/latest'` при вызове текстовых задач `ai_task.generate_data` без вложений камер, когда в настройках службы выбрана мультимодальная модель `gemma-3-27b-it/latest` или `qwen3-235b-a22b-fp8/latest`. Теперь для текстовых запросов без картинок автоматически используется `yandexgpt/latest`, а для анализа камер (`attachments`) — `gemma-3-27b-it/latest` через `/v1/chat/completions`.
- **`manifest.json`**: очищено поле `requirements` для успешного прохождения валидации Home Assistant Hassfest.

## [1.2.0] - 2026-10-30

### Добавлено
- Разделение служб **AI Task** по образцу Google Gemini:
  - **`Yandex AI Task`** (`ai_task_data`) — генерация текста, структурированных JSON-данных и анализ вложений/камер (`SUPPORT_ATTACHMENTS`).
  - **`Yandex AI Task image`** (`ai_task_image`) — генерация изображений через новую модель **Alice AI ART (`aliceai-image-art-3.0`)** и синхронный эндпоинт `https://ai.api.cloud.yandex.net/v1/images/generations`.
- Мультимодальный анализ изображений и камер (Vision — штатный аналог `llmvision.image_analyzer`) в `ai_task.generate_data` через модель **`gemma-3-27b-it/latest`**.
- Платформа диагностических сенсоров **`sensor.py`** (в тестовом режиме) для каждой службы: счётчики потраченных токенов, сгенерированных изображений, озвученных символов, запросов STT и расчётных затрат в рублях (`RUB`) с сохранением состояния (`RestoreSensor`).
- Поддержка голосов 3-го поколения Yandex SpeechKit (**API v3** `/tts/v3/utteranceSynthesis`: *Даша, Юлия, Лера, Маша, Марина, Александр, Кирилл, Антон* и др.) со всеми эмоциональными ролями (`friendly`, `strict`, `whisper`, `good`, `neutral`).
- Динамическое скрытие/отображение расширенных настроек модели по переключателю **«Рекомендуемые настройки модели»** (по аналогии с Google Gemini).

## [1.1.0] - 2026-10-29

### Добавлено
- Архитектура дочерних служб (`ConfigSubentry`) по образцу `Google Gemini` и `Ollama`:
  - **Yandex AI Conversation** — диалоговый агент на базе YandexGPT (`yandexgpt/latest`, `yandexgpt-lite/latest`, `yandexgpt/rc`, `aliceai-llm/latest`, `qwen3-235b-a22b-fp8/latest`).
  - **Yandex AI STT** — распознавание речи Yandex SpeechKit с выбором модели и языка.
  - **Yandex AI TTS** — синтез речи Yandex SpeechKit с выбором языка, голоса, эмоционального амплуа (`good`, `neutral`, `evil`) и скорости речи прямо в настройках службы и в пайплайне Assist.
  - **Yandex AI Task** — поддержка задач ИИ (`ai_task`): генерация текста/структурированных данных (YandexGPT) и генерация изображений (YandexART `yandex-art/latest`).
- Полноценный цикл вызова инструментов (Tool Calling) через `ChatLog` Home Assistant: результаты выполнения команд и получения контекста (`GetLiveContext`, `HassTurnOn` и др.) возвращаются в модель для формирования естественного ответа.
- Поддержка диагностики (`diagnostics.py`) со скрытием секретных ключей.
- Полная локализация интерфейса настроек на русский и английский языки.
