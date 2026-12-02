#сцены и загрузка config.ini
import configparser

from physics_core import Body, Config, STATIC, NORMAL, FAST

SCENE_NAMES = ["Wall", "MultipleBounces", "Stack", "System"]


def _static(x, y, hx, hy):
    return Body(x, y, 0.0, 0.0, hx, hy, 0.0, STATIC)


def _dyn(x, y, vx, vy, half, group):
    mass = (2 * half) ** 2 / 400.0          # одинаковая плотность: обычное тело 20x20 имеет m = 1
    return Body(x, y, vx, vy, half, half, 1.0 / mass, group)


def make_scene(index):
    if index == 0:      # Wall: стена 10 px и снаряд 2000 px/с
        return [_static(640, 300, 5, 150),
                _dyn(620, 300, 2000, 0, 4, FAST)], False
    if index == 1:      # MultipleBounces: снаряд между двумя близкими стенами
        return [_static(470, 300, 5, 150),
                _static(530, 300, 5, 150),
                _dyn(500, 300, 2000, 0, 4, FAST)], False
    if index == 2:      # Stack: пять блоков на полу
        bodies = [_static(500, 580, 400, 10)]
        for i in range(5):
            bodies.append(_dyn(500, 549 - 42 * i, 0, 0, 20, NORMAL))
        return bodies, True
    if index == 3:      # System: 20 обычных, 2 быстрых, 5 препятствий (x2 размер), пол
        bodies = [_static(500, 580, 500, 10)]                      # пол
        for i in range(5):
            bodies.append(_static(300 + 100 * i, 550, 20, 20))     # препятствия 40x40
        for i in range(5):
            for row in range(4):                                   # обычные 20x20
                bodies.append(_dyn(300 + 100 * i, 500 - 50 * row, 0, 0, 10, NORMAL))
        bodies.append(_dyn(40, 395, 1800, 0, 4, FAST))             # быстрые 8x8
        bodies.append(_dyn(40, 345, 1500, 0, 4, FAST))
        return bodies, True
    raise ValueError("нет такой сцены")


def load_config(path="config.ini") -> Config:
    cp = configparser.ConfigParser()
    if not cp.read(path, encoding="utf-8"):
        raise FileNotFoundError(f"не найден {path}")
    d = Config()
    sec = cp["physics"] if cp.has_section("physics") else cp["DEFAULT"]
    cfg = Config(
        physics_hz=sec.getfloat("physics_hz", d.physics_hz),
        fast_hz=sec.getfloat("fast_hz", d.fast_hz),
        gravity=sec.getfloat("gravity", d.gravity),
        restitution=sec.getfloat("restitution", d.restitution),
        solver_iterations=sec.getint("solver_iterations", d.solver_iterations),
        ccd_iterations=sec.getint("ccd_iterations", d.ccd_iterations),
        max_ccd_events=sec.getint("max_ccd_events", d.max_ccd_events),
        penetration_slop=sec.getfloat("penetration_slop", d.penetration_slop),
        position_correction=sec.getfloat("position_correction", d.position_correction),
        restitution_threshold=sec.getfloat("restitution_threshold", d.restitution_threshold),
    )
    validate(cfg)
    return cfg


def validate(cfg: Config):
    if cfg.physics_hz <= 0:
        raise ValueError("physics_hz должен быть > 0")
    ratio = cfg.fast_hz / cfg.physics_hz
    if ratio < 1 or abs(ratio - round(ratio)) > 1e-6:
        raise ValueError("fast_hz / physics_hz должно быть целым числом >= 1")
    if not 0.0 <= cfg.restitution <= 1.0:
        raise ValueError("restitution должен быть в [0; 1]")
    if cfg.solver_iterations < 1 or cfg.ccd_iterations < 1 or cfg.max_ccd_events < 1:
        raise ValueError("числа итераций и событий должны быть >= 1")
    if not 0.0 < cfg.position_correction <= 1.0:
        raise ValueError("position_correction должен быть в (0; 1]")
