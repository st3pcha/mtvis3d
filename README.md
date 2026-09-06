# MTvis3D

Локальное Dash-приложение для подготовки, просмотра и анализа данных и моделей магнитотеллурики (ModEM и FEMTIC).

## Требования

- 64-битная Python 3.11 или 3.12;
- Windows, Linux или macOS для основных функций приложения;
- Windows для автоматического запуска включённого `makeDHexaMesh.exe` при экспорте конформной FEMTIC-сетки.

## Установка

Склонируйте репозиторий и перейдите в его каталог:

```shell
git clone https://github.com/st3pcha/mtvis3d.git
cd mtvis3d
```

```shell
python -m pip install -r requirements.txt
```

Версии обязательных зависимостей зафиксированы в `requirements.txt` как
проверенный совместный набор.

## Запуск

```shell
python run.py
```

Для запуска с режимом отладки:

```shell
python run.py --debug
```

Откройте <http://127.0.0.1:8050> в браузере.
