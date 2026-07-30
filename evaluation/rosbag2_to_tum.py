#!/usr/bin/env python3
"""
rosbag2_to_tum.py - извлечение оцененной траектории из rosbag2 (MCAP)
в формат TUM для последующей оценки через evaluate_slam.py / evo.

Назначение
----------
SLAM-алгоритмы датасета (ORB-SLAM3, FAST-LIO2, FAST-LIVO2) публикуют
свою одометрию/траекторию в rosbag2-сессию во время записи (обычно
топик типа nav_msgs/msg/Odometry или geometry_msgs/msg/PoseStamped).
Этот скрипт читает такой топик из .mcap-файла и сохраняет его в
текстовом формате TUM:

    timestamp tx ty tz qx qy qz qw

совместимом с evo и с уже имеющимся evaluate_slam.py.

Статус и допущения (ВАЖНО, прочитать перед использованием)
------------------------------------------------------------
На момент написания скрипта реальные rosbag2-записи со стенда еще
не выложены (см. раздел "Открытый воспроизводимый датасет" статьи -
датасет находится на этапе оформления свидетельства о регистрации).
Поэтому скрипт разработан и протестирован на синтетическом MCAP-файле
(см. _make_test_mcap.py) со следующими рабочими допущениями:

  1. Название топика с траекторией передается через --topic и по
     умолчанию равно "/odom". Если конкретный алгоритм публикует позу
     в другой топик (например "/orb_slam3/camera_pose" или
     "/Odometry" у FAST-LIO2/FAST-LIVO2 в их типовых конфигурациях),
     нужно явно указать --topic при вызове.
  2. Поддерживаются два типа сообщений: nav_msgs/msg/Odometry и
     geometry_msgs/msg/PoseStamped. При необходимости поддержку других
     типов (например geometry_msgs/msg/TransformStamped из /tf) легко
     добавить по аналогии в extract_pose().
  3. Время берется из заголовка сообщения (header.stamp), а не из
     mcap log_time, чтобы соответствовать таймстампам эталонной
     траектории (PTPv2-синхронизация, см. раздел 3 статьи).
  4. Скрипт не выполняет выравнивание системы координат и коррекцию
     масштаба - это уже делает evo_ape/evo_rpe на следующем шаге
     пайплайна (evaluate_slam.py), поэтому здесь только пересборка
     формата, без изменения самих значений позы.

После получения реальных записей со стенда допущение (1) и, возможно,
(2) потребуют однократной проверки/корректировки под фактические
топики конкретных ROS 2-пакетов ORB-SLAM3 / FAST-LIO2 / FAST-LIVO2.

Использование
--------------
  # Одиночный файл
  python3 rosbag2_to_tum.py --bag scene1_run1_0.mcap \\
      --topic /odom --out scene1_run1.tum

  # Пакетный режим по всей папке с сессиями (см. dataset_structure.md)
  python3 rosbag2_to_tum.py --batch --dataset-dir dataset/ \\
      --topic /odom --out-dir results/orb_slam3/
"""

import argparse
import sys
from pathlib import Path
from typing import Optional

from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

SUPPORTED_TYPES = {
    "nav_msgs/msg/Odometry",
    "geometry_msgs/msg/PoseStamped",
}


def extract_pose(schema_name: str, msg) -> Optional[tuple]:
    """
    Достает (sec, nanosec, x, y, z, qx, qy, qz, qw) из декодированного
    ROS2-сообщения. Возвращает None, если тип сообщения не поддержан.
    """
    if schema_name == "nav_msgs/msg/Odometry":
        stamp = msg.header.stamp
        pos = msg.pose.pose.position
        ori = msg.pose.pose.orientation
    elif schema_name == "geometry_msgs/msg/PoseStamped":
        stamp = msg.header.stamp
        pos = msg.pose.position
        ori = msg.pose.orientation
    else:
        return None

    return (stamp.sec, stamp.nanosec,
            pos.x, pos.y, pos.z,
            ori.x, ori.y, ori.z, ori.w)


def convert_bag_to_tum(bag_path: str, topic: str, out_path: str) -> int:
    """
    Читает один .mcap-файл, извлекает сообщения указанного топика
    и пишет их в формате TUM. Возвращает число записанных строк.
    """
    rows = []
    seen_types = set()

    with open(bag_path, "rb") as f:
        reader = make_reader(f, decoder_factories=[DecoderFactory()])

        for schema, channel, message, ros_msg in reader.iter_decoded_messages(
            topics=[topic]
        ):
            seen_types.add(schema.name)
            pose = extract_pose(schema.name, ros_msg)
            if pose is None:
                continue
            sec, nanosec, x, y, z, qx, qy, qz, qw = pose
            t = sec + nanosec * 1e-9
            rows.append((t, x, y, z, qx, qy, qz, qw))

    if not rows:
        if seen_types:
            print(f"    [WARN] Топик '{topic}' найден, но тип(ы) сообщений "
                  f"{sorted(seen_types)} не поддержаны extract_pose(). "
                  f"Ожидались: {sorted(SUPPORTED_TYPES)}", file=sys.stderr)
        else:
            print(f"    [WARN] Топик '{topic}' не найден в {bag_path} "
                  f"или пуст.", file=sys.stderr)
        return 0

    rows.sort(key=lambda r: r[0])

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="ascii") as f:
        for t, x, y, z, qx, qy, qz, qw in rows:
            f.write(f"{t:.6f} {x:.6f} {y:.6f} {z:.6f} "
                    f"{qx:.6f} {qy:.6f} {qz:.6f} {qw:.6f}\n")

    return len(rows)


def convert_single(args):
    n = convert_bag_to_tum(args.bag, args.topic, args.out)
    if n > 0:
        print(f"[OK] {args.bag} -> {args.out} ({n} строк, топик '{args.topic}')")
    else:
        print(f"[FAIL] {args.bag}: 0 строк записано", file=sys.stderr)
        sys.exit(1)


def convert_batch(args):
    """
    Ожидаемая структура (см. docs/dataset_structure.md):
      dataset/
        scene1_textured/
          scene1_run1/scene1_run1_0.mcap
          scene1_run2/scene1_run2_0.mcap
          ...
        scene2_planar/
          ...
    Результат сохраняется в out_dir/sceneN_runM.tum, что совпадает
    с ожидаемой структурой evaluate_slam.py (--results-dir).
    """
    dataset_dir = Path(args.dataset_dir)
    bag_files = sorted(dataset_dir.glob("scene*/scene*_run*/*.mcap"))

    if not bag_files:
        print(f"[WARN] Файлы *.mcap не найдены в {dataset_dir}", file=sys.stderr)
        return

    total_ok, total_fail = 0, 0
    for bag_path in bag_files:
        # Имя сессии из имени файла: scene1_run1_0.mcap -> scene1_run1
        session_name = "_".join(bag_path.stem.split("_")[:2])
        out_path = Path(args.out_dir) / f"{session_name}.tum"

        n = convert_bag_to_tum(str(bag_path), args.topic, str(out_path))
        if n > 0:
            print(f"[OK] {bag_path.name} -> {out_path} ({n} строк)")
            total_ok += 1
        else:
            print(f"[FAIL] {bag_path.name}: 0 строк", file=sys.stderr)
            total_fail += 1

    print(f"\n[СВОДКА] Успешно: {total_ok}, отказов: {total_fail}, "
          f"всего файлов: {len(bag_files)}")


def main():
    parser = argparse.ArgumentParser(
        description="Конвертация траектории из rosbag2 (MCAP) в формат TUM")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--bag", help="Путь к одному .mcap файлу")
    mode.add_argument("--batch", action="store_true",
                       help="Пакетный режим по всей папке датасета")

    parser.add_argument("--topic", default="/odom",
                         help="Топик с оцененной траекторией "
                              "(по умолчанию /odom; см. допущение 1 в шапке файла)")
    parser.add_argument("--out", help="Выходной .tum файл (для --bag)")
    parser.add_argument("--dataset-dir", default="dataset/",
                         help="Корень датасета (для --batch)")
    parser.add_argument("--out-dir", default="results/",
                         help="Папка для .tum файлов (для --batch)")

    args = parser.parse_args()

    if args.bag:
        if not args.out:
            parser.error("--bag требует --out")
        convert_single(args)
    else:
        convert_batch(args)


if __name__ == "__main__":
    main()
