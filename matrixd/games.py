"""Games on the panel, played with the phone as the controller (web UI "Spielen").

Keys: up, down, left, right, a (Tetris: hard drop; after game over: play again).
A game ends by itself after IDLE_S without a key, and the panel goes back to normal.
"""

from __future__ import annotations

import random
import time
from collections import deque
from typing import Callable

from .keep import Keep

IDLE_S = 90.0  # no key for this long: the game closes
OVER_S = 30.0  # the game-over screen stays this long without a key
KEYS = {"up", "down", "left", "right", "a"}


class Snake:
    """Classic snake inside walls; it grows and speeds up with every fruit."""

    W, H = 32, 28
    DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

    def __init__(self, rnd: random.Random) -> None:
        self.rnd = rnd
        cx, cy = self.W // 2, self.H // 2
        self.body = deque([(cx - 2, cy), (cx - 1, cy), (cx, cy)])  # tail .. head
        self.dir = (1, 0)
        self.turns: deque = deque(maxlen=3)
        self.score = 0
        self.over = False
        self.speed = 7.0  # cells per second
        self._acc = 0.0
        self.fruit = self._free()
        self.bonus: tuple[int, int] | None = None
        self.bonus_left = 0.0
        self.eaten_at = -10.0
        self.t = 0.0

    def _free(self) -> tuple[int, int]:
        taken = set(self.body)
        while True:
            c = (self.rnd.randrange(self.W), self.rnd.randrange(self.H))
            if c not in taken:
                return c

    def key(self, k: str) -> None:
        if k in self.DIRS:
            self.turns.append(self.DIRS[k])

    def update(self, dt: float) -> None:
        if self.over:
            return
        self.t += dt
        if self.bonus:
            self.bonus_left -= dt
            if self.bonus_left <= 0:
                self.bonus = None
        self._acc += dt * self.speed
        while self._acc >= 1 and not self.over:
            self._acc -= 1
            self._step()

    def _step(self) -> None:
        while self.turns:
            d = self.turns.popleft()
            if d != (-self.dir[0], -self.dir[1]) and d != self.dir:
                self.dir = d
                break
        hx, hy = self.body[-1]
        head = (hx + self.dir[0], hy + self.dir[1])
        grow = head == self.fruit
        tail_moves = not grow and head != self.bonus
        body = list(self.body)[1:] if tail_moves else list(self.body)
        if not (0 <= head[0] < self.W and 0 <= head[1] < self.H) or head in body:
            self.over = True
            return
        self.body.append(head)
        if grow:
            self.score += 1
            self.speed = min(16.0, self.speed + 0.3)
            self.fruit = self._free()
            self.eaten_at = self.t
            if self.bonus is None and self.rnd.random() < 0.2:
                self.bonus, self.bonus_left = self._free(), 6.0
        elif head == self.bonus:
            self.score += 3
            self.bonus = None
            self.eaten_at = self.t
        else:
            self.body.popleft()


_SHAPES = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(1, 0), (2, 0), (1, 1), (2, 1)],
    "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}
COLORS = {"I": (40, 210, 230), "O": (240, 210, 40), "T": (170, 70, 230), "S": (60, 210, 80),
          "Z": (235, 60, 60), "J": (50, 100, 240), "L": (245, 140, 30)}
_LINE_POINTS = (0, 100, 300, 500, 800)


class Tetris:
    """Falling blocks on a 10 x 20 board: full rows clear, it gets faster every 10 rows."""

    W, H = 10, 20
    CLEAR_S = 0.3  # full rows flash this long before they go

    def __init__(self, rnd: random.Random) -> None:
        self.rnd = rnd
        self.board: list[list[str | None]] = [[None] * self.W for _ in range(self.H)]
        self.bag: list[str] = []
        self.next = self._draw_piece()
        self.score = 0
        self.lines = 0
        self.over = False
        self.clearing: list[int] = []
        self.clear_left = 0.0
        self._fall = 0.0
        self.piece = ""
        self.cells: list[tuple[int, int]] = []
        self.pos = (0, 0)
        self._spawn()

    @property
    def level(self) -> int:
        return self.lines // 10 + 1

    def _draw_piece(self) -> str:
        if not self.bag:
            self.bag = list(_SHAPES)
            self.rnd.shuffle(self.bag)
        return self.bag.pop()

    def _spawn(self) -> None:
        self.piece, self.next = self.next, self._draw_piece()
        self.cells = list(_SHAPES[self.piece])
        self.pos = (3, 0)
        if not self._fits(self.cells, self.pos):
            self.over = True

    def _fits(self, cells, pos) -> bool:
        for cx, cy in cells:
            x, y = cx + pos[0], cy + pos[1]
            if not (0 <= x < self.W and y < self.H) or (y >= 0 and self.board[y][x] is not None):
                return False
        return True

    def blocks(self) -> list[tuple[int, int]]:
        return [(cx + self.pos[0], cy + self.pos[1]) for cx, cy in self.cells]

    def ghost(self) -> list[tuple[int, int]]:
        x, y = self.pos
        while self._fits(self.cells, (x, y + 1)):
            y += 1
        return [(cx + x, cy + y) for cx, cy in self.cells]

    def _rotate(self) -> None:
        if self.piece == "O":
            return
        size = 4 if self.piece == "I" else 3
        turned = [(size - 1 - cy, cx) for cx, cy in self.cells]
        for kick in (0, -1, 1, -2, 2):
            pos = (self.pos[0] + kick, self.pos[1])
            if self._fits(turned, pos):
                self.cells, self.pos = turned, pos
                return

    def _move(self, dx: int, dy: int) -> bool:
        pos = (self.pos[0] + dx, self.pos[1] + dy)
        if self._fits(self.cells, pos):
            self.pos = pos
            return True
        return False

    def _lock(self) -> None:
        for x, y in self.blocks():
            if y < 0:
                self.over = True
                return
            self.board[y][x] = self.piece
        full = [y for y in range(self.H) if all(self.board[y])]
        if full:
            self.clearing, self.clear_left = full, self.CLEAR_S
            self.score += _LINE_POINTS[len(full)] * self.level
            self.cells = []
        else:
            self._spawn()

    def key(self, k: str) -> None:
        if self.over or self.clearing:
            return
        if k == "left":
            self._move(-1, 0)
        elif k == "right":
            self._move(1, 0)
        elif k == "up":
            self._rotate()
        elif k == "down":
            if self._move(0, 1):
                self.score += 1
                self._fall = 0.0
        elif k == "a":
            while self._move(0, 1):
                self.score += 2
            self._lock()

    def update(self, dt: float) -> None:
        if self.over:
            return
        if self.clearing:
            self.clear_left -= dt
            if self.clear_left <= 0:
                for y in self.clearing:
                    del self.board[y]
                    self.board.insert(0, [None] * self.W)
                self.lines += len(self.clearing)
                self.clearing = []
                self._spawn()
            return
        self._fall += dt
        interval = max(0.08, 0.8 * 0.85 ** (self.level - 1))
        while self._fall >= interval and not self.over and not self.clearing:
            self._fall -= interval
            if not self._move(0, 1):
                self._lock()


GAMES = {"snake": Snake, "tetris": Tetris}
NAMES = {"snake": "Snake", "tetris": "Tetris"}


class Arcade:
    """The game being played, its keys and the high scores (kept in fun.json)."""

    def __init__(self, keep: Keep, clock: Callable[[], float] = time.monotonic, seed: int | None = None) -> None:
        self.keep = keep
        self.clock = clock
        self.rnd = random.Random(seed)
        self.name: str | None = None
        self.game = None
        self.last_key = 0.0
        self._t: float | None = None
        self.new_high = False

    @property
    def high(self) -> dict:
        return self.keep.section("high")

    def start(self, name: str) -> bool:
        if name not in GAMES:
            return False
        self.name, self.game = name, GAMES[name](self.rnd)
        self.last_key = self.clock()
        self._t = None
        self.new_high = False
        return True

    def quit(self) -> None:
        self._record()
        self.name = self.game = None

    def key(self, k: str) -> None:
        if self.game is None or k not in KEYS:
            return
        self.last_key = self.clock()
        if self.game.over:
            if k == "a":
                self.start(self.name)
            return
        self.game.key(k)

    def playing(self, mono: float) -> bool:
        if self.game is None:
            return False
        limit = OVER_S if self.game.over else IDLE_S
        if mono - self.last_key > limit:
            self.quit()
            return False
        return True

    def update(self, mono: float) -> None:
        if self.game is None:
            return
        dt = 0.0 if self._t is None else min(0.25, mono - self._t)
        self._t = mono
        was_over = self.game.over
        self.game.update(dt)
        if self.game.over and not was_over:
            self._record()

    def _record(self) -> None:
        if self.game is None or self.name is None:
            return
        if self.game.score > int(self.high.get(self.name, 0)):
            self.high[self.name] = self.game.score
            self.new_high = True
            self.keep.save()

    def status(self) -> dict:
        g = self.game
        return {
            "game": self.name,
            "score": g.score if g else 0,
            "over": bool(g and g.over),
            "level": g.level if isinstance(g, Tetris) else None,
            "lines": g.lines if isinstance(g, Tetris) else None,
            "high": {n: int(self.high.get(n, 0)) for n in GAMES},
            "new_high": self.new_high,
        }
