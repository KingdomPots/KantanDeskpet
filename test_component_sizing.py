"""Regression coverage for skeletal source-canvas sizing."""
import json
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from deskpet import LIMBS, PARTS, PaintLayer, Project, load_project, save_project


def paint_pattern(size, seed=0):
    """Create asymmetric, fully distinct RGBA pixels for copy/crop checks."""
    image = Image.new("RGBA", size)
    for y in range(size[1]):
        for x in range(size[0]):
            image.putpixel((x, y), ((x * 37 + seed) % 256, (y * 53 + seed) % 256,
                                    (x * 11 + y * 17 + seed) % 256,
                                    255 if (x + y + seed) % 3 else 127))
    return image


def set_layers(project, name, images, visibility=None):
    visibility = visibility or [True] * len(images)
    project.parts[name] = [PaintLayer(f"Layer {i}", image, visible)
                           for i, (image, visible) in enumerate(zip(images, visibility))]


def assert_copied_at(source, target, offset):
    dx, dy = offset
    for y in range(source.height):
        for x in range(source.width):
            assert target.getpixel((x + dx, y + dy)) == source.getpixel((x, y))


def test_resize_preserves_pixels_and_layer_metadata_including_hidden_layers():
    project = Project("Skeletal")
    name = "Left arm"
    visible, hidden = paint_pattern((24, 66), 2), paint_pattern((24, 66), 9)
    set_layers(project, name, [visible, hidden], [True, False])
    before = project.parts[name]

    project.resize_component(name, 29, 73)

    after = project.parts[name]
    assert [layer.name for layer in after] == [layer.name for layer in before]
    assert [layer.visible for layer in after] == [True, False]
    dx, dy = after[0].image.width // 2 - visible.width // 2, 0
    assert_copied_at(visible, after[0].image, (dx, dy))
    assert_copied_at(hidden, after[1].image, (dx, dy))
    assert after[0].image.size == after[1].image.size == (29, 73)
    assert all(after[0].image.getpixel((x, y))[3] == 0
               for y in range(73) for x in range(29)
               if not (dx <= x < dx + 24 and dy <= y < dy + 66))


@pytest.mark.parametrize("new_width", [25, 26, 27, 40])
def test_center_anchor_uses_integer_half_difference(new_width):
    project = Project("Skeletal")
    name = "Right arm"
    old_width = project.geometry[name][0]
    source = paint_pattern((old_width, 66))
    set_layers(project, name, [source])

    project.resize_component(name, new_width, 66, anchor=(1, 1))

    expected_x = new_width // 2 - old_width // 2
    assert_copied_at(source, project.parts[name][0].image, (expected_x, 0))
    project.resize_component(name, old_width, 66, anchor=(1, 1))
    assert project.parts[name][0].image.tobytes() == source.tobytes()


@pytest.mark.parametrize("name,anchor", [
    ("Left arm", (1, 0)), ("Right leg", (1, 0)),
    ("Body", (1, 0)), ("Head", (1, 2)), ("Hair", (1, 2)),
])
def test_default_anchor_tracks_local_pivot_without_moving_scene_joint(name, anchor):
    project = Project("Skeletal")
    before_geometry = project.geometry[name]
    before_attachments = project.attachments.copy()
    width, height, px, py, bend = before_geometry
    new_width, new_height = width + 5, height + 7

    project.resize_component(name, new_width, new_height)

    _, _, new_px, new_py, _ = project.geometry[name]
    assert (new_px - px, new_py - py) == (
        new_width // 2 - width // 2 if anchor[0] == 1 else 0,
        new_height - height if anchor[1] == 2 else 0)
    assert project.attachments == before_attachments
    assert project.geometry[name][4] == (new_height/2 if name in LIMBS else bend)


def test_limb_bend_is_distance_from_root_and_can_be_adjusted_on_resize():
    project = Project("Skeletal")
    name = "Left leg"
    project.resize_component(name, 24, 79, bend=31)
    assert project.geometry[name][4] == 31.0
    root, middle, tip = project.joints(name, (0, 0))
    assert middle[1] - root[1] == pytest.approx(31)
    assert tip[1] - middle[1] == pytest.approx(48)

    project.resize_component(name, 24, 67, bend=31)
    assert project.geometry[name][4] == 31.0
    previous = project.joints(name, (25, 70))
    project.resize_component(name, 24, 77, anchor=(1, 2))
    assert project.geometry[name][3:] == (10, 31)
    assert project.joints(name, (25, 70)) == previous


def test_static_component_bend_is_zero_and_invalid_joint_bend_is_rejected():
    project = Project("Skeletal")
    assert project.geometry["Body"][4] == 0
    with pytest.raises(ValueError):
        project.resize_component("Body", 63, 74, bend=10)
    with pytest.raises(ValueError):
        project.resize_component("Left arm", 24, 70, bend=70)


@pytest.mark.parametrize("name,width,height", [
    ("Body", 0, 10), ("Body", 513, 10), ("Unknown", 10, 10),
])
def test_invalid_sizes_and_components_fail_without_mutating_project(name, width, height):
    project = Project("Skeletal")
    layers_before = {key: [(layer.name, layer.visible, layer.image.copy())
                           for layer in layers] for key, layers in project.parts.items()}
    geometry_before = project.geometry.copy()
    with pytest.raises(ValueError):
        project.resize_component(name, width, height)
    assert project.geometry == geometry_before
    for key, layers in project.parts.items():
        for current, (old_name, old_visible, old_image) in zip(layers, layers_before[key]):
            assert (current.name, current.visible, current.image.tobytes()) == (
                old_name, old_visible, old_image.tobytes())


def test_crop_rejects_painted_pixels_in_hidden_layer_without_changes():
    project = Project("Skeletal")
    name = "Hair"
    visible = Image.new("RGBA", (92, 90))
    hidden = Image.new("RGBA", (92, 90))
    hidden.putpixel((0, 0), (10, 20, 30, 255))
    set_layers(project, name, [visible, hidden], [True, False])
    before = project.parts[name]
    with pytest.raises(ValueError):
        project.resize_component(name, 91, 89)
    assert project.parts[name] == before


def test_body_joint_motion_is_opt_in_and_moves_attachments_proportionally():
    project = Project("Skeletal")
    original = project.attachments.copy()
    project.resize_component("Body", 74, 90)
    assert project.attachments == original

    project = Project("Skeletal")
    project.resize_component("Body", 74, 90, move_joints=True)
    assert project.attachments != original
    assert set(project.attachments) == set(LIMBS)
    assert all(0 <= x < 240 and 0 <= y < 240 for x, y in project.attachments.values())


def test_resize_keeps_component_scale_and_head_hair_shared_transform():
    project = Project("Skeletal")
    project.scales["Head"] = 1.2
    project.scales["Hair"] = 0.9
    before = project.scales.copy()
    project.resize_component("Head", 83, 79)
    project.resize_component("Hair", 96, 95)
    assert project.scales == before
    assert project.box("Head") != PARTS["Head"]
    assert project.box("Hair") != PARTS["Hair"]


def test_skeletal_geometry_round_trips_as_schema_version_three(tmp_path):
    project = Project("Skeletal")
    project.resize_component("Right arm", 27, 72, bend=34)
    path = tmp_path / "sized.deskpet"
    save_project(project, path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["version"] == 3

    reopened = load_project("Skeletal", path)

    assert reopened.geometry == project.geometry
    for name in PARTS:
        assert len(reopened.parts[name]) == len(project.parts[name])
        for a, b in zip(reopened.parts[name], project.parts[name]):
            assert a.image.size == b.image.size
            assert a.image.tobytes() == b.image.tobytes()
            assert (a.name, a.visible) == (b.name, b.visible)


def test_shared_studio_player_geometry_and_renders():
    folder = Path(__file__).parent / "production/fixtures"
    project = load_project("Skeletal", folder / "sized.deskpet")
    assert project.box("Body") == (83, 92, 74, 87)
    assert project.box("Hair") == (70, 21, 100, 93)
    assert project.box("Head") == (70, 14, 99, 95)
    assert project.box("Right arm") == (131, 105, 31, 90)
    assert project.joints("Right arm", (0, 0)) == ((146, 111), (146, 142.625), (146, 195))
    assert project.joints("Right arm", (0, 90))[2] == pytest.approx((93.625, 142.625))
    expected = json.loads((folder / "expected.json").read_bytes())["sized"]["rgbaSha256"]
    for action, time in (("Idle", 0), ("Wave", 0.5)):
        frame = project.render(action, time, True)
        assert sha256(frame.tobytes()).hexdigest() == expected[action.lower()]


def test_resize_budget_and_invalid_geometry_fail_before_allocation():
    project = Project("Skeletal")
    project.parts["Hair"] *= 16
    with pytest.raises(ValueError, match="too large"):
        project.resize_component("Hair", 512, 512)
    assert project.component("Hair").size == (92, 90)
    for values in ([92, 90, 46, 76, 1], [92, 90, 46, -1, 0], [512, 512, 46, 76, 0]):
        path = Path(__file__).parent / "production/fixtures/skeletal.deskpet"
        data = json.loads(path.read_bytes())
        data["geometry"]["Hair"] = values
        with pytest.raises(ValueError):
            load_project("Skeletal", path, source=json.dumps(data))
