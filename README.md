# Indoor SLAM Dataset – Multimodal Benchmark with Controlled Sensor Degradation

[![License: CC BY 4.0](https://img.shields.io/badge/License-CC%20BY%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by/4.0/)
[![ROS2](https://img.shields.io/badge/ROS2-Humble-blue)](https://docs.ros.org/en/humble/)

> **Спешилова А. А., Кирнос В. П.**  
> Ярославский государственный университет им. П. Г. Демидова, Физико-технический факультет  
> Статья принята на конференцию ГрафиКон 2026.

## Описание

Открытая мультимодальная база данных для сравнительной оценки алгоритмов одновременной локализации и построения карты (SLAM) в условиях **внутри помещений** с **контролируемыми режимами деградации** сенсорных каналов.

### Ключевые характеристики

| Параметр | Значение |
|---|---|
| Число сессий | 18 (6 сценариев × 3 повтора) |
| Суммарный объем | ≈ 28 ГБ |
| Длительность сессии | 4–6 мин |
| Пройденная дистанция | 25–40 м |
| Точность эталона | ≈ 2 см СКО |
| Формат записи | rosbag2 (MCAP) |
| Эталонные траектории | TUM-формат |

## Измерительный стенд

- **Лидар:** Livox Mid-360 (твердотельный, 360°×59°, 200 кГц)
- **Камера:** Luxonis OAK-D-Lite (стерео + RGB + ИИУ BMI270, глобальный затвор)
- **Вычислитель:** Raspberry Pi 5 (8 ГБ ОЗУ, NVMe 512 ГБ)
- **ОС:** Ubuntu 22.04 + ROS 2 Humble
- **Синхронизация:** PTPv2 (IEEE 1588), расхождение < 1 мс
- **Запись:** rosbag2/MCAP, до 60 МБ/с

## Сценарии деградации

| № | Сценарий | Деградирующий канал |
|---|---|---|
| 1 | Коридор с богатой текстурой | – (базовый) |
| 2 | Однотонные стены | Визуальный |
| 3 | Динамические объекты | Визуальный |
| 4 | Низкая освещенность (5–20 лк) | Визуальный |
| 5 | Вырожденная геометрия | Лидарный |
| 6 | Комбинированный | Визуальный + лидарный |

## Структура репозитория

```
indoor-slam-dataset/
├── setup/                  # Настройка стенда
│   ├── install_ros2.sh         # Установка ROS 2 Humble
│   ├── calibrate_sensors.sh    # Калибровка лидар–камера
│   ├── setup_ptp.sh            # Настройка PTPv2 синхронизации
│   └── record_session.sh       # Запуск записи сессии
├── evaluation/             # Оценка алгоритмов
│   ├── rosbag2_to_tum.py       # Конвертация rosbag2 (MCAP) -> TUM
│   ├── evaluate_slam.py        # Пакетная оценка ATE/RPE
│   └── requirements.txt
├── comparison/             # Визуализация и сравнение
│   ├── plot_results.py         # Все графики статьи
│   └── requirements.txt
├── configs/                # Конфигурационные файлы алгоритмов
│   ├── orb_slam3/
│   ├── fast_lio2/
│   └── fast_livo2/
└── docs/
    └── dataset_structure.md
```

## Быстрый старт

```bash
# 1. Установить зависимости
pip install -r evaluation/requirements.txt

# 2. Скачать датасет (ссылка будет добавлена после публикации)
# wget https://...

# 3. Извлечь траекторию алгоритма из rosbag2 в формат TUM
#    (топик по умолчанию /odom; при необходимости укажите свой топик,
#    см. допущения в шапке rosbag2_to_tum.py)
python evaluation/rosbag2_to_tum.py \
  --bag dataset/scene1_textured/scene1_run1/scene1_run1_0.mcap \
  --topic /odom --out results/orb_slam3/scene1_run1.tum

# 4. Оценить один алгоритм на одной сессии
python evaluation/evaluate_slam.py \
  --traj results/orb_slam3/scene1_run1.tum \
  --gt   dataset/gt/scene1_run1.tum \
  --algo ORB-SLAM3 --scene 1

# 5. Пакетная оценка всех 54 прогонов
python evaluation/evaluate_slam.py --batch --results-dir results/ --gt-dir dataset/gt/

# 6. Построить все графики
python comparison/plot_results.py --csv results/summary.csv --out figures/
```

## Результаты

| Алгоритм | ATE среднее (м) | СКО по повторам (м) |
|---|---|---|
| ORB-SLAM3 | 0.19 | 0.076 |
| FAST-LIO2 | 0.12 | 0.060 |
| **FAST-LIVO2** | **0.09** | **0.028** |

Все парные различия статистически значимы (критерий Манна–Уитни, α = 0.05).

## Цитирование

```bibtex
@inproceedings{Speshilova2026,
  author    = {Спешилова, Анастасия А. and Кирнос, Василий П.},
  title     = {Мультимодальная база данных для сравнительной оценки алгоритмов {SLAM}
               в условиях контролируемой деградации сенсорных каналов},
  booktitle = {Труды 36-й Международной конференции по компьютерной графике и зрению (ГрафиКон 2026)},
  year      = {2026},
  address   = {Санкт-Петербург, Россия}
}
```

## Лицензия

- **Код:** MIT License
- **Датасет и документация:** Creative Commons Attribution 4.0 International (CC BY 4.0)
