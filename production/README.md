# Kantan Deskpet production development

Run this command from the repository root on Windows 11 x64 with the .NET 10 SDK installed.

```powershell
./production/Build.ps1 -Run
```

This checks the reference projects and publishes the Studio and Player together under `production/artifacts`. The Studio opens on the hand-drawn reference pet. Use **Open pet** to load another .deskpet file, or pass the project path to Studio on the command line. The player can launch on its own with either project type. Studio uses WinUI 3 and Win2D. The player uses a small WPF host and shares the Studio's skeletal geometry and pose evaluation.

For distributable Windows builds, run **Build.bat** from the repository root. The Studio portable folder and installer are in **dist**, alongside the regular Deskpet builds.

## Framework validation

Paint provides **Brush** (B), **Pencil** (P), **Eraser** (E), **Fill** (G), and **Eyedropper** (I). Use the size and hardness sliders, colour picker, and palette in the left sidebar. **Import art** (Ctrl+I) centres the image on the current frame or layer and scales it down to fit when needed. Use Ctrl+Z to undo and Ctrl+Y or Ctrl+Shift+Z to redo.

- Open `production/fixtures/skeletal.deskpet` and select **Right arm**. Pick **Base**, **Stripe**, or the hidden guide from **Paint layer**. Double-click the component or choose **Paint** to draw into that layer at its original resolution. Undo and redo use the document history. Close the paint window and choose **Save copy** to write a new .deskpet file. For a hand-drawn project, select an action and frame, then choose **Paint** to edit that frame. Undo and redo cover both painting and imports. **Save copy** embeds the edited art in the .deskpet file.
- Choose **Wave**, select the Right arm, and scrub **Frame**. Drag the elbow or wrist handle, or adjust **Upper angle** and **Lower angle**. The rig composites visible layers and bends them together. Choose **Set keyframe** to record the pose. The frame label starts at 1, while the file format starts at 0. The same undo history covers paint and keyframe changes.
- Open **Behaviours** in the skeletal timeline. Choose a trigger and clip, then choose **Assign** or **Preview clip**. Assignments share the document undo history. **Run pet** starts an independent desktop player from the current document state, including unsaved committed edits. The player follows **Awake**, **Inactive**, and **Input resumes**. Right-click it to play a clip manually or resume following activity. Typing and movement assignments can be saved and previewed ahead of their runtime integrations.
- Compare light and heavy pressure, fast curves, and immediate Undo stroke on a physical tablet. The active layer stays in Win2D during a stroke and transfers its pixels to the document when the stroke ends.
- Float and redock the action or component panel. Toggle Pin while docked. Reopen Studio to check that it restores the dock state, then select Restore layout to reset it. Try both windows on another monitor. Drag-docking and monitor recovery are still framework gates.
- Run the hand-drawn pet and close Studio. Move the pet, click through transparent pixels, and quit it from the context menu.
- Record pen sample-to-present latency, missed samples, startup time, and idle CPU and memory. Repeat on a clean Windows image. Compare the Studio and desktop renderers with the same saved pose.

## Reference files

The **sized.deskpet** test project includes an offset arm pivot, a custom bend, a hidden guide, relocated joints, and separate body, head, and hair scales. The geometry checks use the same project as the Python rendering tests. Only **hand-drawn.deskpet** and **skeletal.deskpet** ship as examples.

Run `python production/capture_fixtures.py` from the repository root to regenerate the reference files with the Python prototype. They include hand-drawn timing, layered skeletal art, expected assignments and poses, and reference RGBA hashes.

An initial Python check rendered 120 Wave samples per fixture. Skeletal compositing took 18.44 ms per sample on this development machine. Hand-drawn sampling reused an existing frame and finished below the measurement's 0.01 ms reporting resolution. These figures exclude window presentation and pen input.
