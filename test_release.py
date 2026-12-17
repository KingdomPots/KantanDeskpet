"""Regression checks for local pet data and Explorer icon targeting."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from deskpet import LIMBS, PaintLayer, Project, blank, load_project, save_project
from movement import icon_approach
from project_storage import ProjectChanged, Recovery, recovery_files, revision


def test_character_stack():
    pet = Project("Skeletal")
    # Force all four limbs to overlap so the pixels reveal the actual draw order.
    for limb in LIMBS:
        pet.attachments[limb] = (120, 98 if limb.endswith("arm") else 145)
    pose = dict.fromkeys(LIMBS, (0, 0))
    front_to_back = ("Hair", "Head", "Right arm", "Left arm", "Body", "Right leg", "Left leg")
    for i, name in enumerate(front_to_back):
        layer = pet.parts[name][0]
        layer.image.paste((20*i, 50, 90, 255), (0, 0, *layer.image.size))
    for i, name in enumerate(front_to_back):
        pixel = (120, 102) if i < 2 else (120, 152)
        assert pet.render("Idle", 0, False, pose).getpixel(pixel) == (20*i, 50, 90, 255), name
        pet.parts[name][0].image.paste((0, 0, 0, 0), (0, 0, *pet.parts[name][0].image.size))

    layers = pet.parts["Right arm"]
    layers.append(PaintLayer("Ink", blank(layers[0].image.size)))
    layers.append(PaintLayer("Guide", blank(layers[0].image.size), False))
    assert pet.preferred_layer("Right arm") == 1


def test_component_at_uses_frontmost_rendered_pixel():
    pet = Project("Skeletal")
    pose = dict.fromkeys(LIMBS, (0, 0))
    # Hair is the frontmost component and its transparent base reveals Head.
    assert pet.component_at(120, 50, pose) == "Head"
    pet.parts["Hair"][0].image.putpixel((46, 26), (30, 80, 120, 255))
    assert pet.component_at(120, 50, pose) == "Hair"
    assert pet.component_at(-1, 50, pose) is None
    assert pet.component_at(0, 0, pose) is None


def test_reopening_after_save_uses_saved_content(folder):
    from studio import QMessageBox, Studio

    path = folder / "same.deskpet"
    for current in (path, None):
        pet = Project("2D")
        save_project(pet, path)
        editor = Mock(mode="2D", artwork=Mock(transform=None), path=current, p=pet, dirty=True,
                      saved_version=(current, revision(path)) if current else None)
        editor.leave.side_effect = lambda: Studio.leave(editor)
        editor.save.side_effect = lambda: Studio.save(editor)
        pet.ground = (114, 226)
        with (patch("studio.QFileDialog.getOpenFileName", return_value=(str(path), "")),
              patch("studio.QFileDialog.getSaveFileName", return_value=(str(path), "")),
              patch("studio.library_folder", return_value=folder),
              patch("studio.QMessageBox.question", return_value=QMessageBox.Save)):
            Studio.open(editor)
        editor.save.assert_called_once()
        assert editor.p is not pet and editor.p.ground == (114, 226)
        assert editor.saved_version == (path, revision(path))


def test_recover_and_protect_projects(folder):
    path = folder / "Cloud pet.deskpet"
    project = Project("2D")
    save_project(project, path)
    expected = revision(path)
    project.ground = (114, 226)

    external = Project("Skeletal")
    save_project(external, path)

    def check(destination):
        if revision(destination) != expected:
            raise ProjectChanged

    try:
        save_project(project, path, before_replace=check)
    except ProjectChanged:
        pass
    else:
        raise AssertionError("The external version should be preserved")
    assert load_project(None, path).mode == "Skeletal"

    with patch("project_storage.recovery_folder", return_value=folder / "Recovery"):
        recovery = Recovery()
        recovery.write(project, None)
        assert list(recovery_files()) == []
        backup = recovery.path
        recovery.lock.unlock()
        assert list(recovery_files()) == [backup]
        assert load_project(None, backup).ground == (114, 226)
        recovery.clear()
        assert list(recovery_files()) == []


def test_inspection_keeps_icons_accessible():
    icons = [("target", (600, 670, 650, 720))]
    bounds = (0, 0, 1024, 800)
    target = icon_approach(350, 800, (120, 210), 240, icons, [], bounds)
    assert target == (468, 1, "target")
    covered = [("window", (500, 600, 700, 750))]
    assert icon_approach(350, 800, (120, 210), 240, icons, covered, bounds) is None
    assert icon_approach(620, 800, (120, 210), 240, icons, [], bounds) is None


if __name__ == "__main__":
    test_character_stack()
    test_component_at_uses_frontmost_rendered_pixel()
    with TemporaryDirectory() as folder:
        test_recover_and_protect_projects(Path(folder))
        test_reopening_after_save_uses_saved_content(Path(folder))
    test_inspection_keeps_icons_accessible()
    print("Character stacking, recovery, reopen after save, external save protection, and icon targeting passed")
