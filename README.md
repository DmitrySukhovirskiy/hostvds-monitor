# hostvds-monitor

Безопасный мониторинг VPS и управление ежедневными задачами.

## Цель проекта

Создать лёгкий инструмент для контроля состояния VPS `server-r4ho75` и выполнения согласованных ежедневных проверок. Проект разрабатывается как бесплатная альтернатива платным запускам браузерной автоматизации.

## Основные принципы безопасности

- Сначала только чтение (read-only).
- Никаких изменений на VPS без отдельного согласия пользователя.
- Никакого произвольного выполнения shell-команд через GitHub Actions.
- Не хранить пароли, токены, приватные ключи и cookies в Git.
- Не более трёх активных задач одновременно.
- Записывать результаты, ошибки, пропуски и прерывания.
- Не удалять и не перемещать пользовательские файлы автоматически.

## Текущая ежедневная задача

`VPS-DAILY-001` — проверка суммарного размера двух расположений независимо:

- VPS: `/srv/temp-convert/`
- Dropbox: `/TempFile.org`

Порог VPS фиксирован: `100000000` байт. Базовый порог Dropbox `/TempFile.org` настраивается отдельно в реестре (по умолчанию `104857600` байт = 100 MiB). На каждом подтверждённом ручном запуске Dropbox API `users_get_space_usage` проверяет свободную квоту; эффективный порог равен базовому порогу плюс `floor(95% × проверенное свободное место)`. Для этого требуется OAuth scope `account_info.read` вместе с `files.metadata.read`. Для командной квоты без персонального лимита используется остаток команды. Если персональный лимит задан, API предоставляет использование участника только в кешированном поле без отметки времени; такой ответ считается недостаточно надёжным, поэтому сканирование Dropbox не начинается и временное повышение не применяется. Если данные квоты неполные или недоступны, повышение также не применяется. Флаг `--dropbox-threshold-bytes` может переопределить только базовый порог на один запуск; файл реестра не меняется. Проверка остаётся read-only; превышение только фиксируется. Пример реестра выключен по умолчанию.

## Архитектура и статус

- Python — валидация, read-only измерители, координация результатов, журналирование, форматирование отчётов, read-only CLI и отдельный подтверждаемый one-shot runner.
- JSON — пример реестра задач и настройки.
- JSONL — append-only журнал результатов; библиотека записи подключена к отдельному явно вызываемому workflow и ручному runner, но не к read-only CLI или расписанию.
- Notion — основной источник истины для решений и статуса проекта.
- VPS — предполагаемое место будущего локального runner и защищённого вторичного журнала, только после отдельного согласования.
- GitHub — исходный код, документация, тесты и история изменений.
- GitHub Actions — только проверка кода и синтетические тесты; без доступа к VPS/Dropbox.

Удалённое управление VPS через GitHub Actions не предусмотрено. VPS не подключён к GitHub Actions.

## Структура

```text
hostvds-monitor/
├── README.md
├── requirements-test.txt
├── docs/
│   ├── architecture.md
│   ├── security.md
│   ├── vps-adapter.md
│   ├── task-runner.md
│   ├── journal-and-reports.md
│   ├── journal-path-security.md
│   ├── manual-runner-approval-contract.md
│   ├── fixed-task-composition.md
│   ├── dropbox-adapter-contract.md
│   ├── dropbox-sdk-normalization.md
│   ├── dropbox-sdk-client-adapter.md
│   ├── dropbox-credential-file.md
│   ├── vps-deployment-runbook.md
│   ├── dropbox-sdk-pinned-compatibility.md
│   └── adr/
│       ├── 0001-read-only-adapters.md
│       └── 0002-local-runner-dropbox-design.md
├── config/
│   └── tasks.example.json
├── src/
│   └── hostvds_monitor/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── config.py
│       ├── measure.py
│       ├── vps.py
│       ├── dropbox.py
│       ├── dropbox_sdk.py
│       ├── dropbox_sdk_client.py
│       ├── dropbox_credentials.py
│       ├── dropbox_provisioning.py
│       ├── runner.py
│       ├── composition.py
│       ├── manual_runner.py
│       ├── manual_entrypoint.py
│       ├── production.py
│       ├── workflow.py
│       ├── journal.py
│       └── report.py
└── tests/
    ├── test_config.py
    ├── test_measure.py
    ├── test_vps.py
    ├── test_dropbox.py
    ├── test_dropbox_sdk.py
    ├── test_dropbox_sdk_client.py
    ├── test_dropbox_credentials.py
    ├── test_dropbox_provisioning.py
    ├── test_dropbox_sdk_pinned.py
    ├── test_runner.py
    ├── test_composition.py
    ├── test_manual_runner.py
    ├── test_manual_entrypoint.py
    ├── test_production.py
    ├── test_journal.py
    ├── test_report.py
    ├── test_cli.py
    └── test_workflow.py
```

## Read-only CLI

Из корня репозитория (Python 3.11+):

```bash
PYTHONPATH=src python -m hostvds_monitor tasks
PYTHONPATH=src python -m hostvds_monitor validate --config config/tasks.example.json
PYTHONPATH=src python -m hostvds_monitor report --input path/to/run-record.json
```

- `tasks` — показывает задачи, их enabled/disabled состояние и цели; не запускает проверки.
- `validate` — проверяет JSON-реестр; не запускает проверки.
- `report` — читает существующую JSON-запись результата и печатает отчёт; не пишет журнал.

Команда `hostvds-monitor` намеренно остаётся read-only: она не выполняет задачи, не подключает адаптеры, не обращается к сети, не пишет журнал и не запускает расписание. Отдельная `hostvds-monitor-manual` предназначена для одной явно подтверждённой задачи.

## Ручной одноразовый runner

Отдельная команда (не read-only CLI) предназначена для запуска ровно одной утверждённой задачи после явного подтверждения:

```bash
hostvds-monitor-manual --config <approved-registry.json> --task-id VPS-DAILY-001 --journal <absolute-journal.jsonl> --credentials <private-dropbox-credentials.json> [--dropbox-threshold-bytes <bytes>] --confirm
```

Команда откажется работать от `root`, требует системную учётную запись `dc-agent` (имя определяется по effective UID через системную базу пользователей) и дополнительно проверяет hostname `server-r4ho75`. Без `--confirm`, валидного реестра, безопасного пути журнала или приватного credential-файла адаптеры не запускаются. Она не имеет режима запуска всех задач, не повторяет попытки автоматически и не настраивает расписание. `--dropbox-threshold-bytes` задаёт положительный целочисленный порог только для Dropbox и только на этот запуск; без флага берётся значение из реестра. Порог VPS не меняется.

**Не запускать на реальном VPS до отдельного согласования** Dropbox app/access type и OAuth scope, provisioning credentials и журнала, фактических прав выбранного пользователя на `/srv/temp-convert/`, deployment и первого live-запуска. Установка команды сама по себе такого разрешения не даёт.


### Dropbox credential provisioning (отдельный approval gate)

Для будущей одноразовой настройки предусмотрена отдельная команда:

```bash
sudo hostvds-monitor-provision-dropbox
```

Она требует интерактивный root terminal, запрашивает App Key, скрыто принимает App Secret и authorization code, выполняет только Dropbox OAuth token exchange и создаёт файл credentials с владельцем `dc-agent:dc-agent` и режимом `0600`. Она не сканирует папки, не вызывает quota/metadata API и не запускает мониторинг. Существующая read-only команда и ручной runner не изменяются; runner по-прежнему должен работать только от `dc-agent`.

**Команду пока не запускать:** её код и синтетические тесты не являются разрешением на OAuth consent, ввод App Secret, установку на VPS или создание credential-файла. Подробности — в [docs/dropbox-credential-file.md](docs/dropbox-credential-file.md) и [docs/vps-deployment-runbook.md](docs/vps-deployment-runbook.md).

## Локальные тесты

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Тесты используют синтетические данные и временные каталоги. Они не подключаются к VPS или Dropbox и не выполняют системных команд.

## Реализовано

- Строгий разбор и валидация примера реестра задач.
- Локальный измеритель размера каталога с no-follow обходом: символические ссылки не обходятся.
- Фиксированный read-only VPS-адаптер для `/srv/temp-convert/`; отказ доступа возвращается как `permission_denied`, а не как нулевой размер.
- Отдельная интерактивная команда для будущего Dropbox OAuth provisioning: ввод App Secret/authorization code через скрытые prompts, обмен authorization code на refresh token, безопасное создание credential-файла для `dc-agent`; в CI только синтетические тесты, сама команда не запускалась.
- Метаданные Dropbox: отдельный измеритель `/TempFile.org`, нормализация SDK-моделей, read-only адаптер для метаданных и получения квоты, а также строгий расчёт временного порога. Добавлены безопасный загрузчик явно указанного файла credentials и helper создания SDK-клиента; секреты не хранятся в репозитории. Реальные сетевые запросы и OAuth не выполнялись.
- Координатор задач с явной передачей адаптеров: выключенная задача пропускается; отсутствующий адаптер и ошибки измерения отображаются как отказ; результаты источников не смешиваются.
- Append-only JSONL библиотека: проверка записи, санитизация полей, отказ от symlink (при поддержке платформой), режим файла 0600 и fsync.
- Явно вызываемый библиотечный workflow и отдельная команда `hostvds-monitor-manual`: одна выбранная задача, обязательный `--confirm`, явные пути конфигурации/журнала/Dropbox credentials, фиксированные read-only адаптеры и без автоматических повторов.
- Детерминированный текстовый отчёт из санитизированной записи; управляющие символы экранируются, чтобы не допустить подделки строк отчёта.
- Read-only CLI для просмотра задач, проверки конфигурации и вывода отчёта по существующей записи.
- Синтетические unit-тесты для всех перечисленных компонентов.

## Не реализовано

- Выполнение OAuth consent/provisioning на VPS, создание реального credential-файла и реальные Dropbox quota/metadata API-запросы.
- Развёртывание ручного runner на VPS, проверка фактических прав `dc-agent` на `/srv/temp-convert/` и создание защищённого каталога журнала.
- Интеграция с расписанием, уведомлениями и live-инфраструктурой.
- Развёртывание runner на VPS и live-измерение каталогов.

Координатор и workflow не импортируют и не выбирают адаптеры автоматически: вызывающая сторона должна явно передать их. Dropbox SDK adapter принимает уже созданный SDK-shaped объект, но сам не создаёт Dropbox-клиент, не читает credentials и не выполняет OAuth/network. Workflow требует от вызывающей стороны явно указать путь журнала; он не создаёт родительские каталоги. Существующая команда `hostvds-monitor` остаётся read-only и не вызывает workflow; только отдельная `hostvds-monitor-manual` запускает один явно подтверждённый workflow. GitHub Actions остаётся только CI и не обращается к VPS/Dropbox. Примеры выше показывают запуск read-only CLI непосредственно из исходного дерева через `PYTHONPATH=src`. При установке distribution используйте зарегистрированную команду `hostvds-monitor`. Для отдельного ручного запуска предусмотрена команда `hostvds-monitor-manual` с обязательными `--config`, `--task-id`, `--journal`, `--credentials` и `--confirm`; она не запускается автоматически. Команда не должна использоваться на реальном сервере до отдельного согласования доступа, credential provisioning, прав VPS, каталога журнала и первого live-запуска.
