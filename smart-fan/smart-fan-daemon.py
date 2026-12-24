#!/usr/bin/env python3
"""
ROCK 5B Smart Multi-Sensor (SoC + NVMe) Smooth PWM Fan Controller.

Features:
- 1 Hz zero-fork pure-Python loop (< 0.1% CPU overhead)
- Dual-domain thermal fusion: reads all RK3588 SoC thermal_zones (CPU/GPU/NPU)
  AND NVMe SSD hwmon sensors (Composite / Controller / NAND), applying a
  configurable proactive offset (+6 C default) so heavy disk I/O actively cools
  DRAM-less NVMe controllers even when CPU is idle.
- Derivative feed-forward pre-boost (dT/dt): anticipates sudden load spikes
  before heat saturates the heatsink.
- Cubic Hermite smoothstep interpolation (1% PWM resolution, zero staircase jumps)
  with asymmetric exponential smoothing (fast attack, gentle decay).
- 4-step anti-inrush soft-start spin-up (prevents 5V USB-C VBUS droop while
  reliably overcoming fan rotor static friction).
- Automatic fail-safe exit hook restoring kernel hardware thermal governor (pwm1_enable=2).
"""
import atexit
import glob
import json
import os
import signal
import sys
import time
from collections import deque
from pathlib import Path

CONFIG_PATH = Path(os.environ.get("SMART_FAN_CONFIG", "/etc/smart-fan.json"))
OVERRIDE_PATH = Path(os.environ.get("PWM_FAN_OVERRIDE", "/tmp/pwm-fan-override.json"))
STATUS_PATH = Path("/run/smart-fan-status.json")
C2C_FLAG_PATH = Path("/run/rock5b-5v-c2c-mode")


def read_text(p):
    try:
        return Path(p).read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def find_pwmfan_hwmon():
    for _ in range(20):
        for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
            name = read_text(f"{h}/name")
            if name in ("pwmfan", "pwm-fan", "pwm_fan") and os.path.exists(f"{h}/pwm1"):
                return Path(h)
        time.sleep(0.5)
    return None


def read_all_temperatures():
    soc_temps = {}
    for tz in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        raw = read_text(f"{tz}/temp")
        if not raw:
            continue
        try:
            val = float(raw)
            if val > 200.0:
                val /= 1000.0
            if -20.0 < val < 130.0:
                tname = read_text(f"{tz}/type") or os.path.basename(tz)
                soc_temps[tname] = round(val, 1)
        except ValueError:
            continue

    nvme_temps = {}
    for hw in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        name = read_text(f"{hw}/name")
        if not name.startswith("nvme"):
            continue
        for tf in sorted(glob.glob(f"{hw}/temp*_input")):
            raw = read_text(tf)
            if not raw:
                continue
            try:
                val = float(raw) / 1000.0
                if -20.0 < val < 130.0:
                    lbl_file = tf.replace("_input", "_label")
                    lbl = read_text(lbl_file) or os.path.basename(tf).replace("_input", "")
                    nvme_temps[f"nvme:{lbl}"] = round(val, 1)
            except ValueError:
                continue

    return soc_temps, nvme_temps


def interp_curve(temp_c, curve):
    if temp_c <= curve[0][0]:
        return float(curve[0][1])
    if temp_c >= curve[-1][0]:
        return float(curve[-1][1])
    for i in range(len(curve) - 1):
        t0, d0 = curve[i]
        t1, d1 = curve[i + 1]
        if t0 <= temp_c <= t1:
            u = (temp_c - t0) / max(1e-6, (t1 - t0))
            s = u * u * (3.0 - 2.0 * u)
            return float(d0 + s * (d1 - d0))
    return float(curve[-1][1])


def check_manual_override():
    if not OVERRIDE_PATH.exists():
        return None
    try:
        data = json.loads(OVERRIDE_PATH.read_text(encoding="utf-8"))
        mode = str(data.get("mode") or "manual")
        duty = float(data.get("duty_percent", 0))
        until = float(data.get("until_epoch", 0))
        now = time.time()
        if mode != "manual" or until <= now:
            OVERRIDE_PATH.unlink(missing_ok=True)
            return None
        return max(0.0, min(100.0, duty)), int(until - now)
    except Exception:
        return None


def main():
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    hwmon = find_pwmfan_hwmon()
    if not hwmon:
        print("[smart-fan] ERROR: pwmfan hwmon device not found", file=sys.stderr)
        sys.exit(1)

    pwm_file = hwmon / "pwm1"
    enable_file = hwmon / "pwm1_enable"

    def restore_kernel_control(*_args):
        try:
            if enable_file.exists():
                enable_file.write_text("2\n", encoding="utf-8")
        except Exception:
            pass

    atexit.register(restore_kernel_control)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))

    if enable_file.exists():
        try:
            enable_file.write_text("1\n", encoding="utf-8")
        except Exception as e:
            print(f"[smart-fan] WARN: could not write pwm1_enable: {e}", file=sys.stderr)

    poll = float(cfg.get("poll_interval_sec", 1.0))
    nvme_offset = float(cfg.get("nvme_temp_offset_c", 6.0))
    stop_below = float(cfg.get("stop_below_c", 29.0))
    wake_above = float(cfg.get("wake_above_c", 32.0))
    alpha_up = float(cfg.get("alpha_up", 0.50))
    alpha_down = float(cfg.get("alpha_down", 0.08))
    max_up = float(cfg.get("max_step_up_pct", 20.0))
    max_down = float(cfg.get("max_step_down_pct", 2.5))
    peak_hold = float(cfg.get("peak_hold_sec", 4.0))
    d_thresh = float(cfg.get("derivative_threshold_c_per_s", 0.8))
    d_gain = float(cfg.get("derivative_gain_c", 2.5))
    d_max = float(cfg.get("derivative_max_lead_c", 10.0))
    c2c_cap = float(cfg.get("c2c_5v_max_duty_pct", 65.0))
    curve = sorted(cfg["curve"], key=lambda x: x[0])

    history = deque(maxlen=4)
    current_duty = 30.0
    is_stopped = False
    last_peak_time = 0.0
    last_pwm_written = -1

    while True:
        t_loop = time.monotonic()
        soc_temps, nvme_temps = read_all_temperatures()
        soc_max = max(soc_temps.values()) if soc_temps else 45.0
        nvme_max = max(nvme_temps.values()) if nvme_temps else 0.0
        nvme_eq = (nvme_max + nvme_offset) if nvme_temps else 0.0
        raw_eff = max(soc_max, nvme_eq)

        now_ts = time.time()
        history.append((now_ts, raw_eff))
        if len(history) >= 2 and (history[-1][0] - history[0][0]) > 0.5:
            dt_rate = (history[-1][1] - history[0][1]) / (history[-1][0] - history[0][0])
        else:
            dt_rate = 0.0

        lead_c = 0.0
        if dt_rate > d_thresh:
            lead_c = min(d_max, (dt_rate - d_thresh) * d_gain + d_thresh * d_gain * 0.5)

        eff_c = raw_eff + lead_c
        ovr = check_manual_override()

        if ovr is not None:
            mode = "manual"
            target_duty, ovr_rem = ovr
            current_duty = target_duty
            is_stopped = (current_duty <= 0.5)
        else:
            mode = "auto"
            ovr_rem = 0
            if is_stopped:
                if eff_c >= wake_above:
                    is_stopped = False
                else:
                    target_duty = 0.0
                    current_duty = 0.0
            if not is_stopped:
                if eff_c <= stop_below:
                    is_stopped = True
                    target_duty = 0.0
                    current_duty = 0.0
                else:
                    target_duty = interp_curve(eff_c, curve)
                    if target_duty >= current_duty:
                        delta = min(max_up, (target_duty - current_duty) * alpha_up + 0.4)
                        current_duty = min(target_duty, current_duty + delta)
                        last_peak_time = t_loop
                    else:
                        if (t_loop - last_peak_time) >= peak_hold:
                            delta = min(max_down, (current_duty - target_duty) * alpha_down + 0.15)
                            current_duty = max(target_duty, current_duty - delta)

        max_cap = c2c_cap if (C2C_FLAG_PATH.exists() and mode == "auto") else 100.0
        capped_duty = max(0.0, min(max_cap, current_duty))
        pwm_val = int(round(capped_duty * 255.0 / 100.0))

        # 4-step soft-ramp anti-inrush spin-up
        if last_pwm_written <= 0 and pwm_val > 0:
            for step_pct in (15, 25, 35, 42):
                sp = int(round(step_pct * 255.0 / 100.0))
                try:
                    pwm_file.write_text(f"{sp}\n", encoding="utf-8")
                    time.sleep(0.15)
                except Exception:
                    pass

        if pwm_val != last_pwm_written:
            try:
                pwm_file.write_text(f"{pwm_val}\n", encoding="utf-8")
                last_pwm_written = pwm_val
            except Exception as e:
                print(f"[smart-fan] ERROR writing pwm1: {e}", file=sys.stderr)

        status = {
            "timestamp": int(now_ts),
            "mode": mode,
            "override_remain_sec": ovr_rem,
            "duty_pct": round(capped_duty, 1),
            "target_duty_pct": round(target_duty, 1),
            "pwm": pwm_val,
            "soc_max_c": round(soc_max, 1),
            "nvme_max_c": round(nvme_max, 1),
            "nvme_equiv_c": round(nvme_eq, 1),
            "dt_c_per_s": round(dt_rate, 2),
            "lead_boost_c": round(lead_c, 1),
            "effective_c": round(eff_c, 1),
            "soc_sensors": soc_temps,
            "nvme_sensors": nvme_temps,
        }
        try:
            tmp = STATUS_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
            tmp.replace(STATUS_PATH)
        except Exception:
            pass

        elapsed = time.monotonic() - t_loop
        time.sleep(max(0.1, poll - elapsed))


if __name__ == "__main__":
    main()
