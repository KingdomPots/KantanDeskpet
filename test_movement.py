"""Regression checks for window attachment and desktop edge geometry."""
from movement import DesktopWindows, Ledge, Movement, exposed_edges, exposed_sides


def settle(motion, ledges, floor):
    for _ in range(90):
        motion.step(1 / 60, ledges, floor)


def test_window_attachment():
    motion = Movement()
    motion.drop(150, 30)
    settle(motion, [Ledge("window", 100, 100, 250, 160)], 400)
    assert (motion.x, motion.y, motion.support) == (150, 160, "window")

    motion.step(1 / 60, [Ledge("window", 140, 140, 290, 210)], 400)
    assert (motion.x, motion.y) == (190, 210)

    settle(motion, [Ledge("other", 100, 100, 300, 300)], 400)
    assert (motion.x, motion.y, motion.support) == (190, 300, "other")
    settle(motion, [], 400)
    assert (motion.y, motion.phase, motion.support) == (400, "Standing", None)


def test_exposed_edges():
    windows = [("front", (30, 10, 60, 120)), ("back", (10, 40, 100, 200))]
    edges = list(exposed_edges(windows, (0, 0, 90, 300)))
    assert edges == [Ledge("front", 30, 30, 60, 10), Ledge("back", 10, 10, 30, 40),
                     Ledge("back", 10, 60, 90, 40)]

    motion = Movement()
    motion.drop(45, 20)
    settle(motion, edges, 300)
    assert motion.support is None and motion.y == 300
    side_windows = [("front", (80, 70, 105, 110)), windows[1]]
    sides = list(exposed_sides(side_windows, (0, 0, 110, 300)))
    assert [(side.top, side.bottom) for side in sides if side.key == "back" and side.x == 100] == [
        (40, 70), (110, 200)
    ]


def test_walking_turns_and_rides():
    motion = Movement()
    motion.drop(132, 40)
    edge = Ledge("window", 100, 100, 160, 160)
    phases = []
    positions = []
    for _ in range(200):
        motion.step(1 / 60, [edge], 400, walk=True)
        if motion.support is not None:
            phases.append((motion.phase, motion.direction))
            positions.append(motion.x)
    assert ("Walking", 1) in phases and ("Walking", -1) in phases
    assert ("Standing", 1) in phases and ("Standing", -1) in phases
    assert min(positions) >= 112 and max(positions) <= 148

    x = motion.x
    motion.step(1 / 60, [Ledge("window", 130, 130, 190, 180)], 400, walk=True)
    assert abs(motion.x - x - 30) <= 1 and motion.y == 180
    settle(motion, [], 400)
    assert motion.support is None and motion.y == 400

    motion.drop(132, 40)
    for _ in range(120):
        motion.step(1 / 60, [Ledge("small", 125, 125, 143, 160)], 400, walk=True)
    assert motion.phase == "Standing" and motion.x == 132


def test_scaled_monitor():
    from PySide6.QtCore import QRect

    class Screen:
        def geometry(self):
            return QRect(-1200, 0, 800, 600)

        def availableGeometry(self):
            return QRect(-1200, 0, 800, 560)

        def devicePixelRatio(self):
            return 1.5

    edges = DesktopWindows().ledges(Screen(), [(1, (-1050, 150, 0, 650))])
    assert edges == [Ledge(1, -1100, -1100, -400, 100)]


def test_window_transfers():
    for top, phase in ((285, "Hopping"), (222, "Climbing")):
        windows = [("upper", (392, top, 529, 364)), ("lower", (175, 315, 385, 375))]
        bounds = (0, 0, 560, 435)
        edges = list(exposed_edges(windows, bounds))
        sides = list(exposed_sides(windows, bounds))
        motion = Movement()
        motion.drop(365, 315)
        phases = set()
        for _ in range(210):
            motion.step(1 / 60, edges, 435, walk=True, sides=sides)
            phases.add(motion.phase)
            if motion.support == "upper":
                break
        assert phase in phases and motion.support == "upper", (phases, motion.x, motion.y)
        if phase == "Climbing":
            motion.direction = -1
            for _ in range(210):
                motion.step(1 / 60, edges, 435, walk=True, sides=sides)
                if motion.support == "lower":
                    break
            assert motion.support == "lower"

    motion.drop(365, 315)
    for _ in range(210):
        motion.step(1 / 60, edges, 435, walk=True, sides=sides)
        if motion.phase == "Climbing":
            break
    assert motion.phase == "Climbing"
    motion.step(1 / 60, [edges[1]], 435, walk=True)
    assert motion.climb is None
    settle(motion, [edges[1]], 435)
    assert motion.support != "upper"

    target = Ledge("target", 392, 392, 529, 285)
    source = Ledge("source", 175, 175, 385, 315)
    motion.drop(365, 315)
    for _ in range(210):
        motion.step(1 / 60, [source, target], 435, walk=True)
        if motion.phase == "Hopping":
            break
    assert motion.phase == "Hopping"
    settle(motion, [source], 435)
    assert motion.support is None and motion.y == 435


if __name__ == "__main__":
    test_window_attachment()
    test_exposed_edges()
    test_walking_turns_and_rides()
    test_scaled_monitor()
    test_window_transfers()
    print("Window edges, attachment, walking, turning, falling, hopping, climbing, and DPI conversion passed")
