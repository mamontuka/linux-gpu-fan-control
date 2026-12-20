#!/usr/local/bin/python3.14
import time
import signal
import sys
from pynvml import (
    nvmlInit, nvmlShutdown, nvmlDeviceGetHandleByIndex,
    nvmlDeviceSetGpcClkVfOffset, nvmlDeviceSetMemClkVfOffset,
    nvmlDeviceGetGpcClkMinMaxVfOffset, nvmlDeviceGetMemClkMinMaxVfOffset,
    nvmlDeviceGetNumFans, nvmlDeviceSetFanSpeed_v2,
    nvmlDeviceSetDefaultFanSpeed_v2, nvmlDeviceGetTemperature,
    NVML_TEMPERATURE_GPU
)

# === НАСТРОЙКИ РАЗГОНА ===
CORE_OFFSET_MHZ = 200      # +200 МГц по чипу
MEM_OFFSET_NVML = 4000     # +2000 МГц по памяти GDDR7 (в единицах NVML)

# === КРИВАЯ ВЕНТИЛЯТОРОВ: (Температура °C, Обороты %) ===
FAN_CURVE = [
    (25, 50),
    (35, 70),
    (45, 80),
    (55, 100),
    (65, 100),
    (80, 100),
]

def calc_fan_speed(temp):
    if temp <= FAN_CURVE[0][0]:
        return FAN_CURVE[0][1]
    if temp >= FAN_CURVE[-1][0]:
        return FAN_CURVE[-1][1]
    for i in range(len(FAN_CURVE) - 1):
        t1, s1 = FAN_CURVE[i]
        t2, s2 = FAN_CURVE[i + 1]
        if t1 <= temp <= t2:
            return int(s1 + (s2 - s1) * (temp - t1) / (t2 - t1))
    return 100

nvmlInit()
handle = nvmlDeviceGetHandleByIndex(0)
num_fans = nvmlDeviceGetNumFans(handle)

def cleanup(signum=None, frame=None):
    for fan_idx in range(num_fans):
        try:
            nvmlDeviceSetDefaultFanSpeed_v2(handle, fan_idx)
        except Exception:
            pass
    nvmlShutdown()
    sys.exit(0)

signal.signal(signal.SIGTERM, cleanup)
signal.signal(signal.SIGINT, cleanup)

gpc_min, gpc_max = nvmlDeviceGetGpcClkMinMaxVfOffset(handle)
mem_min, mem_max = nvmlDeviceGetMemClkMinMaxVfOffset(handle)

nvmlDeviceSetGpcClkVfOffset(handle, max(gpc_min, min(gpc_max, CORE_OFFSET_MHZ)))
nvmlDeviceSetMemClkVfOffset(handle, max(mem_min, min(mem_max, MEM_OFFSET_NVML)))
print(f"Applied OC -> Core: +{CORE_OFFSET_MHZ} MHz, Mem NVML: +{MEM_OFFSET_NVML} (Fans: {num_fans})")

last_speed = -1
try:
    while True:
        temp = nvmlDeviceGetTemperature(handle, NVML_TEMPERATURE_GPU)
        target_speed = calc_fan_speed(temp)
        if abs(target_speed - last_speed) >= 2:
            for fan_idx in range(num_fans):
                nvmlDeviceSetFanSpeed_v2(handle, fan_idx, target_speed)
            last_speed = target_speed
        time.sleep(3)
finally:
    cleanup()

