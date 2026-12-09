# Десктопное приложение (macOS + Windows + Linux)

Нативное приложение с двойным кликом: без Docker, без терминала. Electron рисует
окно, рядом крутится Python-процесс (FastAPI + ONNX), который делает всю обработку.
Сборка и проверка идут отдельно на macOS, Windows и Linux.

```
Electron окно  ──HTTP 127.0.0.1──►  Python sidecar (FastAPI + ONNX)
                                        │
                                        ├─ STT:  GigaAM v3 e2e-ctc  (onnx-asr)
                                        ├─ PII:  ruBERT PII NER     (onnxruntime)
                                        └─ LLM:  OpenRouter (только маскированный текст)
```

Слушает только `127.0.0.1`. Ничего не поднимается наружу, прокси и CORS не нужны:
sidecar сам отдаёт собранный веб-интерфейс.

## Сборка платформа-за-платформой, не кросс-компиляция

Electron кросс-платформенный, но бандл нет. Каждая платформа собирается на себе:

- **PyInstaller не кросс-компилируется.** Бинарь Python получается только под ту ОС и
  архитектуру, где идёт сборка. То же самое с `onnxruntime`: под macOS свои колёса,
  и именно установка на маке делает доступным CoreML.
- **`electron-builder` для `target: mac`** требует macOS: кодирование, подпись и
  нотариальное завершение делаются инструментами Xcode.
- **Windows-бандл** собирается на Windows: `build.ps1` вызывает PyInstaller и
  `electron-builder --win nsis --x64`, а `verify.ps1` проверяет sidecar, модели,
  маскирование и OpenAPI.

Поэтому `./desktop/build.sh --mac` запускается **на том MacBook**, где будет работать
приложение. Под Linux всё собирается на Linux: `./desktop/build.sh --linux` даёт
`AppImage` и `deb`. Windows собирается только на Windows через `build.ps1`.

## Что нужно

**macOS (основная цель):**
- macOS 13+, Apple Silicon (M1/M2/M3/M4)
- Node.js (`brew install node`)
- Python 3.11+ (`brew install python@3.12`)
- Xcode Command Line Tools (`xcode-select --install`) для кодирования `.app`

**Windows 10/11 x64:**
- Node.js 18+
- Python 3.11+ из python.org или Microsoft Store
- PowerShell 5.1+; Visual Studio не нужен, потому что PyAV и onnxruntime
  поставляются готовыми wheel-пакетами

**Linux:**
- Node.js, Python 3.11+
- для сборки `deb` нужны `fakeroot`/`dpkg`; для запуска `AppImage` нужен FUSE

Rust не нужен: оболочка на Electron.

## Сборка

```bash
./desktop/build.sh          # цель выбирается по платформе автоматически
./desktop/build.sh --mac    # принудительно mac (только на маке)
./desktop/build.sh --linux  # принудительно linux
```

```powershell
# Windows 10/11 x64
./desktop/build.ps1
./desktop/verify.ps1
```

Для macOS используйте `build.sh --mac` и `verify.sh`; для Windows — `build.ps1` и
`verify.ps1`.

Скрипт проходит четыре шага и сам проверяет окружение:

1. `web/` → `npm run build` (собранный интерфейс)
2. `api/` → PyInstaller → `api/dist/protokol-api/` (Python-процесс, **onedir**)
3. `desktop/` → `electron-builder` (цель под текущую платформу)
4. Печатает, куда класть модели

Python-зависимости ставятся в локальный `api/.venv`, который скрипт создаёт сам,
если его нет. Это не случайность: `pip install` в системный Python сейчас падает с
`externally-managed-environment` (PEP 668), и на Linux, и на Homebrew-питоне под
macOS. Свой интерпретатор можно подставить через `PROTOKOL_PYTHON=/путь/к/python`.

Результат:
- macOS: `desktop/release/protokol-<version>-arm64.dmg` и `.zip`
- Windows: `desktop/release/protokol-<version>-x64.exe` и `win-unpacked/`
- Linux: `desktop/release/*<version>*.AppImage`, `*.deb` и `linux-unpacked/`

`onedir`, а не `onefile`: однофайловый бандл распаковывает ~200 МБ нативных
библиотек во временный каталог при каждом запуске. Для приложения, которое
открывают весь день, это лишние секунды при старте.

## Модели скачиваются при первом запуске

Модели не входят в сборку: `.app` собирается без них. При первом запуске приложение
предлагает скачать модели (около 696 МиБ, один раз) с Hugging Face и кладёт их в
`~/Library/Application Support/protokol-desktop/models/` на macOS,
`%APPDATA%\protokol-desktop\models\` на Windows или
`~/.config/protokol-desktop/models/` на Linux. Каждый файл закреплён за
ревизией репозитория и проверяется по SHA-256 (`api/model_store.py`): если на
Hugging Face что-то изменится, проверка не пройдёт и файл не встанет. Докачка
продолжается с того места, где прервалась.

Что лежит внутри сборки (`Contents/Resources/` в `.app`):

```
resources/
├── sidecar/protokol-api/ сайдкар (PyInstaller onedir) + _internal
└── web/                   собранный веб-интерфейс
```

Для разработки из исходников `./download_models.sh` заполняет `./models` теми же
файлами по тем же ревизиям, а `MODELS_DIR` указывает сайдкару другую папку.
Авторы и лицензии моделей перечислены в README, в разделе «Модели и лицензии».

Пока моделей нет, `/api/analyse` и `/api/transcribe` отвечают `503` с понятным текстом,
а интерфейс показывает экран загрузки. Сервер при этом работает и ничего не падает.
Проверить собранное приложение целиком: `./desktop/verify.sh`.

### Чем проверяется интерфейс

Раздел «Интерфейс» в `verify.sh` поднимает настоящий Chrome по протоколу DevTools
и смотрит на живой рендер — контраст во всех состояниях и обеих темах, поведение
на ширинах 1280/1024/900/640, зум 200 %, рендер печати, вложенные интерактивные
элементы и сворачивание разделов с настоящим кликом.

Две вещи, на которые стоит смотреть, если эти проверки вдруг начнут проходить
подозрительно легко:

- **Данные.** Sidecar читает историю из файла рядом с `.env`, то есть из
  `PROTOKOL_ENV_FILE` (старое имя `STTSHKA_ENV_FILE` ещё читается). Запущенный без
  него, он берёт путь внутри бандла и показывает пустое приложение: контраста
  проверяется в разы меньше, а документ открывать нечем. `verify.sh` задаёт
  `PROTOKOL_ENV_FILE` на пользовательский файл, если тот есть.
- **Пустой результат.** `all({}.values()` — истина, поэтому проверка, чей
  селектор перестал совпадать с разметкой, отчитается «всё в порядке», ничего не
  сделав. Каждая такая проверка обязана падать, когда не нашла объект работы, а
  не когда нашла слишком мало. Обе доведены до падения на заведомо сломанном
  варианте.

## Производительность на Apple Silicon

Инференс идёт на **CPU**, и это осознанный выбор, а не запасной вариант. CoreML
(`CoreMLExecutionProvider`) проверен на MacBook Pro M4 Pro и отключён по умолчанию:

- штатный инструмент onnxruntime `check_onnx_model_mobile_usability` выдаёт по всем
  трём нашим моделям «not recommended» — 195–244 раздела у gigaam int8 с
  покрытием 18–19% узлов, 110–214 разделов у CAM++ с 60–79%;
- замер на часовой записи: с CoreML 18,28 с против 17,37 с на CPU, плюс 13%
  процессорного времени и 33% памяти;
- причина — не неподдерживаемые операции, а границы разделов: CoreML забирает
  часть графа, а каждый переход CoreML↔CPU копирует тензоры, и накладные расходы
  съедают выигрыш;
- руководство самого onnxruntime для мобильных сценариев советует начинать с CPU
  для квантованных моделей — наш gigaam int8 как раз такой случай.

Вернуть CoreML можно без пересборки:

```bash
USE_COREML=1 open "/Applications/Protokol.app"
```

Какой провайдер реально подхватился: видно в `GET /api/health`: `providers`
показывает, что запрошено, а `ner_provider`: что onnxruntime взял по факту
(заполняется после первого `/api/mask`, `null` раньше).

> Проверка CoreML шла на M4 Pro (48 ГБ). На M1 Pro с 16 ГБ поведение может
> отличаться, и `ner_provider` для NER-модели не сверялся — замер был только на
> диаризации.

## Если macOS ругается на подпись

По умолчанию сборка подписывается ad-hoc с hardened runtime: она работает на той машине,
где собрана, а на других macOS предупредит, что разработчик не известен. Для личного
использования достаточно правого клика → «Открыть» или `xattr -cr "/Applications/Protokol.app"`.
В бандл входят `PrivacyInfo.xcprivacy` и текст политики конфиденциальности; секреты
провайдеров хранятся в macOS Keychain, а ATS разрешает HTTP только для loopback.

Для установки у других людей нужна подпись Developer ID и нотаризация. Сборка умеет
это, если заданы две переменные:

- `PROTOKOL_SIGN_IDENTITY`: имя сертификата `Developer ID Application` из связки ключей,
  например `Developer ID Application: Имя Фамилия (TEAMID)`;
- `PROTOKOL_NOTARY_PROFILE`: профиль `notarytool`, создаётся один раз:

```bash
xcrun notarytool store-credentials "protokol-notary" --apple-id "<apple id>" --team-id "<TEAMID>"
```

Пароль для нотаризации — app-specific password. Его вводит владелец в этой команде;
в репозитории и в переменных окружения пароля нет.

```bash
PROTOKOL_SIGN_IDENTITY="Developer ID Application: Имя Фамилия (TEAMID)" \
PROTOKOL_NOTARY_PROFILE="protokol-notary" \
./desktop/build.sh --mac
```

Сборка проверяет подпись распакованного приложения и внутри смонтированного DMG,
отправляет DMG на нотаризацию, приклеивает билет и проверяет Gatekeeper. Сертификат
Developer ID и учётная запись Apple Developer нужны владельцу продукта; без них
подписанную сборку не получить.

### Коммерческий release workflow

`.github/workflows/release.yml` запускается по тегу `v*` на self-hosted runner с
метками `macOS` и `ARM64`. Runner должен иметь:

- Python 3.12 и Node.js 22;
- Xcode Command Line Tools и Chrome для `desktop/verify.sh`;
- установленный сертификат `Developer ID Application` в связке ключей;
- профиль `notarytool`, который передаётся переменной `PROTOKOL_NOTARY_PROFILE`;
- секреты репозитория `PROTOKOL_SIGN_IDENTITY` и `PROTOKOL_NOTARY_PROFILE`.

Workflow сверяет версию тега с `web/package.json` и `desktop/package.json`, собирает
подписанный и нотаризованный DMG/ZIP, скачивает модели, запускает полную проверку
бандла и реального инференса и только затем публикует артефакты. Без подписывающих
секретов release останавливается: ad-hoc сборка не является commercial-артефактом.

### Автообновление

Подписанная сборка получает `build.extraMetadata.protokol.autoUpdate=true`. При запуске
она проверяет GitHub release feed `latest-mac.yml`, скачивает обновление и спрашивает
пользователя перед установкой и перезапуском. Ad-hoc-сборка не запускает updater и
использует прежнюю ручную ссылку. Release workflow публикует `latest-mac.yml` вместе
с DMG и ZIP.

## Структура проекта

| Путь | Что это |
| --- | --- |
| `desktop/main.js` | Оболочка: ищет свободный порт, запускает sidecar, ждёт `/api/health`, открывает окно |
| `desktop/package.json` | `electron-builder` конфиг: macOS arm64, Windows x64 (NSIS), Linux (AppImage, deb) |
| `desktop/build.sh`, `desktop/verify.sh` | Сборка и проверка на macOS и Linux |
| `desktop/build.ps1`, `desktop/verify.ps1` | Сборка и проверка на Windows |
| `desktop/entitlements.mac.plist` | Hardened runtime: JIT, локальная сеть, чтение файлов |
| `api/protokol-api.spec` | PyInstaller spec для sidecar |
| `api/main.py` | `__main__`-блок читает `PORT`/`HOST`, оболочке достаточно породить бинарь |

## Отладка

Запуск из исходников (модели из репозитория, Python из `PATH`):

```bash
cd web && npm run build
cd ../desktop && PROTOKOL_PYTHON=python3 npx electron .
```

Оболочка печатает адрес sidecar в stdout:

```
[protokol] sidecar ready on http://127.0.0.1:52341
```

Если приложение не стартует, оно покажет диалог с хвостом лога sidecar: там и
причина (обычно: нет моделей, либо не тот Python).

> Заметка для Linux: в контейнере/CI Electron требует `--no-sandbox` (там не
> настроен SUID-песочница): `npx electron . --no-sandbox`. На macOS этого флага
> не нужно и работать он будет без него.
>
> Там же в окружении без GPU нужен `--in-process-gpu`: без него отдельный
> GPU-процесс падает с «GPU process isn't usable» и приложение закрывается.
> Оба флага нужны только в таком окружении: на обычном Linux-десктопе и на macOS
> приложение стартует без них.

Проверка готовой сборки на любой платформе:

```bash
./desktop/verify.sh
```

Она проверяет бандл, модели в папке приложения (или в `MODELS_DIR`, если его задать),
реальный инференс и какой провайдер подхватился, и завершается ненулевым кодом при
любой ошибке. Если моделей ещё нет, откройте приложение и загрузите их, либо проверьте
другую папку через `MODELS_DIR`.

## Обновление поверх старой копии

Если ставить поверх уже установленного приложения, старое надо убрать целиком:

```bash
rm -rf "/Applications/Protokol.app"     # или перетащить в Finder, что заменяет
ditto "desktop/release/mac-arm64/protokol.app" "/Applications/Protokol.app"
xattr -cr "/Applications/Protokol.app"
codesign --verify --deep --strict "/Applications/Protokol.app"
```

`ditto` в существующий каталог **дописывает**, а не заменяет: файлы предыдущей
сборки остаются внутри бандла, и подпись перестаёт проходить проверку с
«a sealed resource is missing or invalid». Приложение при этом может запуститься
и работать — поломка невидима, пока не проверишь `codesign --verify` независимо.
Перетаскивание из образа мысленно в Finder проблемы не имеет: он заменяет пакет
целиком.

Сборка проверяет подпись сама (`build.sh`) — но это проверка бандла в
`desktop/release/`. Скопированная в `/Applications` копия может оказаться битой
именно так, как описано выше, поэтому после установки проверку повторяют.
