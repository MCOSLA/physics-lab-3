#Физическое ядро
from __future__ import annotations

from dataclasses import dataclass

STATIC, NORMAL, FAST = 0, 1, 2          # группы тел
DISCRETE, CCD, MULTIRATE = 0, 1, 2      # режимы симуляции


@dataclass  #автоматически генерирует шаблонный код для классов хранения данных
class Config:                       #настройки по умолчанию
    physics_hz: float = 60.0             # основная частота
    fast_hz: float = 240.0               # частота быстрых тел
    gravity: float = 980.0               # гравитация, ускорение = px/с^2
    restitution: float = 1.0             # коэффициент восстановления e (1 - упругий удар)
    solver_iterations: int = 12          # итерации решателя для обычных контактов
    ccd_iterations: int = 48             # итерации решателя внутри CCD-события
    max_ccd_events: int = 64             # лимит CCD-событий за один основной шаг
    penetration_slop: float = 0.01       # допустимое проникновение, px
    position_correction: float = 0.8     # доля проникновения, исправляемая за итерацию
    restitution_threshold: float = 60.0  # ниже этой скорости сближения отскока нет


@dataclass
class Body: #поле тела
    x: float             #центр
    y: float
    vx: float            #скорость
    vy: float
    hx: float            # половина ширины и высоты
    hy: float
    inv_mass: float      #обратная масса 1/m; у неподвижных тел 0 (удобнее бесконечности)
    group: int #группа тела (статик, нормал, фаст)

    def state(self): #кортеж для проверки повторяемости
        return (self.x, self.y, self.vx, self.vy)


@dataclass
class Stats: #счетчики
    steps: int = 0          #шаги
    substeps: int = 0       # быстрые подшаги
    ccd_events: int = 0
    ccd_limit_hits: int = 0
    lost_time: float = 0.0   # время, оставшееся при достижении лимита CCD (потеряно)

    def as_tuple(self): #кортеж для сравнения двух запусков
        return (self.steps, self.substeps, self.ccd_events, self.ccd_limit_hits, self.lost_time)


# Столкновения
def overlap(a: Body, b: Body):
    dx = a.hx + b.hx - abs(a.x - b.x)
    if dx <= 0.0:
        return None
    dy = a.hy + b.hy - abs(a.y - b.y)
    if dy <= 0.0:
        return None
    if dx < dy:
        return (1.0 if a.x >= b.x else -1.0, 0.0, dx)
    return (0.0, 1.0 if a.y >= b.y else -1.0, dy)


def resolve_velocity(a: Body, b: Body, nx, ny, cfg: Config):
    w = a.inv_mass + b.inv_mass
    if w == 0.0:
        return
    vn = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny
    if vn >= 0.0:                      # тела уже расходятся
        return
    e = cfg.restitution if -vn >= cfg.restitution_threshold else 0.0
    j = -(1.0 + e) * vn / w
    a.vx += j * nx * a.inv_mass
    a.vy += j * ny * a.inv_mass
    b.vx -= j * nx * b.inv_mass
    b.vy -= j * ny * b.inv_mass


def correct_position(a: Body, b: Body, nx, ny, depth, cfg: Config):
    w = a.inv_mass + b.inv_mass
    if w == 0.0:
        return
    k = max(depth - cfg.penetration_slop, 0.0) * cfg.position_correction / w
    a.x += nx * k * a.inv_mass
    a.y += ny * k * a.inv_mass
    b.x -= nx * k * b.inv_mass
    b.y -= ny * k * b.inv_mass


def contact(a: Body, b: Body, cfg: Config) -> bool:
    c = overlap(a, b)
    if c is None:
        return False
    nx, ny, d = c
    resolve_velocity(a, b, nx, ny, cfg)
    correct_position(a, b, nx, ny, d, cfg)
    return True


def solve_overlaps(bodies, cfg: Config, iterations: int):
    n = len(bodies)
    for _ in range(iterations):
        touched = False
        for i in range(n):
            a = bodies[i]
            for j in range(i + 1, n):
                b = bodies[j]
                if a.inv_mass == 0.0 and b.inv_mass == 0.0:
                    continue
                if contact(a, b, cfg):
                    touched = True
        if not touched:
            break


def sweep_aabb(a: Body, b: Body, dt: float):
    rx, ry = a.x - b.x, a.y - b.y
    ux, uy = a.vx - b.vx, a.vy - b.vy
    Hx, Hy = a.hx + b.hx, a.hy + b.hy
    if abs(rx) < Hx and abs(ry) < Hy:      # уже пересекаются - это дело решателя контактов
        return None
    # быстрый отсев: не успевают сблизиться за dt
    if abs(rx) - Hx > abs(ux) * dt or abs(ry) - Hy > abs(uy) * dt:
        return None
    INF = float("inf")
    if ux == 0.0:
        if abs(rx) >= Hx:
            return None
        in_x, out_x = -INF, INF
    else:
        t1, t2 = (-Hx - rx) / ux, (Hx - rx) / ux
        in_x, out_x = (t1, t2) if t1 < t2 else (t2, t1)
    if uy == 0.0:
        if abs(ry) >= Hy:
            return None
        in_y, out_y = -INF, INF
    else:
        t1, t2 = (-Hy - ry) / uy, (Hy - ry) / uy
        in_y, out_y = (t1, t2) if t1 < t2 else (t2, t1)
    t_in, t_out = max(in_x, in_y), min(out_x, out_y)
    if t_in > t_out or t_in < 0.0 or t_in > dt:
        return None
    if in_x > in_y:                        # нормаль - по оси, где вход произошёл позже
        return (t_in, 1.0 if rx > 0 else -1.0, 0.0)
    return (t_in, 0.0, 1.0 if ry > 0 else -1.0)


# Мир
class World:
    def __init__(self, bodies, cfg: Config, gravity_on: bool, mode: int = DISCRETE):
        self.bodies = bodies
        self.cfg = cfg
        self.g = cfg.gravity if gravity_on else 0.0
        self.mode = mode
        self.stats = Stats()

    @property
    def dt(self):
        return 1.0 / self.cfg.physics_hz

    def step(self):
        if self.mode == DISCRETE:
            self._step_discrete()
        elif self.mode == CCD:
            self._step_ccd()
        else:
            self._step_multirate()
        self.stats.steps += 1

    # Дискретный шаг
    def _step_discrete(self):
        dt, g = self.dt, self.g
        for b in self.bodies:
            if b.inv_mass > 0.0:
                b.vy += g * dt
                b.x += b.vx * dt
                b.y += b.vy * dt
        solve_overlaps(self.bodies, self.cfg, self.cfg.solver_iterations)

    # CCD
    def _earliest_contacts(self, remaining):
        found = []
        bodies = self.bodies
        n = len(bodies)
        for i in range(n):
            a = bodies[i]
            for j in range(i + 1, n):
                b = bodies[j]
                if a.inv_mass == 0.0 and b.inv_mass == 0.0:
                    continue
                r = sweep_aabb(a, b, remaining)
                if r is not None:
                    found.append((r[0], a, b, r[1], r[2]))
        if not found:
            return None
        t_min = min(f[0] for f in found)
        return t_min, [f for f in found if f[0] <= t_min + 1e-9]

    def _solve_ccd_contacts(self, contacts):
        cfg = self.cfg
        targets = []
        for _, a, b, nx, ny in contacts:
            vn = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny
            e = cfg.restitution if -vn >= cfg.restitution_threshold else 0.0
            targets.append(-e * vn if vn < 0 else vn)
        for _ in range(cfg.ccd_iterations):
            changed = False
            for (_, a, b, nx, ny), target in zip(contacts, targets):
                w = a.inv_mass + b.inv_mass
                if w == 0.0:
                    continue
                vn = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny
                if vn < target - 1e-9:
                    j = (target - vn) / w
                    a.vx += j * nx * a.inv_mass
                    a.vy += j * ny * a.inv_mass
                    b.vx -= j * nx * b.inv_mass
                    b.vy -= j * ny * b.inv_mass
                    changed = True
            if not changed:
                break

    def _step_ccd(self):
        cfg, dt, g = self.cfg, self.dt, self.g
        dyn = [b for b in self.bodies if b.inv_mass > 0.0]
        for b in dyn:                       # гравитация - один раз за основной шаг
            b.vy += g * dt
        remaining, events = dt, 0
        while remaining > 1e-12:
            hit = self._earliest_contacts(remaining)
            if hit is None:
                break
            if events >= cfg.max_ccd_events:       # лимит: остаток считаем без CCD
                self.stats.ccd_limit_hits += 1
                self.stats.lost_time += remaining
                break
            t, contacts = hit
            for b in dyn:                   # переместить все тела к моменту контакта
                b.x += b.vx * t
                b.y += b.vy * t
            self._solve_ccd_contacts(contacts)
            remaining -= t
            events += 1
        for b in dyn:                       # доиграть остаток шага
            b.x += b.vx * remaining
            b.y += b.vy * remaining
        self.stats.ccd_events += events
        solve_overlaps(self.bodies, cfg, cfg.solver_iterations)

    # MultiRate
    def _step_multirate(self):
        cfg, dt, g = self.cfg, self.dt, self.g
        n = int(round(cfg.fast_hz / cfg.physics_hz))     # N = 240/60 = 4
        sub = dt / n
        statics = [b for b in self.bodies if b.group == STATIC]
        normals = [b for b in self.bodies if b.group == NORMAL]
        fasts = [b for b in self.bodies if b.group == FAST]

        for b in normals:                   # гравитация обычных - за основной шаг
            b.vy += g * dt
        anchors = [[b.x, b.y, b.vx, b.vy] for b in normals]   # опорные состояния
        times = [0.0] * len(normals)                            # время опорных состояний

        for s in range(1, n + 1):
            t = s * sub
            for f in fasts:
                f.vy += g * sub
                f.x += f.vx * sub
                f.y += f.vy * sub
            for fi, f in enumerate(fasts):
                for st in statics:                       # быстрое - статика
                    contact(f, st, cfg)
                for f2 in fasts[fi + 1:]:                # быстрое - быстрое
                    contact(f, f2, cfg)
                for k, nb in enumerate(normals):         # быстрое - обычное (по прогнозу)
                    ax, ay, avx, avy = anchors[k]
                    d = t - times[k]
                    pred = Body(ax + avx * d, ay + avy * d, avx, avy,
                                nb.hx, nb.hy, nb.inv_mass, NORMAL)
                    c = overlap(f, pred)
                    if c is None:
                        continue
                    nx, ny, depth = c
                    resolve_velocity(f, pred, nx, ny, cfg)
                    correct_position(f, pred, nx, ny, depth, cfg)
                    anchors[k] = [pred.x, pred.y, pred.vx, pred.vy]   # новое опорное состояние
                    times[k] = t
        self.stats.substeps += n if fasts else 0

        for k, nb in enumerate(normals):    # довести обычные тела до конца основного шага
            ax, ay, avx, avy = anchors[k]
            rest = dt - times[k]
            nb.x, nb.y = ax + avx * rest, ay + avy * rest
            nb.vx, nb.vy = avx, avy
        solve_overlaps(self.bodies, cfg, cfg.solver_iterations)
