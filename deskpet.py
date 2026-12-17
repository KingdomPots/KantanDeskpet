"""Two desktop pet experiments sharing the same drawing and preview loop."""
from dataclasses import dataclass
import base64
import io
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw

from activity import PAUSED, STATES
from movement import ICON_STATE, MOTION_STATES

PROJECT_VERSIONS = {"2D": 1, "Skeletal": 3}
MAX_COMPONENT = 512
MAX_LAYER_PIXELS = 4_194_304
SIZE = 240
ACTIONS = ("Idle", "Wave") + STATES
RIG_FPS = 12
RIG_FRAMES = 24
MAX_RIG_FRAMES = 7200
MAX_HOLD = 300
DEFAULT_RULES = {"Idle": "Idle", **{name: name for name in STATES}, PAUSED: None,
                 **dict.fromkeys((*MOTION_STATES, ICON_STATE))}
# Back to front. Origins are in the shared rest-pose workspace.
PARTS = {
    "Left leg": (93, 147, 24, 67), "Right leg": (123, 147, 24, 67),
    "Body": (89, 92, 62, 74),
    "Left arm": (69, 98, 24, 66), "Right arm": (147, 98, 24, 66),
    "Head": (81, 34, 78, 74), "Hair": (74, 24, 92, 90),
}


def blank(size=(SIZE, SIZE)):
    return Image.new("RGBA", size)


def part_image(name):
    _, _, w, h = PARTS[name]
    im = blank((w, h))
    if name != "Hair":
        draw = ImageDraw.Draw(im)
        shape = (1, 1, w-2, h-2)
        if name == "Head":
            draw.ellipse(shape, fill="#f6e7cf", outline="#62584e", width=2)
        else:
            draw.rounded_rectangle(shape, min(w, h)//2, fill="#f6e7cf",
                                   outline="#62584e", width=2)
    return im


def demo_frame(wave=False):
    im = blank()
    d = ImageDraw.Draw(im)
    d.ellipse((73, 90, 167, 180), fill="#e3ad85", outline="#51423e", width=3)
    d.polygon([(79, 113), (77, 76), (110, 98)], fill="#e3ad85", outline="#51423e")
    d.polygon([(133, 97), (158, 76), (160, 116)], fill="#e3ad85", outline="#51423e")
    for x in (101, 137):
        d.ellipse((x, 118, x+5, 125), fill="#453d39")
    d.line([(116, 130), (121, 134), (126, 130)], fill="#51423e", width=2)
    if wave:
        d.ellipse((155, 108, 177, 140), fill="#f6d3b1", outline="#51423e", width=2)
    return im


LIMBS = tuple(name for name in PARTS if name.endswith(("arm", "leg")))
PIVOT = (120, 100)


def default_anchor(name):
    return (1, 2) if name in ("Head", "Hair") else (1, 0)


def canvas_offset(old, new, anchor):
    return tuple((0, b//2 - a//2, b-a)[side] for a, b, side in zip(old, new, anchor))


def check_geometry(name, geometry):
    w, h, px, py, bend = geometry
    if (any(type(n) is not int for n in (w, h, px, py))
            or not 1 <= w <= MAX_COMPONENT or not 1 <= h <= MAX_COMPONENT):
        raise ValueError("Canvas is too large.")
    if (not 0 <= px <= w or not 0 <= py <= h or type(bend) not in (float, int)
            or (not 1 <= bend <= h-py-1 if name in LIMBS else bend != 0)):
        raise ValueError("Keep the pivot and both bones inside the canvas.")


class LayerCropError(ValueError):
    def __init__(self, layer):
        self.layer = layer
        super().__init__(f"Canvas would cut into layer {layer}.")


A_POSE = {
    "Left arm": (28, 0), "Right arm": (-28, 0),
    "Left leg": (10, 0), "Right leg": (-10, 0),
}
NECK, CHEST, PELVIS = (120, 99), (120, 116), (120, 151)
ATTACHMENTS = {
    "Left arm": (97, 109), "Right arm": (143, 109),
    "Left leg": (105, 151), "Right leg": (135, 151),
}


@dataclass(frozen=True)
class PaintLayer:
    name: str
    image: Image.Image
    visible: bool = True


def state_frame(sleeping, active=False, alternate=False):
    image = demo_frame(active and alternate)
    draw = ImageDraw.Draw(image)
    if sleeping:
        for x in (101, 137):
            draw.rectangle((x, 117, x+5, 126), fill="#e3ad85")
            draw.line((x-1, 124, x+6, 124), fill="#51423e", width=2)
    if active:
        x = 108 if alternate else 126
        draw.ellipse((x, 146, x+19, 161), fill="#f6d3b1", outline="#51423e")
    return image


def default_clips():
    clips = {name: {} for name in ACTIONS}
    def pose(**angles):
        return {name: angles.get(name.replace(" ", "_"), A_POSE[name]) for name in LIMBS}
    rest = pose()
    drowsy = pose(Left_arm=(-16, 32), Right_arm=(16, -32),
                  Left_leg=(-22, 35), Right_leg=(22, -35))
    stretch = pose(Left_arm=(115, 25), Right_arm=(-115, -25))
    clips["Idle"] = {0: rest, 12: pose(Left_arm=(31, 5), Right_arm=(-31, -5)), 23: rest}
    clips["Wave"] = {i: pose(Right_arm=(-54, angle))
                     for i, angle in [(0, -70), (6, -105), (12, -70), (18, -105), (23, -70)]}
    clips["Sleep"] = {0: drowsy, 12: dict(drowsy, **{"Right arm": (19,-36)}), 23: drowsy}
    clips["Wake up"] = {0: drowsy, 8: stretch, 23: rest}
    tap_left = pose(Left_arm=(28, 65), Right_arm=(-24, -32))
    tap_right = pose(Left_arm=(24, 32), Right_arm=(-28, -65))
    clips["Active"] = {i: tap_left if i%8 == 0 else tap_right for i in range(0, 24, 4)}
    clips["Active"][23] = tap_left
    return clips


class Project:
    def __init__(self, mode):
        self.mode = mode
        self.actions = {"Idle": [demo_frame()], "Wave": [demo_frame(), demo_frame(True)]}
        self.actions.update({
            "Sleep": [state_frame(True)],
            "Wake up": [state_frame(True), demo_frame(), demo_frame(True), demo_frame()],
            "Active": [state_frame(False, True, a) for a in (False, True)],
        })
        self.clips = default_clips()
        self.holds = {name: [1] * len(frames) for name, frames in self.actions.items()}
        self.lengths = dict.fromkeys(ACTIONS, RIG_FRAMES)
        self.loops = {name: name != "Wake up" for name in ACTIONS}
        self.rules = DEFAULT_RULES.copy()
        self.ground = None
        self.parts = {n: [PaintLayer("Base", part_image(n))] for n in PARTS}
        self.geometry = {n: (w, h, w//2, 0, h/2) if n in LIMBS else
                         (w, h, PIVOT[0]-x, PIVOT[1]-y, 0)
                         for n, (x, y, w, h) in PARTS.items()}
        self.reset_rig_pose()

    def ground_contact(self):
        if self.ground is not None:
            return self.ground
        bounds = self.render("Idle", 0, False).getchannel("A").getbbox()
        return ((bounds[0] + bounds[2]) // 2, bounds[3]) if bounds else (SIZE // 2, SIZE)

    def reset_rig_pose(self):
        self.attachments = ATTACHMENTS.copy()
        self.rest_pose = A_POSE.copy()
        self.scales = dict.fromkeys(PARTS, 1.0)

    def effective_scale(self, name):
        return self.scales[name] * (self.scales["Head"] if name == "Hair" else 1)

    def box(self, name):
        w, h, px, py, _ = self.geometry[name]
        s = self.effective_scale(name)
        x, y = self.attachments.get(name, PIVOT)
        if name in LIMBS:
            top = round(py*s)
            return x-px, y-top, w, top + round((h-py)*s)
        return x-round(px*s), y-round(py*s), max(1, round(w*s)), max(1, round(h*s))

    def layer_pixels(self):
        return sum(len(layers)*layers[0].image.width*layers[0].image.height
                   for layers in self.parts.values())

    def resize_component(self, name, width, height, anchor=None, bend=None, move_joints=False):
        """Copy all source layers as one edit. Never resample or discard ink."""
        if name not in self.geometry or self.mode != "Skeletal":
            raise ValueError("Invalid Deskpet project file.")
        if anchor is not None and (len(anchor) != 2 or any(side not in (0, 1, 2) for side in anchor)):
            raise ValueError("Invalid Deskpet project file.")
        w, h, px, py, old_bend = self.geometry[name]
        dx, dy = canvas_offset((w, h), (width, height), anchor or default_anchor(name))
        if bend is None:
            bend = old_bend if h == height-dy or name not in LIMBS else (height-py-dy)/2
        geometry = width, height, px+dx, py+dy, bend
        check_geometry(name, geometry)
        layers = self.parts[name]
        if self.layer_pixels() + (width*height-w*h)*len(layers) > MAX_LAYER_PIXELS:
            raise ValueError("Canvas is too large.")
        if (w, h) != (width, height):
            for layer in layers:
                box = layer.image.getchannel("A").getbbox()
                if box and (box[0]+dx < 0 or box[1]+dy < 0 or box[2]+dx > width or box[3]+dy > height):
                    raise LayerCropError(layer.name)
            resized = []
            for layer in layers:
                image = blank((width, height))
                image.paste(layer.image, (dx, dy))
                resized.append(PaintLayer(layer.name, image, layer.visible))
            self.parts[name] = resized
        old_box = self.box(name)
        self.geometry[name] = geometry
        if name == "Body" and move_joints:
            self.fit_joints(old_box, self.attachments)

    def fit_joints(self, old_box, original):
        left, top, ow, oh = old_box
        x, y, nw, nh = self.box("Body")
        def bounded(value):
            return min(SIZE-1, max(0, round(value)))
        self.attachments = {limb: (bounded(x+(ax-left)*nw/ow), bounded(y+(ay-top)*nh/oh))
                            for limb, (ax, ay) in original.items()}

    def preferred_layer(self, name):
        layers = self.parts[name]
        return next((i for i in reversed(range(len(layers))) if layers[i].visible), len(layers)-1)

    def component(self, name):
        layers = self.parts[name]
        image = blank(layers[0].image.size)
        for layer in layers:
            if layer.visible:
                image.alpha_composite(layer.image)
        return image

    @property
    def animations(self):
        return self.actions if self.mode == "2D" else self.clips

    def add_animation(self, name, source=None):
        if self.mode == "2D":
            self.actions[name] = [im.copy() for im in self.actions[source]] if source else [blank()]
            self.holds[name] = self.holds[source].copy() if source else [1]
        else:
            self.clips[name] = self.clips[source].copy() if source else {}
            self.lengths[name] = self.lengths[source] if source else RIG_FRAMES
        self.loops[name] = self.loops[source] if source else True

    def rename_animation(self, old, new):
        for mapping in (self.animations, self.holds if self.mode == "2D" else self.lengths, self.loops):
            entries = [(new if name == old else name, value) for name, value in mapping.items()]
            mapping.clear()
            mapping.update(entries)
        for trigger, action in self.rules.items():
            if action == old:
                self.rules[trigger] = new

    def remove_animation(self, name):
        del self.animations[name]
        del self.loops[name]
        del (self.holds if self.mode == "2D" else self.lengths)[name]
        for trigger, action in self.rules.items():
            if action == name:
                self.rules[trigger] = DEFAULT_RULES[trigger] if DEFAULT_RULES[trigger] is None else "Idle"

    def duration(self, action):
        return sum(self.holds[action])/5 if self.mode == "2D" else self.lengths[action]/RIG_FPS

    def drawing_index(self, action, seconds, loop):
        holds = self.holds[action]
        ticks = int(seconds * 5)
        if loop:
            ticks %= sum(holds)
        for index, hold in enumerate(holds):
            if ticks < hold:
                return index
            ticks -= hold
        return len(holds) - 1

    def rig_frame(self, action, seconds, loop):
        frame = seconds * RIG_FPS
        length = self.lengths[action]
        return frame % length if loop else min(frame, length-1)

    def pose_at(self, action, frame):
        clip = self.clips[action]
        if not clip:
            return self.rest_pose.copy()
        first, last = min(clip), max(clip)
        left = max((key for key in clip if key <= frame), default=first)
        right = min((key for key in clip if key >= frame), default=last)
        fraction = (frame-left)/(right-left) if left != right else 0
        return {name: tuple(a+(b-a)*fraction for a, b in zip(clip[left][name], clip[right][name]))
                for name in LIMBS}

    def joints(self, name, angles):
        _, h, _, py, bend_at = self.geometry[name]
        scale = self.scales[name]
        length = round((h-py)*scale)
        upper = min(length-0.5, bend_at*scale)
        lower = length-upper
        swing, bend = map(math.radians, angles)
        root = self.attachments[name]
        middle = (root[0]-upper*math.sin(swing), root[1]+upper*math.cos(swing))
        tip = (middle[0]-lower*math.sin(swing+bend), middle[1]+lower*math.cos(swing+bend))
        return root, middle, tip

    def limb_rows(self, name, angles, *, include_end=False):
        _, y, w, h = self.box(name)
        root, middle, tip = self.joints(name, angles)
        upper, lower = math.dist(root, middle), math.dist(middle, tip)
        swing, bend = map(math.radians, angles)
        shift = w/2 - self.geometry[name][2]
        for row in range(h + include_end):
            along = row + y-root[1]
            weight = min(1, max(0, 0.5+(along-upper)/(0.5*min(upper, lower))))
            ax = root[0] - along*math.sin(swing)
            ay = root[1] + along*math.cos(swing)
            bx = middle[0] - (along-upper)*math.sin(swing+bend)
            by = middle[1] + (along-upper)*math.cos(swing+bend)
            angle = swing+bend*weight
            yield (ax*(1-weight)+bx*weight+shift*math.cos(angle),
                   ay*(1-weight)+by*weight+shift*math.sin(angle), angle)

    def limb_outline(self, name, angles):
        half = self.geometry[name][0]/2
        left, right = [], []
        for x, y, angle in self.limb_rows(name, angles, include_end=True):
            dx, dy = half*math.cos(angle), half*math.sin(angle)
            left.append((x-dx, y-dy))
            right.append((x+dx, y+dy))
        return left + right[::-1]

    def _draw_part(self, layer, name, pose):
        x, y, w, h = self.box(name)
        art = self.component(name).resize((w, h), Image.Resampling.BICUBIC)
        if pose and name in LIMBS and any(pose[name]):
            for row, (cx, cy, angle) in enumerate(self.limb_rows(name, pose[name])):
                strip = art.crop((0, row, w, row+1)).resize((w, 2))
                strip = strip.rotate(-math.degrees(angle), resample=Image.Resampling.BICUBIC, expand=True)
                layer.alpha_composite(strip, (round(cx-strip.width/2), round(cy-strip.height/2)))
        else:
            layer.alpha_composite(art, (x, y))

    def component_at(self, x, y, pose=None):
        if self.mode != "Skeletal" or not (0 <= x < SIZE and 0 <= y < SIZE):
            return None
        for name in reversed(PARTS):
            layer = blank()
            self._draw_part(layer, name, self.rest_pose if pose is None else pose)
            if layer.getpixel((int(x), int(y)))[3]:
                return name
        return None

    def render(self, action, t, playing, pose=None, loop=None):
        if loop is None:
            loop = self.loops[action]
        if self.mode == "2D":
            index = self.drawing_index(action, t, loop) if playing else 0
            return self.actions[action][index]
        if playing:
            pose = self.pose_at(action, self.rig_frame(action, t, loop))
        result = blank()
        for name in PARTS:
            self._draw_part(result, name, self.rest_pose if pose is None else pose)
        return result


def encode(im):
    out = io.BytesIO()
    im.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def decode(value, size):
    with Image.open(io.BytesIO(base64.b64decode(value, validate=True))) as im:
        if im.size != size:
            raise ValueError("Unexpected drawing dimensions")
        return im.convert("RGBA")


def save_project(project, path, *, before_replace=None):
    data = dict(version=PROJECT_VERSIONS[project.mode], mode=project.mode)
    if project.mode == "2D":
        data["actions"] = {n: list(map(encode, frames)) for n, frames in project.actions.items()}
    else:
        data.update(scales=project.scales, clips=project.clips, geometry=project.geometry,
                    attachments=project.attachments, rest_pose=project.rest_pose,
                    layers={name: [{"name": layer.name, "image": encode(layer.image),
                                    "visible": layer.visible} for layer in layers]
                            for name, layers in project.parts.items()})
    data["ground"] = project.ground
    data["animation"] = {"loops": project.loops, "rules": project.rules,
                         "holds": project.holds if project.mode == "2D" else {},
                         "lengths": project.lengths if project.mode == "Skeletal" else {}}
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        temp = out.name
        try:
            json.dump(data, out)
            out.close()
            written = sha256(Path(temp).read_bytes()).digest() if before_replace is not None else None
            if before_replace is not None:
                before_replace(path)
            os.replace(temp, path)
            return written
        finally:
            Path(temp).unlink(missing_ok=True)


def read_pose(pose):
    angles = {name: tuple(map(float, pose[name])) for name in LIMBS}
    if any(len(pair) != 2 or any(not -150 <= angle <= 150 for angle in pair)
           for pair in angles.values()):
        raise ValueError("Invalid joint rotation")
    return angles


def load_project(mode, path, *, source=None):
    data = json.loads(path.read_bytes() if source is None else source)
    project_mode = data["mode"]
    if project_mode not in PROJECT_VERSIONS:
        raise ValueError("Unknown Deskpet project type.")
    if type(data["version"]) is not int or data["version"] != PROJECT_VERSIONS[project_mode]:
        raise ValueError("Unsupported Deskpet project version.")
    if mode is not None and project_mode != mode:
        raise ValueError("Choose a project for Kantan Deskpet " + mode)
    mode = project_mode
    p = Project(mode)
    ground = data["ground"]
    if ground is not None:
        if (not isinstance(ground, list) or len(ground) != 2
                or any(type(value) is not int or not 0 <= value <= SIZE for value in ground)):
            raise ValueError("Invalid ground contact point.")
        p.ground = tuple(ground)
    animation = data["animation"]
    if mode == "2D":
        p.actions = {n: [decode(v, (SIZE, SIZE)) for v in values]
                     for n, values in data["actions"].items()}
        if not all(p.actions.values()) or "Idle" not in p.actions:
            raise ValueError("Missing actions or frames")
        p.holds = {}
        for name, frames in p.actions.items():
            holds = animation["holds"][name]
            if len(holds) != len(frames) or any(type(n) is not int or not 1 <= n <= MAX_HOLD for n in holds):
                raise ValueError("Invalid frame hold")
            p.holds[name] = holds
    else:
        pixels = 0
        for n in PARTS:
            geometry = tuple(data["geometry"][n])
            check_geometry(n, geometry)
            p.geometry[n] = geometry
            w, h = geometry[:2]
            layers = data["layers"][n]
            pixels += w*h*len(layers)
            if pixels > MAX_LAYER_PIXELS:
                raise ValueError("Canvas is too large.")
            if not layers:
                raise ValueError("A component needs at least one paint layer")
            p.parts[n] = [PaintLayer(str(layer["name"]), decode(layer["image"], (w, h)),
                                     bool(layer["visible"])) for layer in layers]
            s = float(data["scales"][n])
            if not 0.6 <= s <= 1.35:
                raise ValueError("Invalid proportion")
            p.scales[n] = s
        for name in LIMBS:
            x, y = map(int, data["attachments"][name])
            if not (0 <= x < SIZE and 0 <= y < SIZE):
                raise ValueError("Invalid limb attachment")
            p.attachments[name] = x, y
        p.rest_pose = read_pose(data["rest_pose"])
        p.clips = {}
        p.lengths = {}
        for action, keys in data["clips"].items():
            length = animation["lengths"][action]
            if type(length) is not int or not 1 <= length <= MAX_RIG_FRAMES:
                raise ValueError("Invalid animation length")
            p.lengths[action] = length
            clip = {}
            for key, pose in keys.items():
                frame = int(key)
                if not 0 <= frame < length:
                    raise ValueError("Invalid keyframe position")
                clip[frame] = read_pose(pose)
            p.clips[action] = clip
        if "Idle" not in p.clips:
            raise ValueError("Missing Idle action")
    p.loops = {name: animation["loops"][name] for name in p.animations}
    if not all(isinstance(loop, bool) for loop in p.loops.values()):
        raise ValueError("Invalid Deskpet project file.")
    for trigger, default in DEFAULT_RULES.items():
        action = animation["rules"][trigger]
        p.rules[trigger] = action if action in p.animations else (None if default is None else "Idle")
    return p


def main():
    from cli import run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
