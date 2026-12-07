# Лабораторная работа 1 · Python Core

Для запуска нужен Python 3.12 или новее. Выполните команды из каталога `labs/lab01` в активированном виртуальном окружении.

```console
python -m pip install -e ".[dev]"
school-lab import data/submissions.jsonl
school-lab import data/invalid_submissions.jsonl
python -m pytest
```

Команда выводит JSON с массивами `accepted`, `duplicate` и `errors`. Код выхода 0 означает успешный импорт, 1 — ошибки отдельных записей, 2 — ошибку доступа к файлу. Состояние хранится в памяти в течение одного запуска.
