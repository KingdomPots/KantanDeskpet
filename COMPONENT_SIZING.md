# Component sizing

## What the artist sees

The Inspector keeps **Length** or **Scale** visible. The **Resize canvas…** icon beside the pixel dimensions opens the same preview as the button in the component painter.

| What you want | Control | What happens |
| --- | --- | --- |
| Longer legs with the same drawing | Drag **Length** | The rig stretches the drawing along the limb. The source layers stay untouched. |
| More room to draw boots | **Resize canvas…** → increase **Height** | Transparent rows appear below the foot. The original drawing keeps its pixel dimensions. |
| A larger head or torso | Drag **Scale** | The whole component grows proportionally around its pivot. |
| Room for taller hair | **Resize canvas…** → increase **Height** | New space appears above the hair, keeping the hairline aligned with the head. |

### Example

Select a 24 × 67 px leg at 100%. Choose **Resize canvas…** and drag **Height** to 79 px. The preview shows 12 new transparent rows, with the previous edge marked by a dashed line. The leg still looks the same in the straight pose until you paint in those rows. **Apply** commits one edit. **Cancel** leaves the project untouched. **Edit artwork** opens the expanded area.

The preview displays the current stretch percentage. **Pose** shows the transformed result. To remove existing stretch, return Length to 100% first. Resizing never bakes the stretch into the source pixels.

## Resize canvas

- Show **Width** and **Height** in whole source pixels with draggable labels, linked to a checkerboard preview. Overlay the original outline, pivot and joint markers. Show the current pose alongside the flat drawing when space allows, or offer a **Pose** preview toggle.
- Start with a sensible fixed edge for each component. A small nine-point **Keep fixed** grid lets artists change which edges grow. Use one common pixel offset for all layers. Preserve the pivot's position on the character even when the grid choice changes.
- Allow removal of empty margins. If any visible or hidden layer would lose painted pixels, disable **Apply** and identify the affected layer. Leave destructive cropping to a separate future tool. Warn when a pose extends beyond the 240 × 240 pet frame.
- Keep the preview temporary. Enter applies, Escape cancels. Resizing applies to the component across all actions and never sets a key. Explain this in the dialog. Preserve the selected layer, visibility, ordering, and undo history.

## Placement rules

| Component | Default fixed point | Rig behavior |
| --- | --- | --- |
| Arm or leg | Top center | Keep the shoulder or hip fixed. Width grows to either side. Height grows toward the hand or foot. |
| Body | Top center near neck | Width grows evenly and extra height goes below the torso. Keep shoulder and hip positions fixed by default. Offer **Move joints with body** for proportional repositioning with a live preview. |
| Head | Bottom center at neck | Grow upward and sideways. Head scale still moves and scales hair around the shared neck pivot. Canvas changes leave the hairline in place. |
| Hair | Bottom center | Add room above the hair independently. Keep the parent head transform and allow an independent local hair scale around the hairline. |

For a limb, start with the existing halfway bend. Show the new elbow or knee location in the preview. Moving the bend can change a bent silhouette even when source pixels are identical. Offer a draggable bend marker under **Advanced** to keep the old crease in place. Store the bend as a distance from the root. Make the bone endpoints, hit testing, guides and painted bend use that same distance. Adding space above a root adds drawing margin there, without moving the joint. Prevent shrinking past a joint or creating a zero-length bone.

## File format and rendering

1. **Separate canvas geometry from transforms.** Skeletal version 3 stores each component's `geometry` as `[width, height, pivotX, pivotY, bend]` in source pixels. Static parts have a zero bend. Limb roots use scene attachments. Body, head and hair share the scene pivot (120, 100). Each dimension is 1–512 px, with a total budget of 4,194,304 pixels across all layers. The 2D format stays at version 1.
2. **Build one resize operation.** Allocate transparent layers at the new dimensions and copy pixels at an integer offset without resampling. Shift the local pivot by the same offset and keep its scene position fixed. The distance from each original pixel to the pivot stays constant. Derive previews from the original layers, avoiding repeated rounding or resampling. Limit dimensions and total layer memory before allocating. Keep the pet frame and scene coordinates independent.
3. **Connect the editors and renderers.** Replace fixed part sizes in image decoding, paint surfaces, rig rendering, thumbnails, hit testing and overlay math. Finish active strokes before resizing, refresh painter buffers and selection bounds, and include geometry and layers in one undo snapshot. Keep **Reset component** limited to transforms and pose so it cannot discard artwork. Translate every control, tooltip and warning.
4. **Verify before shipping.** Compare source RGBA pixels after growth, including hidden layers. Test odd and even widths, repeated grow and shrink, scale before and after resizing, straight and bent limbs, asymmetric attachments, hair alignment, both body joint options, clipping, Cancel, undo and redo, save and reopen, and matching Studio and Player renders. Stress the dialog in all supported languages and at high DPI.

The shared `production/fixtures/sized.deskpet` project exercises independent scales, an asymmetric arm, a custom elbow, hidden art and moved joints. Run `python -m pytest test_component_sizing.py` and `dotnet run --project production/Checks -- production/fixtures` from the repository root. The editor interaction and multilingual layout checks live in `test_workspace.py` and `test_layout.py`.
