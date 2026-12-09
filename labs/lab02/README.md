# Лабораторная работа 2 · Сходство исходного кода

Пакет сравнивает две учебные сдачи по токенам Python или по структуре программы (AST). В отчёте видны оценка от 0 до 1, строки разрешённого шаблона и примеры совпадений из обоих исходников.

## Быстрый запуск в Windows

1. Откройте репозиторий на GitHub, выберите тег `lab-2` и нажмите **Code → Download ZIP**. Распакуйте архив целиком. В Проводнике откройте папку `labs\lab02`, где лежит этот README. В адресной строке введите `powershell` и нажмите Enter. Если у вас уже есть локальная копия репозитория, достаточно открыть её папку `labs\lab02`.
2. Один раз создайте окружение и установите оба пакета. Команды рассчитаны на Python 3.13. При установленном Python 3.12 замените `-3.13` на `-3.12`.

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install ../lab01 ".[test]"
   ```

3. Проверьте проект и сравните исходную функцию с версией, где переименованы переменные.

   ```powershell
   .\.venv\Scripts\python.exe -m pytest -q
   $report = .\.venv\Scripts\python.exe -m school_analysis compare guard-base guard-rename --method ast --threshold 1 | ConvertFrom-Json
   $report.result | Select-Object left, right, score, review_required
   $report.result.evidence | Format-List
   ```

   Ожидается **13 passed**. Для пары `guard-base` и `guard-rename` значения будут **score = 1** и **review_required = True**. Поля `left_lines` и `right_lines` указывают первую и последнюю строки совпавшего фрагмента. Если в команде сравнения заменить `ast` на `token`, оценка станет примерно **0,111**.

## Что ещё можно проверить

Из той же папки выполните нужную команду.

```powershell
.\.venv\Scripts\python.exe -m school_analysis top guard-base -k 3
.\.venv\Scripts\python.exe -m school_analysis compare sub-001 sub-002 --corpus ../lab01/data/submissions.jsonl
.\.venv\Scripts\python.exe evaluate.py --out my-results
.\.venv\Scripts\python.exe benchmark.py --out my-results/before.json
.\.venv\Scripts\python.exe benchmark.py --cached --out my-results/after.json
```

`top` выводит ближайшие работы других студентов того же задания. Для точных копий `sub-001` и `sub-002` из ЛР 1 ожидается оценка 1. Параметр `--threshold` включает сигнал ручного разбора. Без порога или при отсутствии оценки поле `review_required` равно `null`.

## Демонстрация нового шаблона

В исходной конфигурации пара `short-a-base` / `short-a-copy` получает 1. Создайте копию конфигурации, где строка `left = 1` тоже разрешена как шаблон.

```powershell
$cfg = Get-Content -Raw -Encoding utf8 config.json | ConvertFrom-Json
$cfg.version = '2'
$cfg.templates.squares += 'left = 1'
$cfg | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 config-demo.json
.\.venv\Scripts\python.exe -m school_analysis compare short-a-base short-a-copy --config config-demo.json
```

В отчёте появится `config_version` со значением `2` и новый `config_hash`. В обеих работах шаблоном станут строки 1 и 3. После исключения шаблона множество 3-грамм пусто, поэтому результат — `score: null`, причина — `empty_union`.

## Материалы

- [Отчёт с оценкой качества, разбором ошибок и замерами](REPORT.md)
- [Исходники сдач](data/submissions.jsonl), [происхождение и разбиение](data/origins.json), [размеченные пары](data/pairs.jsonl)
- [Метрики эксперимента](results/quality.json) и [попарные отчёты с координатами](results/pair_reports.jsonl)
- [Журнал использования ИИ и доработок](AI_USAGE.md)

## Как проверить влияние кэша

Из папки `labs/lab02` после установки выполните команду в PowerShell.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_experiment.py::test_optimization_keeps_scores_and_evidence
```

Ожидается **2 passed**. Тест запускается отдельно для токенов и AST. Для каждой пары работ он сравнивает полные отчёты при включённом и отключённом кэше, включая номера исходных строк и причины отказа.
