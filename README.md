# Kantan Deskpet Version 0.2

Produced by Kingdom Pots with development assistance from Codex. Draw, rig and animate desktop pets in 2D or Skeletal. Open **Help → About** for software credits and **Third-party notices** for the bundled licence texts.

## Languages

Use the language selector in **My Pets**, **Settings → Language** in either editor, or **Language** on the desktop pet menu. Choose System default, English, Русский, 简体中文, 繁體中文 or 日本語. Studio shares the same preference. Separately launched processes read the preference at startup. Changing the interface language preserves project data, action identifiers, custom names, undo history, and spelling and voice preferences.

## Command line

Run the console executable beside the GUI executable or use `python deskpet.py` from source.

```powershell
Set-Location "dist/Kantan Deskpet"
./deskpet.exe --help
./deskpet.exe --version
./deskpet.exe --language ja 2D
./deskpet.exe --language zh_TW Skeletal
./deskpet.exe --edit "C:/Pets/My Pet.deskpet"
./deskpet.exe validate "C:/Pets/My Pet.deskpet" --json
./deskpet.exe info "C:/Pets/My Pet.deskpet" --json
```

The optional language override applies to one launch. Supported values are `system`, `en`, `ru`, `zh_CN`, `zh_TW` and `ja`. Without a target, the launcher opens. A project path opens desktop mode unless you pass `--edit`. The read-only commands validate the project through the editor loader. JSON returns the project format version, mode, actions and absolute path. The info command also reports file size in bytes. Exit code 0 indicates success, 1 invalid arguments, 2 a file access error, and 3 an invalid project. Use the stable JSON error code in scripts.

See [translation maintenance](translations/README.md) for catalogues and release checks.


## Windows preview build

Open **Kantan Deskpet.exe** inside **dist\Kantan Deskpet**. **My Pets** shows the pets in your library with artwork thumbnails. Select **Run** or **Edit**, create a new pet, or open a file in place. **Add a copy** imports a separate copy into the library. **Library folder** lets you choose a different folder from the default **Documents\Kantan Deskpet\Pets**.

Current `.deskpet` projects use version 1 for 2D and version 3 for Skeletal. Skeletal projects store each canvas size, pivot, and bend along with the artwork. Older Skeletal formats are unsupported.

Double-click the pet on the desktop to edit it, or pass `--edit "C:\path\to\My Pet.deskpet"` to the executable to open its editor directly. If a project changes outside Deskpet, saving offers to create a separate pet so you can keep both versions. Unsaved work is copied to a local recovery file about every 15 seconds. After an interruption, open **My Pets** and select the **Recovered** entry to edit it. Its first save asks you for a destination.

### Build all Windows versions

Install 64-bit Python, the .NET 10 SDK, and Inno Setup 6. Install the Python build dependencies once.

```powershell
python -m pip install Pillow PySide6 comtypes PyInstaller numpy
```

Run **Build.bat**. It runs the native compatibility checks and builds both portable editions and both per-user installers in **dist**.

| Edition | Portable launcher | Installer |
|---|---|---|
| Kantan Deskpet | `Kantan Deskpet\Kantan Deskpet.exe` | `Kantan Deskpet <version> Windows x64 Setup.exe` |
| Kantan Deskpet Studio | `Kantan Deskpet Studio\Deskpet.Studio.exe` | `Kantan Deskpet Studio <version> Windows x64 Setup.exe` |

Share the whole portable folder so its bundled runtime travels with the launcher. Studio uses the bundled **player** folder when you select **Run pet**. The installers can coexist and each adds a Start menu entry and a **.deskpet** entry in **Open with**. The build writes both installer hashes to `SHA256-<version>.txt`.

Share a saved pet as a single **.deskpet** file. Its artwork, animations, and state rules travel with it. Keep an original art file separately if you want to re-import pixels clipped during placement.

The pet library and recovery folder live outside the install directory. The Kantan Deskpet build includes dependency notices under **_internal/notices**, with the Lucide license beside its icons. Qt publishes additional notices for [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) and [Qt WebEngine](https://doc.qt.io/qt-6/qtwebengine-licensing.html).

## Window movement

Run a pet on the desktop and choose **Movement → Explore** from its right-click menu. Pick up the pet and release it above a window. It lands on an exposed top edge, rides the window as it moves, and drops when the edge disappears. The bottom of the monitor's usable area serves as the floor. **Stay here** pauses movement and is the default for each new session.

After landing on a window, the pet pauses and walks along the exposed ledge. Near the edge it can hop to a nearby ledge, climb up an exposed window side, climb down to a lower ledge, or turn back. It stands still on narrow ledges.

On exposed desktop space, the pet can approach an Explorer icon within reach of the floor and stop beside it. Drop the pet above an exposed icon to perch on its top edge. While perched, artwork below the ground contact point is clipped so the icon stays clickable. Assign an optional **Inspecting icon** action under **Behaviour → Manage all states**.

In either editor, open **Behaviour → Movement preview** to drop the pet onto a draggable platform. Enable **Show upper ledge** to test a climb. Drag the upper ledge down toward the lower platform's height to test a hop. Uncheck **Show platform** to test a fall. Use **Set ground contact** and click the pet's feet to set the landing point. **Auto contact** uses the bottom of the Idle artwork. Assign optional **Carried**, **Falling**, **Landing**, **Walking**, **Hopping**, and **Climbing** actions under **Behaviour → Manage all states**. Draw directional art facing right so Deskpet can mirror it when the pet turns left. Ground contact and action assignments save with the pet.

## Development launchers

Double-click **Run 2D.bat** or **Run Skeletal.bat**. Both launch the native Qt studio. On a fresh Windows Python installation, install the two dependencies once:

```powershell
python -m pip install Pillow PySide6
```

The command-line entry points are `python deskpet.py 2D` and `python deskpet.py Skeletal`.

Each command opens its own editor. Select **Desktop pet** to run the current action in a draggable, always-on-top window. Right-click the visible pet to pick an action. Double-click it to return to the same project. Save and Open use a local `.deskpet` project containing the artwork and its proportions or frames.

### Python tests

Install pytest once, then run the whole suite from the repository root:

```powershell
python -m pip install pytest
python -m pytest
```

The suite runs off-screen by default. Set `QT_QPA_PLATFORM=windows` first to watch the windows. You can still run a single file on its own, for example `python -B test_layout.py`. Run the Companion checks separately on Windows with `python -B test_companion.py`, because they use Windows spelling and speech.

## Workspace and painting

Use **Ctrl+Space** to start or stop playback. **Ctrl+Left** and **Ctrl+Right** step one frame at a time. In Skeletal, the diamonds under the slider mark saved keys. Click or drag anywhere on the track to seek. Hover over a shortened project name to see the full path.

Run `python -B test_layout.py` to check all four timeline positions, five languages and four window sizes. Set `QT_SCALE_FACTOR` before launching the test to check another scale.

Drag a panel title to any edge of its window, or drop it over another panel to group them as tabs. Double-click a title to float or redock the panel. Pin it to lock its position. Use **Panels** to reopen a panel or **Panels → Reset panel layout** to show everything in the default arrangement. Each editor and the separate component paint window remember their own layouts. Older panel arrangements reset once when you upgrade to this layout.

Brush (B), Pencil (P), Eraser (E), Fill (G), and Eyedropper (I) operate on the selected frame or component. Size controls the drawing diameter. Hardness adjusts the edge of the round brush and eraser. Click the colour button to open the picker, or choose a palette swatch. Use Ctrl+Z to undo and Ctrl+Y or Ctrl+Shift+Z to redo. The Edit menu and Paint tools panel also offer both commands.

The painting runtime bundles the stroke, contiguous fill, and colour-sampling implementations from the sibling KantanPainter repository. The existing Python project model handles frames, rigging, preview, and project files. To refresh the bundled JavaScript after updating Painter, run this from Deskpet with KantanPainter’s development dependencies installed:

```powershell
& ../KantanPainter/node_modules/.bin/esbuild.cmd paint/adapter.js --bundle --format=iife --global-name=DeskpetPaint --outfile=paint/painter-core.js
```

## Kantan Deskpet 2D

An action owns an ordered list of transparent 240 × 240 drawings played at five frames per second. Idle and Wave start with editable examples. Choose a frame to draw, erase, or import art. Duplicate a frame to preserve the silhouette while changing one feature. **Add action** starts with a blank drawing.

The **Timeline** groups action controls on the left and frame controls beside them. Use the arrows to step through drawings or press Play to follow the highlighted frame. Click a thumbnail to stop there and edit. Each thumbnail shows its frame number and duration. The time beside the frame counter is the total action length. Adjust **Hold** in 200 ms steps to change the selected drawing’s duration.

## Kantan Deskpet Skeletal

Select artwork or a joint on the canvas, or choose an item in **Components**. The **Inspector** follows the selection. Choose **Edit artwork** to paint the selected component.

**Stretch artwork.** Drag **Length** on an arm or leg, or **Scale** on the body, head, or hair. The original layer pixels stay intact. Hair follows the head and has its own relative scale. Enable **Move joints with body** to move shoulders and hips proportionally with the torso.

**Add drawing space.** Click the resize icon beside the component dimensions or choose **Resize canvas…** in Paint. Change **Width** or **Height** in pixels. The dashed line shows the original edges. The checkerboard shows transparency. Use **Pose** to see the result on the character, then **Apply**. For example, increasing a 67 px leg to 79 px adds 12 blank rows below the foot. All layers and actions share the new canvas. You can shrink empty margins, but the editor protects painted pixels on hidden layers too.

Under **Advanced**, use the nine arrows to choose which edge stays fixed. On a limb, drag the bend marker or adjust **Bend** to place the elbow or knee. Adding space above the root leaves the shoulder or hip in place. **Reset component** keeps the canvas and artwork. Use **Undo** to reverse a resize.

Drag a numeric property name left to decrease its value or right to increase it. Hold **Shift** for finer adjustment, or type a value in the field. One drag makes one undoable edit. In animation pose mode, **Auto Key** records the pose when you release the mouse. With **Auto Key** off, use **Set key** to keep the previewed pose.

Skeletal opens in an A-pose. Drag a shoulder or hip to move its attachment, or drag an elbow, knee, wrist, or ankle to adjust the rest pose. **Reset component** restores the selected component’s rig settings. **Reset full A-pose** restores all joint positions, rotations, and proportions in one undoable edit. With **Edit animation pose** on, drag the outer joints to pose the two bones at the current frame. **Reset frame pose** copies the project’s rest pose to that frame’s preview. Use **Set key** or **Auto Key** to save it. Idle, Wave, Sleep, Wake up, and Active start with editable keyframes.

**Components** lists the frontmost artwork first. Hair sits above the head, the head above the arms, the arms above the body, and the body above the legs. The right limb draws above the left when they cross. This order also applies to existing projects.

Double-click a component to open its **Paint** window. It shows the component at rest with its own canvas, paint tools, and layer stack. Switching components selects the top visible paint layer when available. Add, rename, reorder, hide, or remove layers. All visible layers composite into the rig preview. Painting, layer operations, and attachment changes share the project’s undo history.

### Drawing tablets

In 2D and Skeletal Paint, tip pressure varies Brush and Eraser diameter from 25% to 100% of **Size**, with a one-pixel minimum. Pencil and mouse strokes keep their selected size. Flip a supported pen over while using Brush or Pencil to erase temporarily. Use the pen tip to drag selections and transform handles. Hovering leaves the artwork untouched.

Run `python -B test_pen.py` for Qt tablet regressions and dispatch-to-pixel timings. These exclude driver and display latency. On an idle Windows x64 desktop with English controls and default docking, run `pwsh -NoProfile -STA -File tools/test_packaged_artwork.ps1 -FromSource -Pen` for Windows synthetic pen tests. Omit `-FromSource` for packaged Deskpet or replace it with `-Native` for packaged Studio. Use `-PackageRoot` to point to the parent of the installed application folders. Windows synthetic input here carries pressure but drops the inverted-tip flag. Check that gesture with a physical pen. Keep the test windows in front.

### Select, move and transform

Use **M** for a rectangular marquee or **L** for a freehand lasso. Shift adds to the selection and Alt subtracts. **Ctrl+A** selects the canvas, **Ctrl+Shift+I** inverts the selection, and **Ctrl+D** deselects. Brush, pencil, eraser, fill and Delete respect the selected area. In component Paint, Ctrl-click a Qt layer thumbnail or use Studio’s Select opaque pixels button to select painted pixels.

Choose **V** and drag to move the selected pixels or all the current artwork. Hold Shift to constrain movement to one axis or Alt to move a copy. Arrow keys nudge by one pixel, or ten with Shift.

**Ctrl+T** opens Free Transform. Drag a corner to scale proportionally, a side to stretch, the centre pivot to reposition it, or outside the box to rotate. Shift toggles the aspect lock or snaps rotation to 15° increments. Alt scales from the centre. Right-click for flips and rotations. Use nearest neighbour for crisp pixels or smooth interpolation for illustrations. Press Enter to apply or Escape to cancel. The canvas, joints, proportions and animation stay in place.

**Ctrl+I** imports artwork fitted to the canvas. **Ctrl+V** pastes an image from the clipboard. Position the preview before applying it. Use **Ctrl+C** to copy, **Ctrl+Shift+C** to copy merged, **Ctrl+X** to cut or **Ctrl+J** to duplicate to a new skeletal paint layer. A 2D frame has a single drawing surface.

**Ctrl+Shift+E** exports PNG artwork. Choose a frame, layer, visible layers or a cropped selection where available. Leave trimming off to preserve canvas margins. Exporting leaves project history unchanged.

Undo and redo cover strokes, imports, 2D action and frame edits, proportions, and saved keyframe changes. An Auto Key drag is one edit. History keeps up to 100 edits per open project.

## First comparison

| Trial | Task | What to record |
| --- | --- | --- |
| Hand-drawn wave | Add a Wave frame, change the paw, preview on the desktop, then double-click and revise it. | Time from first stroke to seeing the revision on the desktop. Does the frame order read at pet size? |
| Rigged wave | Paint a stripe across the right elbow, add hair, and play Wave. Lengthen the arm and resize the head. | Does the stripe stay continuous at the bend? Does the hair stay aligned? Record any repainting needed. |
| Repeat editing | Save, close, reopen, and change one detail in each pet. | Does the artwork, frame order, and proportion survive? How many steps does the second revision take? |

Use the same character for both trials. If the 2D wave is hard to time, test editable frame holds next. If the skeletal wave distorts the stripe, tune joint weighting before adding more motions. The comparison uses a fixed canvas and fixed layer order.

## State icon artwork

The white state icons are editable Kantan LogoMaker designs in `icons/state-designs`. To refresh their SVG exports with the sibling checkout, run the following in PowerShell.

```powershell
Get-ChildItem icons/state-designs/*.json | ForEach-Object {
    & ../KantanLogoMaker/kantan.cmd render $_.FullName -o "icons/states/$($_.BaseName).svg"
}
```

## Desktop activity and animation

Desktop pet mode follows the saved state assignments. It plays the assigned **Inactive** action after 15 seconds without input. When input resumes, it plays **Input resumes** once before checking for sustained typing. Three detected typing-key presses within 1.2 seconds trigger the **Sustained typing** action. You can assign a one-shot **Typing paused** action between typing and the **Awake** action. The pet uses input timing and transient key-down states and records no typed text. Its right-click menu lets you preview an action or resume **Follow activity**.

In both editors, use the controls on the left of the timeline to select, add, duplicate, rename, or remove actions. When the timeline is docked on either side, these controls move above the track. Open the picker below the animation name to assign one or more states. Each state uses one action. Click an assigned state again to restore its fallback. Required states fall back to **Idle**, **Typing paused** falls back to the awake action, and movement states use the current action. An animation can also stay unassigned. Choose **Behaviour → Manage all states** to edit the full list together.

Toggle **Loop** to repeat an action. One-shot manual previews hold their last frame. For 2D timing, select a frame and set its **Hold** in units of 200 ms. For Skeletal timing, set the clip length in frames at 12 fps. Delete any later keys before shortening a clip past them.

In Skeletal, select an action and scrub the **Animation timeline**. Drag an elbow or knee to rotate the upper bone, or a wrist or ankle to bend the lower bone. Click **Set key** to save the current pose, or enable **Auto Key** before posing. The key menu jumps to saved poses. Double-click a component to paint its rest artwork while keeping the pose visible in the rig workspace.

To try a custom state animation, duplicate **Active**, give it a name, edit its poses or drawings, and choose **Sustained typing** in the timeline’s state picker. Choose **Desktop pet** to test it. Action edits and rule changes share project undo and save with the project.

## Companion

Right-click the pet for **Open chat**, **Open Studio**, **Animations**, **Follow activity**, **Voice**, **Settings**, **Language**, **About** and **Quit pet**. The standard player also has **Movement** and **Typing preview**. Double-clicking the pet opens its editor. **Quit pet** leaves a separate Studio editor running. In the integrated editor, you'll be prompted to save unsaved work.

**Open chat** focuses a compact message bar. Press Enter or numpad Enter to send, Shift + Enter for a new line, or Escape to dismiss. The arrow button or Ctrl + E switches between the compact bar and the full conversation without losing your draft. Right-click the pet and choose **Close chat** to dismiss either view. Chat reopens compact by default.

### Compare the portable players

After building, run [Test Chat.bat](<Test Chat.bat>) in the repository root. It loads the same hand-drawn sample on the left in Kantan Deskpet and on the right in Studio’s player with both compact chatboxes open. This shortcut is for development and stays outside the installers.

Both players accept the following options after a project path. Use `--chat` for compact chat or `--chat-expanded` for the full window. Omit both for a pet without a chatbox. `--position X,Y` sets the upper-left corner in logical desktop coordinates. `--stay` starts the pet without automatic wandering. Studio’s player is stationary by default.

```powershell
& ".\dist\Kantan Deskpet\Kantan Deskpet.exe" ".\production\fixtures\hand-drawn.deskpet" --position 180,200 --stay --chat
& ".\dist\Kantan Deskpet Studio\player\Deskpet.Player.exe" ".\production\fixtures\hand-drawn.deskpet" --position 800,200 --chat-expanded
```

### Offline chat and speech

Try `/name Mochi`, `What's your name?`, `Call me Alex`, `Tell me a joke`, `What time is it?`, `Jump!` or `/help`. Rename the pet with `/name Yuki` or enter `/name` and answer the prompt. Use `/cancel` to leave the prompt. Offline conversations use built-in phrases in the selected interface language. Change **Personality** to vary greetings.

Replies appear in the chat history and in a floating bubble beside the pet. Enable **Read chat replies aloud** or **Speak replies** to use a Windows voice. Type `mute` or `unmute` to switch speech off or on. If you create clips named `Thinking` and `Talking`, the player can show them while waiting for an API response and displaying a reply.

Names and preferences are local to each edition and Windows account. They do not travel in shared artwork files. Save a new pet to keep its name. The Studio player uses the project path for identity, so moving the file can require naming it again.

### Optional AI chat

1. Open **Settings** in the Python player or **Chat settings** in Studio’s player.
2. Select **DeepSeek** and paste your API key. The endpoint and model are filled in. Other options include OpenAI, Gemini, Claude, OpenRouter, Ollama, LM Studio and custom OpenAI-compatible servers. Enter the installed model ID for a local server.
3. **Test connection** makes a short request without your conversation. The provider may charge for requests, including tests.
4. In the Python player turn on **Enable AI conversation**. In Studio’s player selecting a provider enables it. To return to built-in responses, turn AI off or select **Offline**.

Local commands stay on the device. AI requests send the current message, recent AI conversation, pet and user names and personality to the selected endpoint. Typing preview and desktop activity are excluded. Only HTTPS and loopback HTTP are accepted. Changing provider clears the key and AI context. Keys and conversations stay in memory for the session. **New chat** clears the transcript and AI context. If a request fails, the pet answers offline without forwarding your message elsewhere.

### Typing preview (Python player)

- **Typing preview** on the pet menu enables a small bubble beside the pet. It follows the focused editable field across supported Windows apps, displays recent changes, offers local spelling suggestions, and clears after about two seconds or when focus leaves the field. It uses Windows UI Automation, skips protected fields, and keeps the preview local and in memory. Enable it for the current Deskpet session. For the Windows reader, install `comtypes` with `python -m pip install comtypes`.

## Interface icons

Deskpet bundles a subset of [Lucide 0.468.0](https://github.com/lucide-icons/lucide/tree/0.468.0) for offline use. See the [Lucide license](icons/lucide/LICENSE). Hover over an icon to see its action and shortcut.
