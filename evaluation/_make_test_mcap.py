#!/usr/bin/env python3
"""
_make_test_mcap.py - служебный генератор синтетического .mcap-файла
для тестирования rosbag2_to_tum.py.

Это НЕ часть публикуемого пайплайна - используется только чтобы
проверить, что конвертер реально читает MCAP/CDR и производит
корректный TUM-файл, при отсутствии настоящих записей со стенда.

Топики и типы сообщений соответствуют docs/dataset_structure.md.
"""
import struct
import numpy as np
from mcap_ros2.writer import Writer

OUT_PATH = "/tmp/test_scene1_run1_0.mcap"

IMU_SCHEMA_TEXT = """
std_msgs/Header header
geometry_msgs/Quaternion orientation
float64[9] orientation_covariance
geometry_msgs/Vector3 angular_velocity
float64[9] angular_velocity_covariance
geometry_msgs/Vector3 linear_acceleration
float64[9] linear_acceleration_covariance
================================================================================
MSG: std_msgs/Header
uint32 seq
builtin_interfaces/Time stamp
string frame_id
================================================================================
MSG: builtin_interfaces/Time
int32 sec
uint32 nanosec
================================================================================
MSG: geometry_msgs/Quaternion
float64 x
float64 y
float64 z
float64 w
================================================================================
MSG: geometry_msgs/Vector3
float64 x
float64 y
float64 z
"""

ODOM_SCHEMA_TEXT = """
std_msgs/Header header
string child_frame_id
geometry_msgs/PoseWithCovariance pose
geometry_msgs/TwistWithCovariance twist
================================================================================
MSG: std_msgs/Header
uint32 seq
builtin_interfaces/Time stamp
string frame_id
================================================================================
MSG: builtin_interfaces/Time
int32 sec
uint32 nanosec
================================================================================
MSG: geometry_msgs/PoseWithCovariance
geometry_msgs/Pose pose
float64[36] covariance
================================================================================
MSG: geometry_msgs/Pose
geometry_msgs/Point position
geometry_msgs/Quaternion orientation
================================================================================
MSG: geometry_msgs/Point
float64 x
float64 y
float64 z
================================================================================
MSG: geometry_msgs/Quaternion
float64 x
float64 y
float64 z
float64 w
================================================================================
MSG: geometry_msgs/TwistWithCovariance
geometry_msgs/Twist twist
float64[36] covariance
================================================================================
MSG: geometry_msgs/Twist
geometry_msgs/Vector3 linear
geometry_msgs/Vector3 angular
================================================================================
MSG: geometry_msgs/Vector3
float64 x
float64 y
float64 z
"""


def main():
    n = 20
    t0_sec = 1717500000

    with open(OUT_PATH, "wb") as f:
        writer = Writer(f)
        imu_schema = writer.register_msgdef("sensor_msgs/msg/Imu", IMU_SCHEMA_TEXT)
        odom_schema = writer.register_msgdef("nav_msgs/msg/Odometry", ODOM_SCHEMA_TEXT)

        for i in range(n):
            t_ns = (t0_sec + i * 0.05) * 1e9
            sec = int(t_ns // 1e9)
            nanosec = int(t_ns % 1e9)

            # /oak/imu - IMU-сообщение (не содержит позы, только ориентацию/скорости)
            writer.write_message(
                topic="/oak/imu",
                schema=imu_schema,
                message={
                    "header": {"seq": i, "stamp": {"sec": sec, "nanosec": nanosec}, "frame_id": "oak_imu"},
                    "orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                    "orientation_covariance": [0.0] * 9,
                    "angular_velocity": {"x": 0.001, "y": 0.0, "z": 0.0},
                    "angular_velocity_covariance": [0.0] * 9,
                    "linear_acceleration": {"x": 0.0, "y": 0.0, "z": 9.81},
                    "linear_acceleration_covariance": [0.0] * 9,
                },
                log_time=int(t_ns),
                publish_time=int(t_ns),
                sequence=i,
            )

            # /odom - тестовый топик с оценкой позы (какой-то SLAM-узел публикует ее в rosbag2)
            x = 0.02 * i
            y = 0.001 * i
            writer.write_message(
                topic="/odom",
                schema=odom_schema,
                message={
                    "header": {"seq": i, "stamp": {"sec": sec, "nanosec": nanosec}, "frame_id": "map"},
                    "child_frame_id": "base_link",
                    "pose": {
                        "pose": {
                            "position": {"x": x, "y": y, "z": 0.0},
                            "orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
                        },
                        "covariance": [0.0] * 36,
                    },
                    "twist": {
                        "twist": {
                            "linear": {"x": 0.4, "y": 0.0, "z": 0.0},
                            "angular": {"x": 0.0, "y": 0.0, "z": 0.0},
                        },
                        "covariance": [0.0] * 36,
                    },
                },
                log_time=int(t_ns),
                publish_time=int(t_ns),
                sequence=i,
            )

        writer.finish()

    print(f"[OK] Тестовый MCAP записан: {OUT_PATH} ({n} сообщений на топик)")


if __name__ == "__main__":
    main()
