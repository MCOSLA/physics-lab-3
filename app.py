#Окно pygame: главный цикл с аккумулятором времени, переключение сцен и режимов.
#Интерфейс
import csv
import os
import time
from collections import deque

import pygame

import tools
from physics_core import STATIC, NORMAL, FAST
from scenes import SCENE_NAMES, load_config

W, H = 1000, 600            # арена = размеры сцены, менять нельзя
PANEL = 172                 # высота верхней панели
SCREEN_W, SCREEN_H = W, H + PANEL
MODES = tools.MODE_NAMES
MODE_TITLES = ["Discrete (обычный шаг)", "CCD (Swept AABB)", "MultiRate (60 Гц обычные + 240 Гц быстрые)"]
WINDOW = 0.5                # длина окна статистики (реальные секунды)
TRAIL_LEN = 60

# палитра
C_BG = (18, 20, 26)
C_PANEL = (24, 28, 38)
C_GRID = (30, 35, 46)
C_FRAME = (96, 110, 135)
C_TEXT = (225, 228, 235)
C_DIM = (140, 148, 165)
C_GREEN = (70, 215, 150)
C_RED = (240, 85, 100)
C_YELLOW = (250, 205, 90)
C_CYAN = (70, 195, 235)
C_ORANGE = (255, 170, 50)
C_STATIC = (96, 108, 130)
C_WALL = (235, 80, 95)


class App:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H))
        pygame.display.set_caption("Mechanics Lab")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas,couriernew,dejavusansmono", 16)
        self.font_b = pygame.font.SysFont("consolas,couriernew,dejavusansmono", 17, bold=True)
        self.glow = pygame.Surface((30, 30), pygame.SRCALPHA)
        pygame.draw.circle(self.glow, (255, 170, 50, 70), (15, 15), 14)
        pygame.draw.circle(self.glow, (255, 190, 90, 110), (15, 15), 8)
        try:
            self.cfg = load_config()
            self.message = "config.ini загружен"
        except Exception as ex:
            from physics_core import Config
            self.cfg = Config()
            self.message = f"config.ini не загружен ({ex}); значения по умолчанию"
        self.scene, self.mode = 0, 0
        self.paused = True
        self.recording = None
        self.shown = dict(ms_step=0.0, ms_frame=0.0, fast_frame=0.0, events=0, limits=0, lost=0.0)
        self.rebuild()

    # ------------------------------------------------------------------ состояние
    def rebuild(self):
        self.world = tools.make_world(self.scene, self.mode, self.cfg)
        self.acc = 0.0
        self.trails = {id(b): deque(maxlen=TRAIL_LEN) for b in self.world.bodies if b.group == FAST}
        self.reset_window()

    def reset_window(self):
        self.win = dict(t=0.0, frames=0, steps=0, ms=0.0, sub=0, ev=0, lim=0, lost=0.0)

    # ------------------------------------------------------------------ физика
    def do_step(self):
        st = self.world.stats
        before = (st.substeps, st.ccd_events, st.ccd_limit_hits, st.lost_time)
        t0 = time.perf_counter()
        self.world.step()
        ms = (time.perf_counter() - t0) * 1000.0     # измеряется ТОЛЬКО физика
        w = self.win
        w["steps"] += 1
        w["ms"] += ms
        w["sub"] += st.substeps - before[0]
        w["ev"] += st.ccd_events - before[1]
        w["lim"] += st.ccd_limit_hits - before[2]
        w["lost"] += st.lost_time - before[3]
        for b in self.world.bodies:                  # след быстрых тел: по точке на физический шаг
            if b.group == FAST:
                self.trails[id(b)].append((b.x, b.y))

    def update(self, dt):
        if self.paused:
            return
        self.acc += min(dt, 0.1)                     # защита от "спирали смерти"
        step = 1.0 / self.cfg.physics_hz
        while self.acc >= step:                      # аккумулятор времени
            self.do_step()
            self.acc -= step
        w = self.win
        w["frames"] += 1
        w["t"] += dt
        if w["t"] >= WINDOW:
            self.finish_window()

    def finish_window(self):
        w = self.win
        if w["frames"]:
            self.shown = dict(
                ms_step=w["ms"] / w["steps"] if w["steps"] else 0.0,
                ms_frame=w["ms"] / w["frames"],
                fast_frame=w["sub"] / w["frames"],
                events=w["ev"], limits=w["lim"], lost=w["lost"] * 1000.0)
            if self.recording is not None:
                self.recording.append([SCENE_NAMES[self.scene], MODES[self.mode], w["frames"],
                                       w["steps"], f"{w['ms']:.6f}", w["sub"], w["ev"], w["lim"],
                                       f"{w['lost']:.6f}"])
        self.reset_window()

    # ------------------------------------------------------------------ ввод
    def on_key(self, key):
        scene_keys = {pygame.K_F1: 0, pygame.K_F2: 1, pygame.K_F3: 2, pygame.K_F4: 3}
        mode_keys = {pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2}
        if key in scene_keys:
            self.scene = scene_keys[key]
            self.rebuild()
        elif key in mode_keys:
            self.mode = mode_keys[key]
            self.rebuild()
        elif key == pygame.K_SPACE:
            self.paused = not self.paused
        elif key == pygame.K_n and self.paused:
            self.do_step()
        elif key == pygame.K_r:
            self.rebuild()
        elif key == pygame.K_F5:
            try:
                self.cfg = load_config()
                self.message = "config.ini перечитан"
                self.rebuild()
            except Exception as ex:
                self.message = f"Ошибка config.ini: {ex} (оставлены прежние настройки)"
        elif key == pygame.K_F6:
            self.blocking(lambda: tools.check_determinism(self.cfg), "Проверка повторяемости... (см. консоль)")
        elif key == pygame.K_F7:
            self.blocking(lambda: tools.benchmark(self.cfg), "Бенчмарк... (см. консоль)")
        elif key == pygame.K_F9:
            self.blocking(lambda: tools.hz_experiment(self.cfg), "Эксперимент 60/240 Гц... (см. консоль)")
        elif key == pygame.K_F8:
            self.toggle_recording()

    def blocking(self, fn, text):
        self.screen.fill(C_BG)
        self.screen.blit(self.font_b.render(text, True, C_YELLOW), (20, 20))
        pygame.display.flip()
        fn()
        self.message = "Готово: результаты в консоли и в папке results/"
        self.clock.tick()
        self.acc = 0.0

    def toggle_recording(self):
        if self.recording is None:
            self.rebuild()
            self.recording = []
            self.paused = False
            self.message = "Запись ms/frame начата (F8 - остановить)"
            return
        rows, self.recording = self.recording, None
        os.makedirs("results", exist_ok=True)
        path = os.path.join("results", f"frames_{SCENE_NAMES[self.scene]}_{MODES[self.mode]}_{int(time.time())}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["scene", "mode", "frames", "steps", "physics_ms", "fast_substeps",
                         "ccd_events", "limit_hits", "lost_time_s"])
            wr.writerows(rows)
        frames = sum(r[2] for r in rows)
        steps = sum(r[3] for r in rows)
        ms = sum(float(r[4]) for r in rows)
        sub = sum(r[5] for r in rows)
        if frames and steps:
            print(f"\n[{SCENE_NAMES[self.scene]} / {MODES[self.mode]}] кадров={frames} шагов={steps} "
                  f"физика={ms:.4f} мс | {ms / frames:.5f} мс/кадр | {ms / steps:.5f} мс/шаг | "
                  f"быстрых подшагов на кадр={sub / frames:.3f} | CSV: {path}")
        self.message = f"Запись сохранена: {path}"

    # ------------------------------------------------------------------ отрисовка
    def tunnel_status(self):
        b = self.world.bodies
        if self.scene == 0:                          # Wall: [стена, снаряд]
            wall, p = b[0], b[1]
            if p.vx < 0:
                return "Туннелирование стенки: НЕТ (корректный отскок)", C_GREEN
            if p.x - p.hx > wall.x + wall.hx:
                return "Туннелирование стенки: ДА (снаряд пролетел насквозь)", C_RED
            return "Снаряд ещё не достиг стенки (SPACE - пуск, N - один шаг)", C_DIM
        if self.scene == 1:                          # MultipleBounces: [стена, стена, снаряд]
            w1, w2, p = b[0], b[1], b[2]
            if p.x + p.hx < w1.x - w1.hx or p.x - p.hx > w2.x + w2.hx:
                return "Туннелирование стенок: ДА (снаряд вылетел из зазора)", C_RED
            return "Снаряд между стенами: туннелирования НЕТ", C_GREEN
        return "Туннелирование проверяется в сценах F1 и F2", C_DIM

    def put(self, x, y, segments):
        """Рисует цепочку цветных кусков текста в одну строку."""
        for text, color, bold in segments:
            surf = (self.font_b if bold else self.font).render(text, True, color)
            self.screen.blit(surf, (x, y))
            x += surf.get_width()

    def draw_panel(self):
        pygame.draw.rect(self.screen, C_PANEL, (0, 0, SCREEN_W, PANEL))
        pygame.draw.line(self.screen, C_FRAME, (0, PANEL - 1), (SCREEN_W, PANEL - 1), 2)
        c, s = self.cfg, self.shown
        state = "[ПАУЗА]" if self.paused else "[ИДЁТ СИМУЛЯЦИЯ]"
        y = 8
        self.put(14, y, [("Mechanics Lab", C_YELLOW, True), ("  |  ", C_DIM, False),
                         (f"Сцена F{self.scene + 1}: {SCENE_NAMES[self.scene]}", C_CYAN, True), ("  |  ", C_DIM, False),
                         (f"Режим {self.mode + 1}: {MODE_TITLES[self.mode]}", C_GREEN, True),
                         (" " + state, C_ORANGE, True)])
        if self.recording is not None:
            self.put(SCREEN_W - 90, y + 24, [("● REC", C_RED, True)])
        y += 26
        self.put(14, y, [("Физика: ", C_DIM, False), (f"{s['ms_frame']:.3f} ms/frame", C_TEXT, True),
                         ("  |  ", C_DIM, False), (f"{s['ms_step']:.3f} ms/step", C_TEXT, False),
                         ("  |  Подшагов 240 Гц на кадр: ", C_DIM, False), (f"{s['fast_frame']:.2f}", C_ORANGE, True)])
        y += 24
        self.put(14, y, [("Частоты: ", C_DIM, False), (f"{c.physics_hz:g} / {c.fast_hz:g} Гц", C_TEXT, True),
                         ("  |  Упругость e: ", C_DIM, False), (f"{c.restitution:g}", C_TEXT, True),
                         ("  |  CCD: событий ", C_DIM, False), (f"{s['events']}", C_TEXT, False),
                         (", лимит ", C_DIM, False), (f"{s['limits']}", C_TEXT, False),
                         (", потеряно ", C_DIM, False), (f"{s['lost']:.2f} ms", C_TEXT, False)])
        y += 24
        n_static = sum(1 for b in self.world.bodies if b.group == STATIC)
        n_norm = sum(1 for b in self.world.bodies if b.group == NORMAL)
        n_fast = sum(1 for b in self.world.bodies if b.group == FAST)
        text, color = self.tunnel_status()
        self.put(14, y, [(text, color, True)])
        self.put(SCREEN_W - 330, y, [("статичных=", C_DIM, False), (f"{n_static}", C_TEXT, True),
                                     (" | обычных=", C_DIM, False), (f"{n_norm}", C_TEXT, True),
                                     (" | быстрых=", C_DIM, False), (f"{n_fast}", C_ORANGE, True)])
        y += 28
        keys1 = [("[F1-F4]", "Сцена"), ("[1-3]", "Режим"), ("[Space]", "Пауза"), ("[N]", "1 шаг"), ("[R]", "Сброс")]
        keys2 = [("[F5]", "config.ini"), ("[F6]", "Повторяемость"), ("[F7]", "Бенчмарк"),
                 ("[F8]", "Запись ms/frame"), ("[F9]", "60/240 Гц"), ("[Esc]", "Выход")]
        for row, keys in enumerate((keys1, keys2)):
            segs = []
            for k, name in keys:
                segs += [(k, C_YELLOW, True), (" " + name + "   ", C_DIM, False)]
            self.put(14, y + row * 22, segs)
        msg = self.message if len(self.message) < 70 else self.message[:67] + "..."
        surf = self.font.render(msg, True, C_DIM)
        self.screen.blit(surf, (SCREEN_W - 14 - surf.get_width(), PANEL - 6 - surf.get_height()))

    def draw_arena(self):
        pygame.draw.rect(self.screen, C_BG, (0, PANEL, W, H))
        for gx in range(0, W + 1, 50):
            pygame.draw.line(self.screen, C_GRID, (gx, PANEL), (gx, PANEL + H))
        for gy in range(0, H + 1, 50):
            pygame.draw.line(self.screen, C_GRID, (0, PANEL + gy), (W, PANEL + gy))
        for b in self.world.bodies:
            if b.group == FAST:                      # след быстрого тела
                pts = [(x, y + PANEL) for x, y in self.trails[id(b)]]
                if len(pts) > 1:
                    pygame.draw.lines(self.screen, (150, 110, 50), False, pts, 1)
                for px, py in pts:
                    pygame.draw.circle(self.screen, C_ORANGE, (round(px), round(py)), 2)
        for b in self.world.bodies:
            w_px, h_px = max(1, round(2 * b.hx)), max(1, round(2 * b.hy))
            rect = pygame.Rect(round(b.x - b.hx), round(b.y - b.hy) + PANEL, w_px, h_px)
            if b.group == STATIC:
                thin = min(w_px, h_px) <= 12
                fill = C_WALL if thin else C_STATIC
                pygame.draw.rect(self.screen, fill, rect)
                pygame.draw.rect(self.screen, (235, 240, 250), rect, 1)
            elif b.group == NORMAL:
                pygame.draw.rect(self.screen, C_CYAN, rect, border_radius=3)
                pygame.draw.rect(self.screen, (225, 245, 255), rect, 1, border_radius=3)
            else:
                self.screen.blit(self.glow, (round(b.x) - 15, round(b.y) + PANEL - 15))
                pygame.draw.rect(self.screen, C_ORANGE, rect)
                pygame.draw.rect(self.screen, (255, 240, 200), rect, 1)
        pygame.draw.rect(self.screen, C_FRAME, (0, PANEL, W, H), 2)

    def draw(self):
        self.screen.fill(C_BG)
        self.draw_arena()
        self.draw_panel()

    def run(self):
        print("Mechanics Lab запущена. Управление: F1-F4 сцена, 1/2/3 режим, SPACE пауза, N шаг, R сброс, "
              "F5 config, F6 повторяемость, F7 бенчмарк, F8 запись, F9 эксперимент 60/240 Гц, ESC выход")
        running = True
        while running:
            dt = self.clock.tick(144) / 1000.0
            for e in pygame.event.get():
                if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    running = False
                elif e.type == pygame.KEYDOWN:
                    self.on_key(e.key)
            self.update(dt)
            self.draw()
            pygame.display.flip()
        pygame.quit()