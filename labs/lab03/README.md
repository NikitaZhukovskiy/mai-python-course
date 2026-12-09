# ЛР 3 · Конкурентная обработка и состояние системы

Пакет `school-jobs` принимает учебные сдачи, запускает анализ с ограничением числа процессов и сохраняет историю в SQLite. Все команды ниже выполняются в PowerShell из папки `labs\lab03`. Скачайте репозиторий целиком, поскольку установка использует соседние папки ЛР 1 и 2.

## Проверка за несколько минут

Откройте папку `labs\lab03` в Проводнике, введите `powershell` в адресную строку и нажмите Enter. Один раз установите проект и запустите тесты.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ../lab01 ../lab02 ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
```

Ожидается **15 passed**. Для Python 3.12 замените `-3.13` на `-3.12`. Далее загрузите 12 сдач и запустите пакет из двух заданий.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m school_jobs submit ../lab01/data/submissions.jsonl
$jobs = & $python -m school_jobs analyze sub-001 sub-002 --key demo --analyzer token | ConvertFrom-Json
$jobs | Format-Table job_id, submission_id, status, attempt_no
& $python -m school_jobs report $jobs[0].job_id
```

У обоих заданий ожидается статус `succeeded`. В отчёте поле `findings` содержит число уникальных токеновых 3-грамм и примеры строк исходника. При повторном запуске пакета с ключом `demo` вернутся прежние ID. Чтобы создать новую попытку, задайте другой ключ.

Закройте окно и откройте PowerShell в той же папке. Каждая команда запускает новый процесс, историю он читает из `jobs.sqlite3`.

```powershell
$python = '.\.venv\Scripts\python.exe'
$history = & $python -m school_jobs status | ConvertFrom-Json
$history | Format-Table job_id, status, attempt_no, error
$done = $history | Where-Object status -eq succeeded | Select-Object -First 1
& $python -m school_jobs report $done.job_id
```

## Отмена на защите

В первом окне запустите управляемую задержку с новым ключом. Флаг `--mode hang` удерживает задание до отмены или тайм-аута.

```powershell
.\.venv\Scripts\python.exe -m school_jobs analyze sub-001 --key "cancel-$([guid]::NewGuid())" --mode hang --timeout 120
```

Во втором окне в той же папке выполните команды ниже. Первое окно покажет `cancelled`. При необходимости повторно вызовите `status`, чтобы увидеть завершение отмены.

```powershell
$python = '.\.venv\Scripts\python.exe'
$running = & $python -m school_jobs status | ConvertFrom-Json
$job = $running | Where-Object status -eq running | Select-Object -First 1
& $python -m school_jobs cancel $job.job_id
& $python -m school_jobs status $job.job_id
```

## Дополнительные сценарии

```powershell
.\.venv\Scripts\python.exe -m school_jobs analyze sub-001 sub-002 sub-003 --limit 1 --queue 1 --key overflow
.\.venv\Scripts\python.exe -m school_jobs analyze sub-001 --mode hang --timeout 0.2 --key timeout
.\.venv\Scripts\python.exe -m school_jobs analyze sub-001 --mode error --key fail
.\.venv\Scripts\python.exe -m school_jobs recover
.\.venv\Scripts\python.exe benchmark.py
```

В первом примере третья заявка получает `queue_full`. Далее ожидаются `timed_out` и `failed`. После аварийного прерывания `recover` помечает незавершённые попытки как `failed` с причиной `interrupted`. При следующем `analyze` восстановление выполняется автоматически. Для продолжения анализа передайте новый ключ.

Используйте `--db другая.sqlite3` перед подкомандой для отдельной базы. Анализаторы ЛР 1 — `length`, `template` и `missing-explanation`. Для `token` и `ast` пакет извлекает признаки одной сдачи через ЛР 2. Разрешённый блок задаётся параметром `--template`. Параметр `--delay` задаёт задержку в секундах. Справку выводит `python -m school_jobs analyze --help` в активированном окружении.

Код выхода 0 означает успешный вызов, 1 — в пакете есть отказ, ошибка, тайм-аут или отмена, 2 — ошибка команды или доступа к хранилищу.

[Отчёт и измерения](REPORT.md) · [Результаты трёх прогонов](benchmark.json) · [Использование ИИ](AI_USAGE.md)

## Как проверить восстановление и повтор запроса

Из папки `labs/lab03` после установки выполните команду в PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_storage.py::test_rollback_and_recovery tests/test_storage.py::test_key_race
```

Ожидается **2 passed**. Первый тест вызывает сбой записи и повторно открывает базу. Второй одновременно отправляет четыре запроса с одним ключом и проверяет, что создана одна попытка. Оба теста используют временные базы SQLite.
