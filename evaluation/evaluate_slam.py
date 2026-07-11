#!/usr/bin/env python3
"""
evaluate_slam.py — Пакетная оценка точности SLAM-алгоритмов по метрикам ATE и RPE.

Оборачивает пакет evo (https://github.com/MichaelGrupp/evo) для:
  - Одиночной оценки: одна траектория vs эталон
  - Пакетного режима (--batch): все 54 прогона → итоговый CSV
  - Статистического сравнения (--stats): критерий Манна–Уитни между алгоритмами

Использование:
  # Одиночный прогон
  python evaluate_slam.py \\
      --traj results/orb_slam3/scene1_run1.tum \\
      --gt   dataset/gt/scene1_run1.tum \\
      --algo ORB-SLAM3 --scene 1

  # Пакетный режим
  python evaluate_slam.py --batch \\
      --results-dir results/ \\
      --gt-dir      dataset/gt/ \\
      --out         results/summary.csv

  # Статистический анализ
  python evaluate_slam.py --stats --csv results/summary.csv
"""

import argparse
import os
import sys
import json
import csv
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np


# ---------------------------------------------------------------------------
# Константы датасета
# ---------------------------------------------------------------------------
ALGORITHMS = ["orb_slam3", "fast_lio2", "fast_livo2"]
ALGO_LABELS = {
    "orb_slam3":  "ORB-SLAM3",
    "fast_lio2":  "FAST-LIO2",
    "fast_livo2": "FAST-LIVO2",
}
SCENES = {
    1: "Коридор (богатая текстура)",
    2: "Однотонные стены",
    3: "Динамические объекты",
    4: "Низкая освещённость",
    5: "Вырожденная геометрия",
    6: "Комбинированный",
}
N_RUNS = 3  # повторов на сценарий


# ---------------------------------------------------------------------------
# Вызов evo для одной пары (trajectory, ground_truth)
# ---------------------------------------------------------------------------
def run_evo_ape(traj_path: str, gt_path: str, align: bool = True) -> dict:
    """
    Запускает evo_ape tum и возвращает словарь с ATE-статистикой.
    Возвращает None при ошибке (потеря трекинга и т.п.).
    """
    cmd = [
        "evo_ape", "tum",
        gt_path, traj_path,
        "--align",          # SE(3) выравнивание по Умэяме
        "--correct_scale",  # оценка масштаба (для монокулярных методов)
        "--save_results", "/tmp/evo_result.zip",
        "--no_warnings",
    ]
    if not align:
        cmd.remove("--align")
        cmd.remove("--correct_scale")

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=120
        )
        if result.returncode != 0:
            print(f"    [WARN] evo_ape вернул ошибку: {result.stderr.strip()[:200]}")
            return None
    except subprocess.TimeoutExpired:
        print("    [WARN] evo_ape завис (timeout 120 с)")
        return None
    except FileNotFoundError:
        print("[ERROR] evo не установлен. Выполните: pip install evo")
        sys.exit(1)

    # Парсим вывод evo
    stats = {}
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith("rmse"):
            stats["ate_rmse"] = float(line.split()[-1])
        elif line.startswith("mean"):
            stats["ate_mean"] = float(line.split()[-1])
        elif line.startswith("std"):
            stats["ate_std"] = float(line.split()[-1])
        elif line.startswith("max"):
            stats["ate_max"] = float(line.split()[-1])
        elif line.startswith("min"):
            stats["ate_min"] = float(line.split()[-1])

    return stats if stats else None


def run_evo_rpe(traj_path: str, gt_path: str, delta: float = 1.0) -> Optional[float]:
    """
    Запускает evo_rpe tum с базой delta (метры) и возвращает RMSE RPE.
    """
    cmd = [
        "evo_rpe", "tum",
        gt_path, traj_path,
        "--align",
        "--delta", str(delta),
        "--delta_unit", "m",
        "--no_warnings",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            if line.strip().startswith("rmse"):
                return float(line.strip().split()[-1])
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None
    return None


# ---------------------------------------------------------------------------
# Одиночная оценка
# ---------------------------------------------------------------------------
def evaluate_single(traj: str, gt: str, algo: str, scene: int) -> dict:
    print(f"\n[INFO] Оцениваем: {algo} | Сцен. {scene}")
    print(f"       Траектория: {traj}")
    print(f"       Эталон:     {gt}")

    ate_stats = run_evo_ape(traj, gt)
    rpe_rmse  = run_evo_rpe(traj, gt)

    if ate_stats is None:
        print(f"    [RESULT] ОТКАЗ (потеря трекинга или ошибка)")
        return {"algo": algo, "scene": scene, "status": "FAIL",
                "ate_rmse": None, "rpe_rmse": None}

    print(f"    [RESULT] ATE RMSE = {ate_stats['ate_rmse']:.4f} м | "
          f"RPE RMSE = {rpe_rmse:.4f} м" if rpe_rmse else
          f"    [RESULT] ATE RMSE = {ate_stats['ate_rmse']:.4f} м | RPE = N/A")

    return {
        "algo":     algo,
        "scene":    scene,
        "status":   "OK",
        "ate_rmse": ate_stats.get("ate_rmse"),
        "ate_mean": ate_stats.get("ate_mean"),
        "ate_std":  ate_stats.get("ate_std"),
        "ate_max":  ate_stats.get("ate_max"),
        "rpe_rmse": rpe_rmse,
    }


# ---------------------------------------------------------------------------
# Пакетный режим: обходим все алгоритмы × сцены × повторы
# ---------------------------------------------------------------------------
def evaluate_batch(results_dir: str, gt_dir: str, out_csv: str):
    """
    Ожидаемая структура results_dir:
      results/
        orb_slam3/
          scene1_run1.tum
          scene1_run2.tum
          ...
        fast_lio2/
          scene1_run1.tum
          ...
        fast_livo2/
          ...
    Ожидаемая структура gt_dir:
      dataset/gt/
        scene1_run1.tum
        scene2_run1.tum
        ...
    """
    rows = []
    for algo in ALGORITHMS:
        algo_dir = Path(results_dir) / algo
        if not algo_dir.exists():
            print(f"[WARN] Папка не найдена: {algo_dir} — пропускаем")
            continue
        for scene_id in range(1, len(SCENES) + 1):
            for run in range(1, N_RUNS + 1):
                traj_file = algo_dir / f"scene{scene_id}_run{run}.tum"
                gt_file   = Path(gt_dir) / f"scene{scene_id}_run{run}.tum"

                if not gt_file.exists():
                    print(f"[WARN] Эталон не найден: {gt_file}")
                    continue

                if not traj_file.exists():
                    print(f"[WARN] Траектория не найдена: {traj_file} — отказ")
                    rows.append({
                        "algo": ALGO_LABELS[algo], "scene": scene_id,
                        "run": run, "status": "MISSING",
                        "ate_rmse": None, "rpe_rmse": None,
                    })
                    continue

                res = evaluate_single(
                    str(traj_file), str(gt_file),
                    ALGO_LABELS[algo], scene_id
                )
                res["run"] = run
                rows.append(res)

    # Сохраняем CSV
    if rows:
        fieldnames = ["algo", "scene", "run", "status",
                      "ate_rmse", "ate_mean", "ate_std", "ate_max", "rpe_rmse"]
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        print(f"\n[OK] Результаты сохранены: {out_csv}")
        _print_summary(rows)
    else:
        print("[WARN] Нет результатов для сохранения")


def _print_summary(rows: list):
    """Выводит сводную таблицу средних ATE по алгоритмам."""
    print("\n" + "="*60)
    print(" Сводка по алгоритмам (ATE RMSE, м)")
    print("="*60)
    for algo_key in ALGORITHMS:
        label = ALGO_LABELS[algo_key]
        values = [r["ate_rmse"] for r in rows
                  if r.get("algo") == label and r.get("ate_rmse") is not None]
        if values:
            print(f"  {label:15s}: среднее={np.mean(values):.4f}  "
                  f"std={np.std(values):.4f}  n={len(values)}")
        else:
            print(f"  {label:15s}: нет данных")
    print("="*60)


# ---------------------------------------------------------------------------
# Статистический анализ: критерий Манна–Уитни
# ---------------------------------------------------------------------------
def run_stats(csv_path: str):
    try:
        from scipy.stats import mannwhitneyu
    except ImportError:
        print("[ERROR] scipy не установлен. Выполните: pip install scipy")
        sys.exit(1)

    import csv as csvmod
    rows = []
    with open(csv_path, encoding="utf-8") as f:
        reader = csvmod.DictReader(f)
        for row in reader:
            rows.append(row)

    def get_ate(algo_label):
        return [float(r["ate_rmse"]) for r in rows
                if r.get("algo") == algo_label
                and r.get("status") == "OK"
                and r.get("ate_rmse")]

    pairs = [
        ("ORB-SLAM3",  "FAST-LIO2"),
        ("ORB-SLAM3",  "FAST-LIVO2"),
        ("FAST-LIO2",  "FAST-LIVO2"),
    ]

    print("\n" + "="*60)
    print(" Критерий Манна–Уитни (α = 0.05, двусторонний)")
    print("="*60)
    for a, b in pairs:
        x, y = get_ate(a), get_ate(b)
        if not x or not y:
            print(f"  {a} ↔ {b}: недостаточно данных")
            continue
        stat, p = mannwhitneyu(x, y, alternative="two-sided")
        sig = "✅ значимо" if p < 0.05 else "❌ не значимо"
        print(f"  {a} ↔ {b}:  U={stat:.1f}  p={p:.4f}  {sig}")
    print("="*60)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Оценка точности SLAM по метрикам ATE и RPE")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--batch",  action="store_true",
                      help="Пакетный режим: все алгоритмы × сцены × повторы")
    mode.add_argument("--stats",  action="store_true",
                      help="Статистический анализ по готовому CSV")

    # Одиночный режим
    parser.add_argument("--traj",  help="Путь к .tum файлу траектории")
    parser.add_argument("--gt",    help="Путь к .tum файлу эталона")
    parser.add_argument("--algo",  help="Название алгоритма")
    parser.add_argument("--scene", type=int, help="Номер сценария (1–6)")

    # Пакетный режим
    parser.add_argument("--results-dir", default="results/",
                        help="Папка с результатами алгоритмов")
    parser.add_argument("--gt-dir",      default="dataset/gt/",
                        help="Папка с эталонными траекториями")
    parser.add_argument("--out",         default="results/summary.csv",
                        help="Выходной CSV файл")

    # Статистика
    parser.add_argument("--csv", help="CSV файл для статистического анализа")

    args = parser.parse_args()

    if args.stats:
        if not args.csv:
            parser.error("--stats требует --csv")
        run_stats(args.csv)
    elif args.batch:
        evaluate_batch(args.results_dir, args.gt_dir, args.out)
    else:
        if not all([args.traj, args.gt, args.algo, args.scene]):
            parser.error("Укажите --traj, --gt, --algo, --scene "
                         "(или используйте --batch / --stats)")
        result = evaluate_single(args.traj, args.gt, args.algo, args.scene)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
