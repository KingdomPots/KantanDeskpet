"""Shared window-platform motion and Windows desktop geometry."""
from dataclasses import dataclass
import sys


MOTION_STATES = ("Carried", "Falling", "Landing", "Walking", "Hopping", "Climbing")
ICON_STATE = "Inspecting icon"


@dataclass(frozen=True)
class Ledge:
    key: object
    origin: float
    left: float
    right: float
    y: float


@dataclass(frozen=True)
class Side:
    key: object
    x: float
    top: float
    bottom: float
    inward: int


class Movement:
    def __init__(self):
        self.direction = 1
        self.drop(0, 0)

    def drop(self, x, y):
        self.x, self.y = x, y
        self.speed = 0
        self.support = None
        self.phase = "Falling"
        self.pause = 0.8
        self.turn_pending = False
        self.climb = None
        self.hop = None

    def step(self, dt, ledges, floor, *, walk=False, sides=()):
        dt = min(dt, 0.05)
        if self.climb is not None:
            self.step_climb(dt, sides, ledges)
            if self.climb is not None or self.support is not None:
                return
        if self.hop is not None:
            self.step_hop(dt, sides)
        if self.support is not None:
            for edge in ledges:
                if edge.key == self.support:
                    x = edge.origin + self.offset
                    if edge.left <= x < edge.right:
                        self.x, self.y = x, edge.y
                        if walk:
                            self.walk_ledge(edge, dt, ledges, sides)
                        else:
                            self.phase = "Standing"
                        return
            self.drop(self.x, self.y)
        self.speed = min(1400, self.speed + 1800 * dt)
        next_y = self.y + self.speed * dt
        bottom = min(next_y, floor)
        crossed = [e for e in ledges if e.left <= self.x < e.right and self.y <= e.y <= bottom]
        if crossed:
            edge = min(crossed, key=lambda e: e.y)
            self.land(edge, self.x)
            return
        elif next_y >= floor:
            if self.phase == "Standing" and self.y == floor:
                return
            self.y = floor
        else:
            self.y = next_y
            self.phase = "Hopping" if self.hop is not None else "Falling"
            return
        self.hop = None
        self.speed = 0
        self.phase = "Standing"

    def land(self, edge, x):
        self.drop(x, edge.y)
        self.support, self.offset = edge.key, x - edge.origin
        self.phase = "Standing"

    def walk_ledge(self, edge, dt, ledges, sides):
        self.phase = "Standing"
        if edge.right - edge.left < 28:
            return
        if self.pause > 0:
            self.pause = max(0, self.pause - dt)
            return
        if self.turn_pending:
            self.direction *= -1
            self.turn_pending = False
        limit = edge.right - 12 if self.direction > 0 else edge.left + 12
        distance = (limit - self.x) * self.direction
        if distance <= 0:
            if self.try_transfer(edge, ledges, sides):
                return
            self.turn_pending = True
            self.pause = 0.55
            return
        self.x += self.direction * min(distance, 48 * dt)
        self.offset = self.x - edge.origin
        self.phase = "Walking"

    def try_transfer(self, source, ledges, sides):
        targets = []
        for edge in ledges:
            if edge.key == source.key or edge.right - edge.left < 28:
                continue
            x = edge.left + 14 if self.direction > 0 else edge.right - 14
            dx, dy = (x - self.x) * self.direction, edge.y - self.y
            if 25 <= dx <= 116 and -40 <= dy <= 62:
                targets.append((dx, x, edge.y))
        if targets:
            _, x, y = min(targets)
            # With a half-second flight at this gravity, the arc clears a
            # nearby higher ledge before the descending collision check.
            duration = 0.52
            self.hop = ((x - self.x) / duration, duration + 0.05)
            self.speed = (y - self.y) / duration - 900 * duration
            self.support = None
            self.phase = "Hopping"
            return True
        for side in sides:
            if side.inward != self.direction or side.key == source.key:
                continue
            gap = (side.x - self.x) * self.direction
            x = side.x + side.inward * 14
            top_reachable = any(e.key == side.key and e.y == side.top and e.left <= x < e.right
                                for e in ledges)
            if top_reachable and 0 <= gap <= 32 and 22 <= self.y - side.top <= 126 and self.y < side.bottom:
                self.begin_climb(side, self.y - side.top, 0)
                return True
        for side in sides:
            if side.key != source.key or side.inward != -self.direction or side.top != source.y:
                continue
            if abs(side.x - self.x) > 14:
                continue
            outside = side.x - side.inward * 8
            drops = [e.y - self.y for e in ledges if e.key != source.key and
                     e.left <= outside < e.right and 24 <= e.y - self.y <= 120 and e.y <= side.bottom]
            if drops:
                self.begin_climb(side, 0, min(drops))
                return True
        return False

    def step_hop(self, dt, sides):
        velocity, remaining = self.hop
        travel = min(dt, remaining)
        barriers = []
        for side in sides:
            if side.inward != self.direction:
                continue
            time_to_wall = (side.x - self.x) / velocity
            if 0 <= time_to_wall <= travel:
                y = self.y + self.speed * time_to_wall
                if side.top < y < side.bottom:
                    barriers.append(time_to_wall)
        if barriers:
            self.x += velocity * min(barriers) - self.direction
            self.hop = None
            return
        self.x += velocity * travel
        remaining -= dt
        self.hop = (velocity, remaining) if remaining > 0 else None

    def begin_climb(self, side, height, goal):
        self.support = None
        self.climb = side.key, side.inward, height, goal
        self.direction = side.inward
        self.phase = "Climbing"

    def step_climb(self, dt, sides, ledges):
        key, inward, height, goal = self.climb
        side = next((s for s in sides if s.key == key and s.inward == inward
                     and s.top + height <= s.bottom), None)
        if side is None:
            self.drop(self.x, self.y)
            return
        outside = side.x - inward * 8
        delta = outside - self.x
        if abs(delta) > 1:
            self.x += max(-135 * dt, min(delta, 135 * dt))
            self.y = side.top + height
            return
        self.x = outside
        height += max(-105 * dt, min(goal - height, 105 * dt))
        self.y = side.top + height
        if height != goal:
            self.climb = key, inward, height, goal
            return
        if goal == 0:
            x = side.x + inward * 14
            edge = next((e for e in ledges if e.key == key and e.y == side.top
                         and e.left <= x < e.right), None)
            if edge is not None:
                self.land(edge, x)
                return
        self.drop(self.x, self.y)


def exposed_edges(windows, work_area):
    """Use front-to-back window rectangles in one coordinate system."""
    min_x, min_y, max_x, max_y = work_area
    covers = []
    for key, (left, top, right, bottom) in windows:
        if min_y <= top < max_y and max(left, min_x) < min(right, max_x):
            spans = [(max(left, min_x), min(right, max_x))]
            for cx, cy, cr, cb in covers:
                if cy <= top < cb:
                    spans = [(a, b) for l, r in spans
                             for a, b in ((l, min(r, cx)), (max(l, cr), r)) if a < b]
            for a, b in spans:
                yield Ledge(key, left, a, b, top)
        covers.append((left, top, right, bottom))


def exposed_sides(windows, work_area):
    left, top, right, bottom = work_area
    for inward in (1, -1):
        if inward == 1:
            rotated = [(key, (t, l, b, r)) for key, (l, t, r, b) in windows]
            bounds = (top, left, bottom, right)
        else:
            rotated = [(key, (t, -r, b, -l)) for key, (l, t, r, b) in windows]
            bounds = (top, -right, bottom, -left)
        for edge in exposed_edges(rotated, bounds):
            yield Side(edge.key, inward * edge.y, edge.left, edge.right, inward)


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def icon_approach(x, floor, ground, size, icons, windows, bounds):
    """Choose a nearby inspection spot while leaving the entire icon clickable."""
    candidates = []
    left, _, right, _ = bounds
    for key, rect in icons:
        l, top, r, bottom = rect
        if not floor - ground[1] <= top < floor or bottom > floor:
            continue
        if any(overlap(rect, window) for _, window in windows):
            continue
        for direction, sprite_left in ((1, l - size - 12), (-1, r + 12)):
            anchor = ground[0] if direction > 0 else size - ground[0]
            target = sprite_left + anchor
            path = (min(x - anchor, sprite_left), floor - ground[1],
                    max(x - anchor, sprite_left) + size, floor)
            if left <= path[0] and path[2] <= right and abs(target - x) <= 275:
                if not overlap(path, rect) and not any(overlap(path, window) for _, window in windows):
                    candidates.append((abs(target - x), target, direction, key))
    return min(candidates, key=lambda candidate: candidate[0])[1:] if candidates else None


def icon_perches(icons, windows, bounds):
    left, top, right, bottom = bounds
    return [Ledge(key, l, l, r, t) for key, (l, t, r, b) in icons
            if left <= l < r <= right and top <= t < b <= bottom
            and not any(overlap((l, t, r, b), window) for _, window in windows)]


class DesktopWindows:
    def __init__(self):
        if sys.platform != "win32":
            self.user = None
            return
        import ctypes as ct
        from ctypes import wintypes as wt
        import os

        self.ct, self.wt, self.pid = ct, wt, os.getpid()
        self.user = ct.WinDLL("user32")
        self.dwm = ct.WinDLL("dwmapi")
        self.callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        self.user.EnumWindows.argtypes = (self.callback, wt.LPARAM)
        self.user.GetWindowThreadProcessId.argtypes = (wt.HWND, ct.POINTER(wt.DWORD))
        self.user.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ct.c_int)
        for name in ("IsWindowVisible", "IsIconic"):
            getattr(self.user, name).argtypes = (wt.HWND,)
        self.dwm.DwmGetWindowAttribute.argtypes = (wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD)

    def windows(self):
        if self.user is None:
            return []
        ct, wt, user = self.ct, self.wt, self.user
        windows = []
        attribute = self.dwm.DwmGetWindowAttribute

        @self.callback
        def visit(hwnd, _):
            if not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
                return True
            pid, name, cloaked = wt.DWORD(), ct.create_unicode_buffer(128), wt.DWORD()
            user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            user.GetClassNameW(hwnd, name, len(name))
            if pid.value == self.pid or name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                return True
            if attribute(hwnd, 14, ct.byref(cloaked), ct.sizeof(cloaked)) == 0 and cloaked.value:
                return True
            rect = wt.RECT()
            if attribute(hwnd, 9, ct.byref(rect), ct.sizeof(rect)) == 0:
                if rect.right > rect.left and rect.bottom > rect.top:
                    windows.append((hwnd, (rect.left, rect.top, rect.right, rect.bottom)))
            return True

        user.EnumWindows(visit, 0)
        return windows

    def screen_geometry(self, screen):
        # On Windows Qt scales screen sizes but leaves screen origins in
        # native pixels. Convert relative to this monitor's origin.
        geometry, area = screen.geometry(), screen.availableGeometry()
        x, y, scale = geometry.x(), geometry.y(), screen.devicePixelRatio()
        work_area = (x + (area.x() - x) * scale, y + (area.y() - y) * scale,
                     x + (area.x() + area.width() - x) * scale,
                     y + (area.y() + area.height() - y) * scale)
        return work_area, x, y, scale

    def ledges(self, screen, windows):
        work_area, x, y, scale = self.screen_geometry(screen)
        return [Ledge(e.key, x + (e.origin - x) / scale, x + (e.left - x) / scale,
                      x + (e.right - x) / scale, y + (e.y - y) / scale)
                for e in exposed_edges(windows, work_area)]

    def logical_rects(self, screen, rectangles):
        _, x, y, scale = self.screen_geometry(screen)
        return [(key, (x + (l - x) / scale, y + (t - y) / scale,
                       x + (r - x) / scale, y + (b - y) / scale))
                for key, (l, t, r, b) in rectangles]

    def sides(self, screen, windows):
        work_area, x, y, scale = self.screen_geometry(screen)
        return [Side(s.key, x + (s.x - x) / scale, y + (s.top - y) / scale,
                     y + (s.bottom - y) / scale, s.inward)
                for s in exposed_sides(windows, work_area)]
