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

Порог для каждого расположения отдельно: `100000000` байт. Проверка должна быть read-only; превышение порога только фиксируется. Пример реестра выключен по умолчанию.

## Архитектура и статус

- Python — валидация, read-only измерители, координация результатов, журналирование, форматирование отчётов и read-only CLI.
- JSON — пример реестра задач и настройки.
- JSONL — append-only журнал результатов; библиотека записи подключена к отдельному явно вызываемому workflow, но не к CLI или расписанию.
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
│       ├── runner.py
│       ├── composition.py
│       ├── manual_runner.py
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
    ├── test_dropbox_sdk_pinned.py
    ├── test_runner.py
    ├── test_composition.py
    ├── test_manual_runner.py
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

CLI намеренно не содержит команды выполнения задач, выбора/подключения адаптеров, сетевого доступа, расписания или команд изменения файлов.

## Локальные тесты

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Тесты используют синтетические данные и временные каталоги. Они не подключаются к VPS или Dropbox и не выполняют системных команд.

## Реализовано

- Строгий разбор и валидация примера реестра задач.
- Локальный измеритель размера каталога с no-follow обходом: символические ссылки не обходятся.
- Фиксированный read-only VPS-адаптер для `/srv/temp-convert/`; отказ доступа возвращается как `permission_denied`, а не как нулевой размер.
- Метаданные Dropbox: отдельный измеритель `/TempFile.org`, нормализация SDK-моделей и адаптер для явно переданного SDK-shaped клиента. Добавлены безопасный загрузчик явно указанного файла credentials и helper создания SDK-клиента; секреты не хранятся в репозитории. Сетевые запросы и OAuth не выполняются.
- Координатор задач с явной передачей адаптеров: выключенная задача пропускается; отсутствующий адаптер и ошибки измерения отображаются как отказ; результаты источников не смешиваются.
- Append-only JSONL библиотека: проверка записи, санитизация полей, отказ от symlink (при поддержке платформой), режим файла 0600 и fsync.
- Явно вызываемый библиотечный workflow: запускает одну переданную задачу, передаёт результат в JSONL-журнал и формирует текстовый отчёт; ошибка записи отражается отдельно от результата проверки.
- Детерминированный текстовый отчёт из санитизированной записи; управляющие символы экранируются, чтобы не допустить подделки строк отчёта.
- Read-only CLI для просмотра задач, проверки конфигурации и вывода отчёта по существующей записи.
- Синтетические unit-тесты для всех перечисленных компонентов.

## Не реализовано

- OAuth-авторизация, создание Dropbox app/consent, provisioning защищённого credential-файла на VPS и реальные Dropbox API-запросы.
- Команда выполнения задач в CLI и единый пользовательский сценарий запуска.
- Подключение workflow к CLI, расписанию, уведомлениям или live-инфраструктуре.
- Развёртывание адаптера или runner на VPS и live-измерение каталогов.

Координатор и workflow не импортируют и не выбирают адаптеры автоматически: вызывающая сторона должна явно передать их. Dropbox SDK adapter принимает уже созданный SDK-shaped объект, но сам не создаёт Dropbox-клиент, не читает credentials и не выполняет OAuth/network. Workflow требует от вызывающей стороны явно указать путь журнала; он не создаёт родительские каталоги. CLI остаётся read-only и не вызывает workflow. GitHub Actions остаётся только CI и не обращается к VPS/Dropbox. Примеры выше показывают запуск CLI непосредственно из исходного дерева через `PYTHONPATH=src`. При установке проекта как Python distribution используйте зарегистрированную в package metadata console-команду; сама CLI остаётся read-only и не запускает workflow. Разработка кода и синтетические тесты не являются разрешением на запуск на реальном сервере.
