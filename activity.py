"""Desktop inactivity and typing cadence for the pet preview."""
from collections import deque
import ctypes
import os

STATES = ("Sleep", "Wake up", "Active")
PAUSED = "Typing paused"


class Activity:
    def __init__(self):
        self.state = "Idle"
        self.since = 0
        self.typing = deque()

    def update(self, now, idle, presses, wake_duration, pause_duration=0):
        self.typing.extend([now] * presses)
        while self.typing and now - self.typing[0] > 1.2:
            self.typing.popleft()
        if idle >= 15:
            state = "Sleep"
        elif self.state == "Sleep":
            state = "Wake up"
        elif self.state == "Wake up" and now - self.since < wake_duration:
            state = "Wake up"
        elif len(self.typing) >= 3 or (
            self.typing and self.state == "Active" and now - self.typing[-1] <= 0.75
        ):
            state = "Active"
        elif pause_duration and (
            self.state == "Active" or
            (self.state == PAUSED and now - self.since < pause_duration)
        ):
            state = PAUSED
        else:
            state = "Idle"
        if state != self.state:
            self.state, self.since = state, now
        return state


class LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("tick", ctypes.c_uint32)]


class WindowsInput:
    # Observe key transitions for cadence. Keep only the current down mask in
    # memory, and pass a count to the state machine.
    keys = (8, 13, 32, *range(48, 58), *range(65, 91), *range(186, 193), *range(219, 223))

    def __init__(self):
        self.user32 = ctypes.windll.user32 if os.name == "nt" else None
        self.previous = None

    def poll(self):
        if self.user32 is None:
            return 0, 0
        info = LastInput(ctypes.sizeof(LastInput))
        idle = 0
        if self.user32.GetLastInputInfo(ctypes.byref(info)):
            now = ctypes.windll.kernel32.GetTickCount()
            idle = ((now - info.tick) & 0xffffffff) / 1000
        down = 0
        for i, key in enumerate(self.keys):
            if self.user32.GetAsyncKeyState(key) & 0x8000:
                down |= 1 << i
        presses = 0 if self.previous is None else (down & ~self.previous).bit_count()
        self.previous = down
        if any(self.user32.GetAsyncKeyState(key) & 0x8000 for key in (17, 18, 91, 92)):
            presses = 0
        return idle, presses
