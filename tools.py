#Проверки без графики
import csv
import math
import os
import time
from dataclasses import replace

from physics_core import World, DISCRETE, CCD, MULTIRATE
from scenes import make_scene, SCENE_NAMES

MODE_NAMES = ["Discrete", "CCD", "MultiRate"]


def make_world(scene, mode, cfg):
    bodies, gravity_on = make_scene(scene)
    return World(bodies, cfg, gravity_on, mode)


def _snapshot(world):
    return tuple(b.state() for b in world.bodies) + (world.stats.as_tuple(),)


def _finite(snap):
    for item in snap[:-1]:
        if not all(math.isfinite(v) for v in item):
            return False
    return True

#проверки одинаковости
def check_determinism(cfg, steps=600, out_dir="results"):
    print(f"\n=== Проверка повторяемости, {steps} шагов ({steps / cfg.physics_hz:g} с) ===")
    table = {}
    for sc in range(4):
        for mode in range(3):
            w1, w2 = make_world(sc, mode, cfg), make_world(sc, mode, cfg)
            saved = []
            for _ in range(steps):
                w1.step()
                saved.append(_snapshot(w1))
            ok = True
            for i in range(steps):
                w2.step()
                snap = _snapshot(w2)
                if snap != saved[i] or not _finite(snap):
                    ok = False
                    break
            table[(sc, mode)] = ok
            print(f"scene={SCENE_NAMES[sc]:<16} mode={MODE_NAMES[mode]:<10} "
                  f"{'PASS' if ok else 'FAIL'}  (лимит CCD: {w1.stats.ccd_limit_hits})")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "determinism.txt"), "w", encoding="utf-8") as f:
        for (sc, mode), ok in table.items():
            f.write(f"{SCENE_NAMES[sc]};{MODE_NAMES[mode]};{'PASS' if ok else 'FAIL'}\n")
    return table


def benchmark(cfg, out_dir="results", repeats=5, steps=600):
    os.makedirs(out_dir, exist_ok=True)
    stamp = int(time.time())
    path = os.path.join(out_dir, f"benchmark_{stamp}.csv")
    summary = {}
    warm = int(cfg.physics_hz)
    print(f"\n=== Бенчмарк шага физики ({repeats} x {steps} шагов) ===")
    with open(path, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["scene", "mode", "repeat", "steps", "total_ms", "mean_ms", "min_ms",
                     "max_ms", "ccd_events", "limit_hits", "lost_time_s"])
        for sc in range(4):
            for mode in range(3):
                w = make_world(sc, mode, cfg)
                for _ in range(warm):
                    w.step()
                means = []
                for r in range(repeats):
                    w = make_world(sc, mode, cfg)
                    times = []
                    for _ in range(steps):
                        t0 = time.perf_counter()
                        w.step()
                        times.append((time.perf_counter() - t0) * 1000.0)
                    total = sum(times)
                    means.append(total / steps)
                    wr.writerow([SCENE_NAMES[sc], MODE_NAMES[mode], r, steps, f"{total:.6f}",
                                 f"{total / steps:.8f}", f"{min(times):.8f}", f"{max(times):.8f}",
                                 w.stats.ccd_events, w.stats.ccd_limit_hits, w.stats.lost_time])
                summary[(sc, mode)] = sum(means) / repeats
    with open(os.path.join(out_dir, f"benchmark_{stamp}_settings.txt"), "w", encoding="utf-8") as f:
        f.write(repr(cfg))
    print(f"{'Сцена':<17}" + "".join(f"{m + ', мс':>16}" for m in MODE_NAMES))
    for sc in range(4):
        print(f"{SCENE_NAMES[sc]:<17}" + "".join(f"{summary[(sc, m)]:>16.5f}" for m in range(3)))
    print("CSV:", path)
    return summary

#минимальный эксперимент
def hz_experiment(cfg, repeats=100):
    print("\n=== Эксперимент: снаряд 2000 px/с, стена 10 px (сцена Wall), 1 с модельного времени ===")
    print(f"{'Вариант':<18}{'результат':<16}{'шагов/с':>9}{'мс на 1 с симуляции':>22}{'мс/шаг':>12}")
    for label, mode, hz in [("Discrete 60 Гц", DISCRETE, 60), ("Discrete 240 Гц", DISCRETE, 240),
                            ("CCD 60 Гц", CCD, 60)]:
        c = replace(cfg, physics_hz=hz)
        w = make_world(0, mode, c)
        bounced = False
        for _ in range(hz):
            w.step()
            if w.bodies[1].vx < 0:
                bounced = True
        result = "ОТРАЗИЛСЯ" if bounced else "ТУННЕЛИРОВАЛ"
        t0 = time.perf_counter()
        for _ in range(repeats):
            w = make_world(0, mode, c)
            for _ in range(hz):
                w.step()
        total = (time.perf_counter() - t0) * 1000.0 / repeats
        print(f"{label:<18}{result:<16}{hz:>9}{total:>22.4f}{total / hz:>12.6f}")
