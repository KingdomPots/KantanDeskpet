"""Capture deterministic project and rendering references from the Python preview."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from PIL import ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from deskpet import PaintLayer, Project, blank, load_project, save_project


def main():
    folder = Path(__file__).resolve().parent / "fixtures"
    folder.mkdir(exist_ok=True)
    flat, rig = Project("2D"), Project("Skeletal")
    flat.ground, rig.ground = (118, 180), (112, 213)
    flat.holds["Wave"] = [2, 4]
    flat.loops["Wave"] = False
    flat.rules["Walking"] = "Wave"
    f = flat.actions["Wave"][1]
    ImageDraw.Draw(f).rectangle((124, 148, 142, 156), fill="#4cbcb880")
    arm = blank(rig.parts["Right arm"][0].image.size)
    ImageDraw.Draw(arm).line((4, 7, 19, 59), fill="#4cbcb8", width=4)
    rig.parts["Right arm"].append(PaintLayer("Stripe", arm))
    rig.parts["Right arm"].append(PaintLayer("Hidden guide", arm.copy(), False))
    rig.rules["Hopping"] = "Wave"
    rig.scales["Right arm"] = 1.15
    sized = deepcopy(rig)
    sized.resize_component("Right arm", 31, 71, anchor=(1, 2))
    sized.resize_component("Right arm", 31, 78, bend=27.5)
    sized.resize_component("Body", 70, 83, move_joints=True)
    sized.resize_component("Head", 90, 86)
    sized.resize_component("Hair", 101, 94)
    sized.scales.update(Head=1.1, Hair=0.9, Body=1.05)
    ImageDraw.Draw(sized.parts["Hair"][0].image).line((24, 24, 40, 38, 61, 23), fill="#62584e", width=3)
    expected = {}
    for name, project in (("hand-drawn", flat), ("skeletal", rig), ("sized", sized)):
        path = folder / f"{name}.deskpet"
        save_project(project, path)
        pet = load_project(None, path)
        poses = {}
        for label, sample in (("idle", ("Idle", 0)), ("wave", ("Wave", 0.5))):
            image = pet.render(*sample, True)
            image.save(folder / f"{path.stem}-{label}.png")
            poses[label] = sha256(image.tobytes()).hexdigest()
        expected[path.stem] = {"mode": pet.mode, "ground": pet.ground, "rules": pet.rules,
                               "holds": pet.holds if pet.mode == "2D" else {},
                               "wavePose6": pet.pose_at("Wave", 6) if pet.mode == "Skeletal" else None,
                               "rgbaSha256": poses}
    (folder / "expected.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
