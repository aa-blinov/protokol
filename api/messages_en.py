"""English for the words the API sends to the window.

The Russian text in the code is the key: the same rule as the interface
(web/src/lib/i18n/en.ts). An interpolated message keeps its values in braces and
names them after the variables the code already uses, so a new message with a
missing entry shows up in Russian instead of as a broken template.
"""

MESSAGES: dict[str, str] = {
    # The two halves of a dictation cue's name: the set's name is its own entry.
    "старт": "start",
    "стоп": "stop",
    # The guard on the local API, and what the middleware writes into the problem log.
    "Нет доступа к локальному API.": "No access to the local API",
    "{method} {path} — необработанная ошибка": "{method} {path} — unhandled error",
    "Откройте «Настройки» → «Диагностика» и приложите отчёт.": (
        "Open Settings → Diagnostics and attach the report"
    ),
    "Это сбой приложения, а не ваша ошибка. Приложите отчёт из «Диагностики».": (
        "This is a failure in the app, not a mistake of yours. Attach the report from Diagnostics"
    ),
    "{method} {path} — {elapsed} с": "{method} {path} — {elapsed} s",
    "Долгая операция. Если это повторяется, проверьте размер записи и модель.": (
        "A slow operation. If it keeps happening, check the size of the recording and the model"
    ),

    # What the pipeline says while it works: the lines the progress bar reads.
    # The stage names of STAGES appear here as well, because a run carries them in
    # the `message` field of its line, and `translate` reads this table only.
    "Транскрибация аудио": "Transcribing audio",
    "Распознавание речи": "Transcribing",
    "Определение говорящих": "Speaker turns",
    "Определение говорящих у микрофона": "Speaker turns at the microphone",
    "Определение собеседников": "Speaker turns on the other side",
    "Маскирование персональных данных": "Masking personal data",
    "Расшифровка уже готова": "The transcript is already done",
    "Распознавание: {title}": "Transcribing: {title}",
    # Remote recognition: the one stage whose message has to be believed.
    "Распознавание на удалённом сервисе: запись уходит с этого компьютера": (
        "Recognising at a remote service: the recording is leaving this computer"
    ),
    "Сервис распознавания не ответил: {error}": "The recognition service did not answer: {error}",
    "Сервис распознавания ответил не JSON.": "The recognition service answered with something that is not JSON",
    "Сервис распознавания ответил не тем, что ожидалось.": "The recognition service answered with an unexpected body",
    "Сервис распознавания не ответил вовремя. Запрос мог быть принят и оплачен — проверьте баланс сервиса, прежде чем повторять. ({error})": (
        "The recognition service did not answer in time. The request may have been accepted and billed — check the service balance before retrying. ({error})"
    ),
    "Не указана модель распознавания для удалённого сервиса.": "Remote recognition needs a model",
    "Не указан ключ удалённого сервиса распознавания.": "Remote recognition needs a service key",
    "Укажите адрес сервиса распознавания.": "Give the address of the recognition service",
    "Движок распознавания: local или remote.": "Recognition engine must be local or remote",
    "Организация запретила отправлять записи во внешний сервис распознавания.": (
        "The organisation forbids sending recordings to an external recognition service"
    ),
    "Для удалённого распознавания укажите адрес сервиса и модель.": (
        "Remote recognition needs a service address and a model"
    ),
    "Для удалённого распознавания нужен ключ сервиса.": "Remote recognition needs a service key",
    "Распознавание ({title}): фрагмент {number} из {len}": (
        "Transcribing ({title}): part {number} of {len}"
    ),
    "Распознавание речи: фрагмент {number} из {len}": "Transcribing: part {number} of {len}",
    "В аудио не распознано речи": "No speech was recognised in the audio",
    "Готово": "Done",
    "Запрос к {llm_model}": "Request to {llm_model}",
    "Ошибка обработки: {error}": "Processing failed: {error}",
    "Не удалось разобрать запись: {error}": "Could not process the recording: {error}",

    # A recording that is handed in, and the way out when it does not decode.
    "Число участников: от 1 до 10, либо оставьте поле пустым.": (
        "Number of participants: 1 to 10, or leave the field empty"
    ),
    "Этот файл не читается как звук. Поддерживаются: {formats}. Если запись из мессенджера или диктофона, сохраните её заново в .m4a или .mp3 — и пришлите этот файл.": (
        "This file does not read as audio. Supported: {formats}. If the recording comes from a "
        "messenger or a voice recorder, save it again as .m4a or .mp3 and send that file"
    ),
    "Любой файл, где есть дорожка звука. Видео тоже подходит: звук из него берётся отдельно.": (
        "Any file with an audio track. Video works too: its sound is taken out on its own"
    ),
    "Некорректный ключ аудио": "Invalid audio key",
    "Аудиозапись не найдена": "The recording was not found",

    # The summary of a recording that was already processed once.
    "Расшифровка этой записи не сохранилась для повторной выжимки. Загрузите файл заново, это займёт столько же времени, сколько занял первый раз.": (
        "The transcript of this recording was not kept for another summary. Upload the file again; "
        "it takes as long as the first run did"
    ),
    "В ответе модели есть метка {token}, которой нет в этой записи. Она осталась в тексте как есть.": (
        "The model's reply holds the token {token}, which this recording does not have. It was left "
        "in the text as it stands"
    ),
    "Модель не уложилась в лимит ответа, и выжимка вышла бы неполной. Попробуйте другой режим или более короткую запись.": (
        "The model did not fit the reply within the limit and the summary would have been incomplete. "
        "Try another mode or a shorter recording"
    ),
    "Провайдер не ответил вовремя: {error}. Запрос мог быть принят и оплачен — проверьте баланс, прежде чем повторять.": (
        "The provider did not answer in time: {error}. The request may have been accepted and billed — "
        "check the balance before trying again"
    ),
    "В требованиях к выжимке есть личные данные, которых нет в этой записи: {listed}. Уберите их или опишите роль, например «заказчик».": (
        "The summary requirements name personal data this recording does not hold: {listed}. "
        "Remove it or describe the role instead, for example “the customer”"
    ),

    # The modes of the summary, as the settings dialog names them.
    "Решения и задачи": "Decisions and tasks",
    "Краткий пересказ": "Brief retelling",
    "Договорённости сторон": "What the parties agreed",
    "Официальный протокол": "Formal minutes",
    "Письмо по итогам (follow-up)": "Follow-up letter",
    "Разбор интервью / 1-на-1": "Interview / 1-on-1 review",

    # Models: the picker, and the download that failed.
    "Не найдена модель распознавания речи. Скачайте её в настройках.": (
        "The speech recognition model was not found. Download it in the settings"
    ),
    "Не найдена модель поиска персональных данных. Переустановите приложение.": (
        "The personal data detection model was not found. Reinstall the app"
    ),
    "Неизвестная STT-модель: {model_id}": "Unknown STT model: {model_id}",
    "Неизвестная модель: {model_id}": "Unknown model: {model_id}",
    "Загрузка моделей запрещена политикой организации.": (
        "Downloading models is forbidden by the organisation policy"
    ),
    "Загрузка уже идёт.": "A download is already running",
    "Сейчас идёт загрузка моделей.": "The models are downloading right now",
    "Не удалось загрузить модели. Попробуйте позже.": (
        "The models could not be downloaded. Try again later"
    ),
    "Модель сейчас используется. Закройте приложение и попробуйте снова.": (
        "The model is in use. Quit the app and try again"
    ),
    "Загрузка остановлена.": "The download was stopped",
    "Сервер моделей ответил {status}. Попробуйте позже.": (
        "The model server answered {status}. Try again later"
    ),
    "Нет связи с сервером моделей. Проверьте подключение и попробуйте снова.": (
        "No connection to the model server. Check the connection and try again"
    ),
    "Файл {path} не прошёл проверку. Загрузка начнётся заново.": (
        "The file {path} failed the check. The download starts over"
    ),
    "Не удалось скачать модель в Ollama: {error}": "Could not download the model into Ollama: {error}",
    "По умолчанию: быстрая, с пунктуацией и цифрами (152-ФЗ)": (
        "The default: fast, with punctuation and digits (152-FZ)"
    ),
    "Полная точность fp32, пунктуация и цифры (152-ФЗ)": (
        "Full fp32 accuracy, punctuation and digits (152-FZ)"
    ),
    "Быстрый CTC-декодер с пунктуацией и цифрами (152-ФЗ)": (
        "A fast CTC decoder with punctuation and digits (152-FZ)"
    ),
    "Русский и английский в одном потоке, лёгкая (без нормализации цифр)": (
        "Russian and English in one stream, light (no digit normalisation)"
    ),
    "Сверхлёгкая русская модель для телефонии и быстрых созвонов": (
        "An ultra-light Russian model for telephony and quick calls"
    ),
    "25 европейских языков, высокая точность для RU + EN": (
        "25 European languages, high accuracy for RU + EN"
    ),
    "Дообученный на русском Whisper Turbo, для сложной речи": (
        "Whisper Turbo fine-tuned on Russian, for difficult speech"
    ),
    "Мультиязычная модель NVIDIA (EN, RU и др.)": "A multilingual NVIDIA model (EN, RU and more)",
    "Русская модель с пунктуацией и капитализацией": (
        "A Russian model with punctuation and capitalisation"
    ),
    "Большая мультиязычная GigaAM": "The large multilingual GigaAM",
    "Классическая русская модель GigaAM v2": "The classic Russian GigaAM v2 model",
    "Облегчённый форк Parakeet TDT (RU + EN)": "A lighter fork of Parakeet TDT (RU + EN)",
    "Английская CTC-модель NVIDIA": "NVIDIA's English CTC model",
    "Английская RNN-T модель NVIDIA": "NVIDIA's English RNN-T model",
    "Английская TDT-модель NVIDIA v2": "NVIDIA's English TDT model v2",
    "Компактная офлайн-модель для русского языка": "A compact offline model for Russian",
    "Ультралёгкая русская модель (25 МБ)": "An ultra-light Russian model (25 MB)",
    "Быстрый мультиязычный Whisper Base": "Fast multilingual Whisper Base",
    "Мультиязычный Whisper Large v3 Turbo": "Multilingual Whisper Large v3 Turbo",
    "Поиск персональных данных (ruBERT)": "Personal data detection (ruBERT)",
    "Разделение по говорящим": "Speaker separation",

    # The cues of the dictation, and a sound of the person's own.
    "Тёплый сигнал": "Warm cue",
    "Дерево": "Wood",
    "Капля": "Droplet",
    "Низкий колокольчик": "Low chime",
    "Мягкий аккорд": "Soft chord",
    "Тихий тик": "Quiet tick",
    "Стекло": "Glass",
    "Без звука": "Muted",
    "{label} — старт": "{label} — start",
    "{label} — стоп": "{label} — stop",
    "свой звук": "my sound",
    "Неизвестный набор звуков.": "Unknown sound set",
    "Неизвестный звук.": "Unknown sound",
    "Такой звук не подходит.": "That sound cannot be used",
    "Такого звука нет.": "No such sound",
    "Файл больше 4 МБ.": "The file is larger than 4 MB",
    "Нужен WAV без сжатия (PCM).": "An uncompressed WAV (PCM) is needed",
    "Это не WAV-файл.": "This is not a WAV file",
    "Файл пустой.": "The file is empty",
    "Звук длиннее {seconds} с.": "The sound is longer than {seconds} s",

    # Settings, the provider and the key.
    "Сохранено": "Saved",
    "Ключ проверен и сохранён": "The key was checked and saved",
    "Ключ пустой": "The key is empty",
    "Ключ рабочий": "The key works",
    "Ключ отклонён (401)": "The key was rejected (401)",
    "Ключ отклонён (403)": "The key was rejected (403)",
    "Провайдер ответил {status}": "The provider answered {status}",
    "Не удалось связаться с {root}: {error}": "Could not reach {root}: {error}",
    "Не удалось получить список моделей: {error}": "Could not fetch the list of models: {error}",
    "Укажите имя модели, например qwen2.5:3b": "Name the model, for example qwen2.5:3b",
    "Ключ API не задан, укажите его в настройках": "No API key is set, add one in the settings",
    "Ключ API не задан и локальная LLM не настроена": (
        "No API key is set and no local LLM is configured"
    ),
    "Адрес не задан": "No address is set",
    "Это не похоже на адрес сервера": "This does not look like a server address",
    "Поддерживаются только http и https": "Only http and https are supported",
    "Локальный сервер: запрос не уходит из машины": (
        "Local server: the request never leaves this machine"
    ),
    "Внешний сервис: уходит только маскированный текст": (
        "External service: only masked text leaves this machine"
    ),

    # What an organisation decides and a person cannot change in the app.
    "Настройки задаёт организация.": "Settings are set by the organisation",
    "Настройки задаёт организация. Изменить их в приложении нельзя.": (
        "Settings are set by the organisation and cannot be changed in the app"
    ),
    "Настройки задаёт организация. Свои пресеты добавить нельзя.": (
        "Settings are set by the organisation. You cannot add your own presets"
    ),
    "Адрес сервиса задан организацией.": "The service address is set by the organisation",
    "Срок хранения задан организацией.": "The retention period is set by the organisation",
    "Маскирование личных данных задано организацией и не отключается.": (
        "Masking of personal data is set by the organisation and cannot be switched off"
    ),
    "Выгрузку отчётов запрещает политика организации.": (
        "Exporting reports is forbidden by the organisation policy"
    ),

    # The policy file the organisation hands over.
    "файл политики не читается: {error}": "the policy file cannot be read: {error}",
    "файл политики должен быть объектом JSON": "the policy file must be a JSON object",
    "неизвестный ключ «{name}»": "unknown key “{name}”",
    "нужен адрес, начинающийся с http:// или https://": (
        "an address starting with http:// or https:// is needed"
    ),
    "нужно true или false": "true or false is needed",
    "нужно целое число дней от 1 до {days}": "a whole number of days from 1 to {days} is needed",
    "нужно «allow» или «deny»": "“allow” or “deny” is needed",

    # The licence and the trial.
    "Подпись лицензии не проверяется: файл изменён или выдан не нами": (
        "The licence signature does not check out: the file was changed or was not issued by us"
    ),
    "Это не файл лицензии": "This is not a licence file",
    "Файл лицензии повреждён": "The licence file is damaged",
    "Файл лицензии не читается": "The licence file cannot be read",
    "В лицензии не хватает обязательных полей": "The licence is missing required fields",
    "Срок лицензии истёк": "The licence has expired",
    "Срок этой лицензии уже истёк": "This licence has expired already",
    "Срок в лицензии не распознан": "The date in the licence cannot be read",
    "Лицензия не действует": "The licence is not valid",
    "Пробный период закончился": "The trial period is over",

    # The focuses of the summary that a person writes themselves.
    "Название пресета не может быть пустым.": "The preset name cannot be empty",
    "Опишите, что вытащить из записи: хотя бы одну фразу.": (
        "Describe what to pull out of the recording: at least one phrase"
    ),
    "Слишком длинное описание: до {max} символов.": (
        "The description is too long: up to {max} characters"
    ),
    "Встроенный пресет не редактируется: сделайте свою копию.": (
        "A built-in preset cannot be edited: make your own copy"
    ),
    "Встроенный пресет удалить нельзя.": "A built-in preset cannot be deleted",
    "Пресет не найден: возможно, его уже удалили.": (
        "No such preset: it may have been deleted already"
    ),

    # The backup to S3.
    "S3 не настроен. Укажите параметры в Настройках.": (
        "S3 is not configured. Set the parameters in Settings"
    ),
    "Заполните все поля S3 (endpoint, регион, бакет, Key ID, Secret Key).": (
        "Fill in every S3 field (endpoint, region, bucket, Key ID, Secret Key)"
    ),
    "Ошибка записи в бакет ({status}): {text}": "Writing to the bucket failed ({status}): {text}",
    "Ошибка чтения из бакета ({status})": "Reading from the bucket failed ({status})",
    "Подключение к бакету «{bucket}» работает.": "The connection to the bucket “{bucket}” works",
    "Сетевая ошибка S3: {exc}": "S3 network error: {exc}",
    "S3 вернул {status}: {text}": "S3 answered {status}: {text}",

    # The LLM this app runs itself.
    "llama-server не найден. Установите llama.cpp (brew install llama.cpp).": (
        "llama-server was not found. Install llama.cpp (brew install llama.cpp)"
    ),
    "Нет скачанной GGUF-модели. Нажмите «Скачать Qwen2.5 3B».": (
        "No GGUF model is downloaded. Press “Download Qwen2.5 3B”"
    ),
    "llama-server завершился при запуске": "llama-server exited while starting up",
    "llama-server не ответил вовремя": "llama-server did not answer in time",

    # The dictation history.
    "Пустая запись диктовки.": "Empty dictation",
    "Некорректная запись для восстановления.": "This entry cannot be restored",

    # The calendar, and a meeting that has no name yet.
    "Не удалось прочитать календарь: {error}": "Could not read the calendar: {error}",
    "Встреча": "Meeting",
    "Неизвестный клиент: {target}": "Unknown client: {target}",
    "Некорректный JSON в {path}: {err}": "Invalid JSON in {path}: {err}",

    # Questions across meetings.
    "Введите вопрос": "Enter a question",
    "Подходящих записей встреч не найдено.": "No matching meeting recordings were found",
}

STAGES: dict[str, str] = {
    "Транскрибация аудио": "Transcribing audio",
    "Распознавание речи": "Transcribing",
    "Диктовка": "Dictation",
    "Обработка текста (LLM)": "Text processing (LLM)",
    "Определение говорящих": "Speaker turns",
    "Определение говорящих у микрофона": "Speaker turns at the microphone",
    "Определение собеседников": "Speaker turns on the other side",
    "Маскирование персональных данных": "Masking personal data",
}
