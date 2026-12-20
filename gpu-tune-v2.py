#!/usr/local/bin/python3.14
import time
import signal
import sys
import glob
import os
from pynvml import (
    nvmlInit, nvmlShutdown, nvmlDeviceGetHandleByIndex,
    nvmlDeviceSetGpcClkVfOffset, nvmlDeviceSetMemClkVfOffset,
    nvmlDeviceGetGpcClkMinMaxVfOffset, nvmlDeviceGetMemClkMinMaxVfOffset,
    nvmlDeviceGetNumFans, nvmlDeviceSetFanSpeed_v2,
    nvmlDeviceSetDefaultFanSpeed_v2, nvmlDeviceGetTemperature,
    NVML_TEMPERATURE_GPU
)

# === НАСТРОЙКИ РАЗГОНА ===
CORE_OFFSET_MHZ = 200
MEM_OFFSET_NVML = 4000

# === КРИВАЯ ВЕНТИЛЯТОРОВ: (Температура °C, Обороты %) ===
GPU_FAN_CURVE = [
    (25, 50),
    (35, 70),
    (45, 80),
    (55, 100),
    (65, 100),
    (80, 100),
]

# === КРИВАЯ КОРПУСНОГО ВЕНТИЛЯТОРА: (Температура GPU °C, PWM 0-255) ===
CASE_FAN_CURVE = [
    (25, 173),  # ~60% - тихий фоновый обдув
    (35, 255),  # 100%
    (45, 255),  # 100%
    (55, 255),  # 100%
    (65, 255),
    (80, 255),
]


def find_hwmon(chip_name="nct6798"):
    for path in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            with open(os.path.join(path, "name")) as f:
                if f.read().strip() == chip_name:
                    return path
        except OSError:
            pass
    raise RuntimeError(f"Controller {chip_name} not found in /sys/class/hwmon/")


HWMON_DIR = find_hwmon("nct6798")
CASE_FAN_PWM = f"{HWMON_DIR}/pwm5"
CASE_FAN_ENABLE = f"{HWMON_DIR}/pwm5_enable"


def calc_curve(temp, curve):
    if temp <= curve[0][0]: return curve[0][1]
    if temp >= curve[-1][0]: return curve[-1][1]
    for i in range(len(curve) - 1):
        t1, v1 = curve[i]
        t2, v2 = curve[i + 1]
        if t1 <= temp <= t2:
            return int(v1 + (v2 - v1) * (temp - t1) / (t2 - t1))
    return curve[-1][1]


def set_case_fan(pwm_val):
    try:
        with open(CASE_FAN_ENABLE, 'w') as f:
            f.write('1')
        with open(CASE_FAN_PWM, 'w') as f:
            f.write(str(max(0, min(255, pwm_val))))
    except Exception as e:
        print(f"[WARN] Case fan failed: {e}")


def restore_case_fan():
    try:
        # 5 = возврат управления в режим ASUS Q-Fan (Smart Fan IV)
        with open(CASE_FAN_ENABLE, 'w') as f:
            f.write('5')
        print("[INFO] Case fan restored to BIOS Q-Fan (mode 5)")
    except Exception as e:
        print(f"[WARN] Failed to restore case fan: {e}")


nvmlInit()
handle = nvmlDeviceGetHandleByIndex(0)
num_fans = nvmlDeviceGetNumFans(handle)


def cleanup(signum=None, frame=None):
    print("\n[INFO] Cleaning up...")
    for idx in range(num_fans):
        try:
            nvmlDeviceSetDefaultFanSpeed_v2(handle, idx)
        except:
            pass
    restore_case_fan()
    nvmlShutdown()
    sys.exit(0)


signal.signal(signal.SIGTERM, cleanup)
signal.signal(signal.SIGINT, cleanup)

gpc_min, gpc_max = nvmlDeviceGetGpcClkMinMaxVfOffset(handle)
mem_min, mem_max = nvmlDeviceGetMemClkMinMaxVfOffset(handle)

nvmlDeviceSetGpcClkVfOffset(handle, max(gpc_min, min(gpc_max, CORE_OFFSET_MHZ)))
nvmlDeviceSetMemClkVfOffset(handle, max(mem_min, min(mem_max, MEM_OFFSET_NVML)))
print(f"[OK] OC: Core +{CORE_OFFSET_MHZ}MHz, Mem +{MEM_OFFSET_NVML}")
print(f"[OK] GPU fans: {num_fans}, Case fan: {CASE_FAN_PWM}")

last_gpu = -1
last_case = -1

try:
    while True:
        temp = nvmlDeviceGetTemperature(handle, NVML_TEMPERATURE_GPU)

        gpu_target = calc_curve(temp, GPU_FAN_CURVE)
        if abs(gpu_target - last_gpu) >= 2:
            for idx in range(num_fans):
                nvmlDeviceSetFanSpeed_v2(handle, idx, gpu_target)
            last_gpu = gpu_target

        case_target = calc_curve(temp, CASE_FAN_CURVE)
        if abs(case_target - last_case) >= 5:
            set_case_fan(case_target)
            last_case = case_target
            print(f"[FAN] {temp}°C | GPU: {gpu_target}% | Case PWM: {case_target}/255")

        time.sleep(3)
finally:
    cleanup()

