# Kantan Deskpet production plan

## Release objective

Ship one Windows application in which an artist can create a hand-drawn or skeletal pet, animate it, try its desktop behaviours, and send one editable file to another person. The recipient can run it without opening the studio. Use the current Python editor as the reference for artwork, project format, and expected behaviour.

Build the production version alongside the prototype. Start with Windows 11 x64 as the proposed test baseline. Confirm supported Windows builds, the minimum GPU, and the user's pen hardware during the first milestone. Budget for a solo developer with regular artist feedback. Commit to release dates after measuring the first complete editing workflow.

## What the user sees

| Place | Default view | Primary interaction |
|---|---|---|
| My Pets | Artwork thumbnails, pet names, Run, Edit, and New pet | New pet offers Hand-drawn 2D or Skeletal. Open file works in place. Add a copy makes a separate library file. Recovered work offers Resume editing. |
| Artwork, hand-drawn | Actions on the left, canvas in the centre, frames below | Select a frame and draw immediately. Duplicate, import, reposition, or reorder without leaving the canvas. |
| Artwork, skeletal | Component layers on the left, connected A-pose and paint bounds in the centre, properties on the right | Select a part to adjust its attachment, limb length, or head size. Double-click to paint its layers in a dedicated window. Hair follows the head. Reset full A-pose restores positions, rotations, and proportions in one undo. |
| Animation | Action list, character preview, timeline | Set frame holds for 2D. For skeletal pets, scrub poses, key two-segment limbs, enable Auto Key, and reset a frame pose. Preserve selection and playback position across workspace changes. |
| Behaviour | Trigger list, assigned action, interactive desktop scene | Select a trigger and press Test. Drag, hide, or resize mock windows and icons to reproduce a movement without rearranging the desktop. |
| Desktop player | Pet and transient feedback | Drag to pick up, double-click to edit, right-click for movement, action preview, switching pets, Companion, and quit. Companion opens Chat or Settings with clearly labelled API fields. |

Use consistent dock, pin, float, redock, and restore commands. Save layouts per workspace and recover floating panels after monitor removal. Give the canvas the available space when an inspector or timeline is unused. Use labelled workspace navigation, familiar Lucide icons with accessible names, tooltips, high-contrast selection and focus states, squared slider tracks and rectangular handles. Use the normal pointer in the studio and a dot with a maximum-radius ring over paint surfaces. Verify keyboard operation, pen operation, and readability at 100% and 200%.

## Code ownership

Use a single C# solution. Start with two executables and three shared libraries. Organise smaller features in folders until a real dependency or test boundary justifies another project.

| Project | Owns |
|---|---|
| Deskpet.Core | Pet document and versioned format, storage and recovery, undoable edits, clip evaluation, state rules, and deterministic movement against supplied desktop geometry. Headless tests run here. |
| Deskpet.Graphics | Win2D drawing, layer compositing, thumbnails, skeletal transforms and deformation. The studio and player share the character renderer. Allocate painting surfaces only in the editor. |
| Deskpet.Windows | Window geometry, monitor coordinates, transparent hit testing, Explorer icons, user activity, accessible text fields, speech, and credential storage. Return ordinary data to Core. |
| Deskpet.Studio | WinUI 3 library, editor shell, docking, selection, brushes, paint window, timeline, behaviour preview, and document commands. One document session owns the history across its windows. |
| Deskpet.Player | Lightweight startup, transparent pet window, playback, movement, Companion, and player preferences. The player can run after Studio closes. |

Keep the project model independent of XAML controls, GPU resources, and Windows handles. Use the same clip evaluator and movement controller in the test scene and on the desktop. Start player handoff with a project path. Run unsaved work from a temporary snapshot tied to the editing session. Route Edit pet back to its owning document when it exists, and offer Save As for an orphaned snapshot. Give user files one writer per session and detect external changes at save.

Use a supported .NET LTS, stable Windows App SDK, and compatible Win2D release. Pin the validated versions in the solution and CI. Record the docking and packaging choices with a short rationale. Review dependency updates in batches against the pen, desktop, and file compatibility checks. [Microsoft support lifecycle](https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core) · [Microsoft Win2D](https://github.com/microsoft/Win2D)

## Files, art, and privacy

- Capture reference projects before porting. Include layered components, asymmetric contact points, imported transparent art, custom actions, and 2D frame holds. Store expected pixels, key poses, state assignments, and timing beside the fixtures.
- Use the same .deskpet format in both editors. Accept 2D version 1 and Skeletal version 3 with complete animation settings and component geometry. Reject unsupported formats before editing.
- Default to the user's Windows Documents folder under Kantan Deskpet/Pets. Honour redirected folders and a custom library path. Embed imported pixels in the project. Keep thumbnails and crash snapshots in per-user local storage. Save via temporary file and atomic replacement. Test interrupted writes, simultaneous sessions, sync conflicts, recovery, and uninstall.
- Keep API configuration and speech preferences per user. Keep keys session-only by default and use Windows credential storage if the user chooses Remember. Keep cross-app typing preview opt-in and transient. Skip protected fields, clear on focus change or inactivity, and send only explicitly submitted chat to the configured provider.

## Production milestones

| Milestone | Deliverable | Exit test |
|---|---|---|
| 0. Baseline and fixtures | Capture the two reference pets, representative brush strokes, prototype timings and memory, and a labelled task list. Establish a Windows CI build and one-command developer launch. | Another checkout builds and runs. Both fixture pets open in 0.4.0 and their reference output is recorded. |
| 1. Prove the stack | One WinUI window, one dockable panel, one floating paint window, a Win2D pen surface, and a separate transparent player. Trial a maintained docking component against a small fixed-zone implementation. Assess maintenance activity, licence, keyboard support, DPI, persistence, and resize behaviour. | Draw on the actual tablet, undo immediately, move the panel across monitors, unplug one monitor, and click through transparent pet pixels. Launch on a clean Windows VM. Resolve any failures here before expanding the editor. |
| 2. First complete pet | Read a real skeletal pet, edit one component layer, undo and redo, key one joint, assign the clip to a trigger, save, run, and reopen. Wire Library → Studio → Player. | An artist paints a stripe across an elbow, bends it, runs the pet, and shares a working file. Selection survives the round trip. Independently launch the player with the studio closed. |
| 3. Authoring alpha | Finish both artwork workflows, palette, brush, pencil, eraser, fill, eyedropper, pressure handling, PNG placement, layer operations, frame operations, action management, loops and timing, rest-pose editing, and Auto Key. | Create a hand-drawn wave and a skeletal wave from blank starters. Undo a stroke, import, layer reorder, full pose reset, and Auto Key drag. Redo, save, reopen, and compare the results. |
| 4. Desktop behaviour alpha | Port sleep, wake, typing active and typing paused, manual overrides, pickup, drop, ride, walk, turn, climb, hop, icon inspection and perching. Preserve Stay here and Explore. Make behaviour assignments editable and testable. | Replay deterministic movement fixtures, then repeat on real windows and Explorer icons at mixed DPI. Minimise a supporting window and drag a perched icon. Confirm the pet releases or follows appropriately and the icon remains clickable. |
| 5. Companion and library beta | Finish local speech, spelling warnings, cross-app typing preview, address preferences, API chat and error handling. Finish thumbnail library, copy/import, conflict handling and recovery. | Test with normal and protected fields, an offline provider, an invalid key, cancellation, network timeout, forced editor termination, and a library synced externally. Verify private text and credentials stay out of projects and logs. |
| 6. Release candidate | Build a reproducible per-user installer with file association, dependency notices, versioning, and signing. Begin with the existing Inno Setup workflow and choose the .NET and Windows App SDK deployment mode using the clean-machine trial. | Install on a clean supported machine, open both old pet types, upgrade an earlier production candidate, recover an interrupted edit, uninstall, and reinstall. Compare pet files before and after. Verify signatures on the distributed binaries and installer. |
| 7. Production and servicing | Publish the approved build, user guide, known issues and recovery instructions. Keep a previous installer and a tested project-data rollback procedure. | A second person can build, package, and diagnose the release from the repository. A patch passes the same fixture, installer, and artist-workflow checks. |

## Performance and quality gates

During milestone 0, record hardware, Windows build, display scale, tablet driver, and dataset sizes so measurements are repeatable. Proposed initial targets for the reference machine are a 95th-percentile pen sample-to-present time within two display frames, no visible gaps in a rapid continuous stroke, and average idle player CPU below 1% over ten minutes with a stationary pet and optional sensors disabled. Measure sensor-enabled Explore separately. Record cold launch time, working set, and CPU for the player alone and with Studio open. Set firm budgets for those figures after milestone 1.

Keep the active painting surface resident and batch pointer samples. Commit one undo record per stroke. Test pressure curves, fast curves, immediate undo, sustained strokes, fill boundaries, transparent pixels and colour sampling against KantanPainter reference output. Exercise device loss and display changes with unsaved work. Compare decoded pixels exactly for storage tests and use documented tolerances for GPU-rendered edges.

On every change, build both executables and run headless document, undo, animation, movement, privacy and project round-trip tests. At each milestone, run a packaged smoke test and the short artist workflow on real hardware. Before release, include a long-running pet session, sleep/resume, monitor reconnect, Explorer restart, offline use, update and uninstall.

## Decisions and release ownership

The first review chooses the docking implementation, confirms the Windows support matrix, and sets performance budgets from measurements. The second review approves the artist workflow and any deliberate differences from the prototype. Use those results to size the remaining milestones and publish a calendar with explicit hardware-testing and bug-fixing time.

Arrange access to the actual tablet, mixed-DPI displays, a clean Windows image, and a publisher signing identity early. The 0.4.0 preview already has useful install and recovery checks, but public signing and clean-machine validation are outstanding. Audit the dependencies actually shipped in the C# release and any carried-over assets. Track the Python preview's Qt and Chromium notices separately if that preview continues to be distributed.
