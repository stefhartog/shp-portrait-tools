# SHP Portrait Tools user guide

> **Updated 25 December 2026** for the current Windows and Linux app. The text was checked against the code, not by
> retouching photographs. Crop & Expand and Patch Fill are now a separate app,
> [SHP AI Fill](https://github.com/stefhartog/shp-ai-fill), and are not covered here.

## Contents

1. [What the tools do](#1-what-the-tools-do)
2. [What must be set up first](#2-what-must-be-set-up-first)
3. [Your first portrait](#3-your-first-portrait)
4. [Understanding the controls](#4-understanding-the-controls)
5. [Sending and saving](#5-sending-and-saving)
6. [Processing a folder with Combine](#6-processing-a-folder-with-combine)
7. [Troubleshooting and help](#7-troubleshooting-and-help)

## 1. What the tools do

| Tab | What it is for | A good first use |
| --- | --- | --- |
| **Skin Mask** | Defines where the skin corrections apply and shows image analysis. A mask is a grayscale selection: white allows correction, black protects, gray allows some. | Check the selected person, skin coverage and scale before adjusting effects. |
| **FS & Tone** | Separates broad color/shading from fine detail. FS means *frequency separation*. Offers additional Blur, Directional Blur and hue-based Skintone Correction. | Compare **Original** and **Result**, then adjust one effect at a time. |
| **Dodge & Burn** | Adjusts local brightness differences through the shared mask, using one or two independently controlled bands of feature sizes. D&B is the short form in mix and diagnostic labels. | Start with Band 1 and adjust its **Strength**. |
| **Combine** | Combines the configured FS and D&B effects with separate mix sliders. Also contains local batch processing. | Balance the two effects and inspect **Combined**. |
| **Settings & Info** | Connection (Photoshop, PhotoCraft or Standalone), theme, interface size, skin-mask method, Photoshop pairing and read-only diagnostics. | Choose your connection and theme. |

The four skin tabs share **one loaded image and one settings bundle**. Switching
between them does not fetch another image or repeat its analysis. Settings hidden
in one tab still affect the other tabs.

**Nothing is sent to your editor just because you move a slider.** Get Image takes
a merged copy for processing; **Send Layers** is the deliberate step that changes
the fetched document. Keep your original photograph and save your document separately.

## 2. What must be set up first

If Tools is already installed, go to [Your first portrait](#3-your-first-portrait). Otherwise install it with the
[README instructions](../README.md#install), or on Fedora with the
[Linux guide](portrait-tools-fresh-linux-setup.md). The installer also downloads the models.

| Needed for | Requirements |
| --- | --- |
| Skin Tools | Windows 10/11 or Linux, and an NVIDIA GPU with at least 8 GB of memory and driver 580 or newer. CPU-only analysis is not supported. |
| Tray icon on GNOME | The AppIndicator extension. |
| PhotoCraft (optional) | PhotoCraft with agents turned on; see [PhotoCraft connection](../README.md#photocraft-connection). |
| Photoshop (optional, Windows) | Photoshop 28.0 and the Skin Tools Connector; see [Photoshop setup](photoshop.md). |
| Sony autofocus-point subject selection (optional) | ExifTool. |

Start Tools from the Start Menu (Windows) or app menu (Linux). Local files and batches need this desktop window; a
plain browser tab cannot open them.

## 3. Your first portrait

Start with one image, not a folder. The order below is a suggested learning
workflow, not a requirement to use every effect.

1. **Open Tools.** It starts on Skin Mask. If it shows a status page instead, start **Skin Tools** from the tray menu.
2. **Get the image.** First choose the connection in **Settings & Info**. With **Photoshop** or **PhotoCraft**, make
   the intended document active and click **Get Image**. With **Standalone**, Get Image opens a file chooser. Wait
   for analysis and previews. Cancelling the chooser keeps the previous work.
3. **Check the analysis.** In Skin Mask, inspect **Mask** and **Analysis** on the
   right. Analysis offers **faces & bodies**, **skin** and **structure** overlays.
   Check the intended person and make sure important areas are not unexpectedly
   excluded. Detection is a starting point, not a guarantee of correct coverage.
4. **Check the scale.** Open **Image analysis** and look at the stick figure. It is
   an average adult drawn at the size analysis estimated for the person in your photo;
   below it, **eye distance** is the same scale in pixels between the pupils (scale S).
   It lets size-based adjustments adapt to the photograph. If the figure is clearly
   too big or small for the person, correct it; see below.
5. **Try FS & Tone.** Compare **Original** with **Result** on the left.
   Start with the existing settings. Change one control, release it, then wait
   for the preview. Switch additional **Blur** or **Skintone Correction** off/on
   to understand its contribution. Leave Directional Blur off for this first pass.
6. **Try Dodge & Burn.** Keep Band 2 off initially. Adjust Band 1 **Strength** modestly and
   compare Original/Result. Judge the photograph, not the gray diagnostic layers.
7. **Balance in Combine.** Adjust **FS Blur mix** and **D&B mix** between 0 and 100%.
   Inspect **Combined**. To change an ingredient itself, return to its own tab.
   You do not need to Get Image again.
8. **Send it.** With an editor, **Send Layers** adds editable layers to the document you fetched. In Standalone,
   **Send Result** saves a numbered picture beside the original.
   Inspect the full-resolution result before treating it as finished.

### If the scale estimate is wrong

**Torso + head** is the automatic default for Open/Get and batch.
Analysis reports the face-led baseline when available for comparison. Manually
correct the current image scale if needed. Batch estimates each image
independently. See the [scale estimator guide](skin-tools-architecture.md#automatic-s-estimator)
for the cue weights, test calibration, and fallback rules.

Under **Image analysis**, scroll over the stick figure until it is about the size
of the person in the photo (the photo is next to it). Its joints sit where the yellow
pose skeleton's do (shoulders, hips, knees, ankles), and its two eye dots are exactly one
eye distance apart, so in close-ups you can match the eyes. Drag it to line it up if that
helps; only its size matters. The eye distance updates and the previews recalculate
once you stop scrolling. A dashed outline shows the automatic estimate, and **Auto**
goes back to it. Precision isn't needed: matching the head size is usually enough,
also for seated or leaning people.

This adjusts **scale only**. It does not rebuild the skin segmentation, change the
selected skin region, or repair Directional Blur's pose geometry, and it clears on a
new image load.

## 4. Understanding the controls

### Common habits

- Click a section heading to expand/collapse it. A section's switch enables its
  effect; collapsing the section is not the same as turning it off.
- Sliders update their number while dragged; image processing waits for release.
  Keyboard changes are briefly delayed to avoid processing every keystroke.
  Busy controls and navigation are temporarily locked; wait for completion.
- In skin previews, the mouse wheel zooms and dragging pans; the two panes stay
  synchronized. Double-click to fit again.
- Retouch previews start on **Result** (or **Combined**) at startup and after
  loading a new source; Skin Mask shows Original only. Hold **Ctrl + primary
  mouse button** in either pane to temporarily flip Original/Result. Release
  to restore the prior selection. Comparison is unavailable while processing,
  picking colors or using Skin Mask.
- **Settings & Info > interface size** makes the whole window larger or smaller.
- The preset selector has **Save**, **Save New** and **Delete**. Save overwrites
  the selected preset; Save New opens a name dialog. Cancel leaves presets
  unchanged, and an existing name requires confirmation before overwrite.
  A star means settings differ from that preset. This **Save saves settings,
  not a finished photograph**.

Skin presets include the whole shared mask/FS/D&B/Combine bundle, including
settings hidden in another tab. Switching tabs alone does not mark a preset
changed. Presets do not contain your image or save a document. The connection,
theme and skin-mask method are global settings, not part of a preset.

### Skin Mask: where corrections are allowed

**Skin mask** limits correction to detected skin, with exclusions for facial
features and off-color regions. **feather mm** softens its edge inward.
**Structure protection** reduces correction on folds, creases and contours.
**Light range** limits correction by brightness; **Color range** limits it to
colors near a picked hue and saturation.

To pick a range, click its small swatch button, then click the **Original**
preview. Picking a color enables Color range; it is unavailable before a color
has been picked. Check **Mask** after changing these controls: a narrow range
can exclude more skin than expected.

**Settings & Info > skin mask** chooses how the mask is made: **SAM 3**, the default when its add-on is
installed, or the older **Classic**, used without it. SAM 3 handles lace, swimsuits, turned heads and
tattoos better. A change applies from the next Get Image; see [MODELS](../MODELS.md#sam-3-skin-mask-birefnet--sapiens2--sam-3).

These are shared settings. If an effect seems absent in FS, D&B or Combine,
return here before increasing its strength.

### FS & Tone: color, detail and smoothing

**Frequency separation** splits the image into **Color** (broad color/shading)
and **Detail** (fine information). The **method** choices are **gaussian**,
**median** and **median fast**. Median Fast is an alternative calculation, not
an identical result with a speed switch.

The separation radius is calibrated to scale S. A larger radius moves more
image information into Detail. The additional **Blur** has its own size and
strength controls. Turning Blur off **does not turn frequency separation off**:
Color and Detail remain.

**Skintone Correction** adjusts hue, not a separate saturation correction.
Its **Center**, **Range ±**, **Softness** and **Amount** define the target hue
range and correction strength. Normal Load/Get estimates Center again; batch
processing instead keeps the captured setting fixed. Compare against Original
and reduce Amount if the change is excessive.

**Directional Blur**, off by default, smooths along selected limbs or the torso.
The side selectors refer to the **person's anatomical left/right**, not the
screen side. Camera-facing rows put anatomical right on your left.
Each pair/torso has Distance, Width, Taper, Strength, Feather and Start/End controls
(the endpoint control is labeled **region %**). Width is across the limb's axis;
torso Width is a percentage of the detected shoulder/hip box.
Use the **Region** preview to check actual masked coverage.

A gray unavailable selector is not necessarily a failure. Missing selected
regions are skipped, and their saved selection is retained for another image.
Hover the selector or its label for the geometry reason. If none are usable,
Directional Blur is bypassed while other effects remain available.

### Dodge & Burn: two bands, one shared mask

A band selects a range of feature sizes to correct. Use its size-range/taper
controls and gain graph to understand which sizes are affected, and **Strength**
for how strongly it acts. Band 1 starts enabled; Band 2 starts disabled.
Both analyze the original image, not each other's output.

Band 2 **invert** reverses its layer to enhance rather than reduce tonal
differences. **Layer blur**, **edge** and **tau** are shared advanced controls;
leave them alone until you understand the band adjustment.

**Important:** The **Band 1 (masked)** and **Band 2 (masked)** previews show
each band through the shared skin mask, with **8x contrast around neutral gray**
for visibility only. This does not change the result, saved image or sent
layers; neutral gray means no change. Band 2's preview can remain visible when
its contribution is off.

### Combine: judge the final mix

**FS Blur mix** scales only the standard Blur layer's opacity. For example, a
50% mix with Blur strength set to 80% gives 40% opacity. Color and Detail stay
fully separated even at 0%. Hue and Directional Blur keep their own strengths;
**D&B mix** controls the D&B layers. Both mixes start at 100%.

The right-hand **FS result** and **D&B result** show each configured ingredient
**before** these mixes, even when its mix is zero. Judge the mixed photograph in
**Combined**, not those ingredient previews.

## 5. Sending and saving

The connection you got the image with decides where it goes.

| Image came from | Button | What happens |
| --- | --- | --- |
| Photoshop or PhotoCraft, in FS & Tone, Dodge & Burn or Combine | **Send Layers** | Adds one editable **SkinTools** folder with the enabled ingredients to the fetched document. |
| Photoshop or PhotoCraft, in Skin Mask | **Send Layers** | Adds a grayscale skin-mask layer. |
| A local file (Standalone) | **Send Result** | Saves a numbered result beside the source and never overwrites. |

Local names are `_shpfs_001`, `_shpdnb_001`, `_shpcombine_001` or `_shpskinmask_001`; the number advances to avoid
overwriting. Results are 16-bit RGB PNG with the matching colour profile; the skin mask is a grayscale PNG. Read the
success status for the actual saved path.

Get Image again after changing the document's size or profile, or replacing it. Tools does not convert the
document's colour profile. If a send reports an uncertain result or a lost reply, **inspect the document before
retrying** to avoid a duplicate. A disconnected editor gives an error; it does not silently become a local export.

### What Send Layers adds

Color and Detail are direct children of the **SkinTools** folder. Enabled Blur, Directional Blur, Hue and D&B bands
sit in a **Corrections** subgroup between them, and the skin mask is attached to **Corrections**. Color and Detail
stay unmasked. Lower a layer's opacity or paint on the mask to soften the effect where you want.

Editable Combine layers can differ slightly from the Combined preview because of nonlinear hue adjustments, clipping
and rounding.

### Background preparation

After the previews settle, Tools prepares the full-resolution mask and layers in the background, so Send Layers is
quicker. The tab headers show the state: a circular arrow means queued or preparing, a check means ready, an empty
circle means not prepared, and an exclamation mark means unavailable or skipped. Hover a tab for details.

You don't have to wait for it: sending computes whatever is missing. Changing only the Combine mixes keeps prepared
layers; settings that change pixels, and a new Get Image, start again. Preparation is skipped when free memory is
low. Directional Blur is always computed when you send.

## 6. Processing a folder with Combine

First review one representative image and save a useful preset. Batch applies
the current settings; it does not decide the best settings for every photograph.

1. Set the connection to **Standalone**, then select **Combine** and open **BATCH PROCESSING**. It is hidden with an
   editor connection.
2. Choose **Choose source**, then **Folder** or **Images**. Selected images must
   come from one folder. Check the discovered image count.
3. Confirm ingredient settings and mixes before
   **Start Batch**. The run takes a snapshot of them.
4. Watch progress and errors. Check the output folder and successful results
   before considering the batch complete.

Folder selection includes direct JPEG/PNG/TIFF/WebP children, not nested folders.
Symbolic-link inputs are refused. Each image gets its own analysis, skin mask,
pose and scale-based FS radii. Other settings, including Hue Center, remain fixed.
An image without a usable detected scale fails rather than borrowing the editor's
scale. One image's failure normally does not prevent later images being attempted.

Output goes into a new numbered folder such as `shpcombine_batch_001` **inside
the input folder**. Results are flattened RGB16 PNG files, for example
`portrait_001.png`. One `preset.json` records shared settings and per-image
status/output information. Do not edit that file during the run. Same-stem
inputs, such as `portrait.jpg` and `portrait.tiff`, can collide; the later output
is reported as a failure rather than overwritten.

**Cancel** waits for a safe boundary; an in-progress calculation/save may finish
first. Completed files remain. The manifest records cancelled/failed items.
Batch does not contact an editor or replace your loaded image.

## 7. Troubleshooting and help

| Symptom | First checks |
| --- | --- |
| A status page shows instead of the tabs | Skin Tools is stopped or starting. Start it from the tray menu. |
| Get Image opens a file chooser instead of fetching from the editor | The connection is set to Standalone; change it in **Settings & Info**. |
| File chooser or batch source selection is unavailable | Use the Tools desktop window, not a browser tab. |
| Analysis fails on a new computer | Check the GPU and driver, then run the installer again; it verifies the models. |
| Effect is missing or too weak | Compare Original with Result or Combined, check effect switches and mixes, then the skin mask, light and color ranges, and the scale. Do not judge D&B strength from the exaggerated band previews. |
| Directional selectors are gray | Hover for the reason. Unusable regions are skipped; correcting the scale does not repair the pose. |
| The scale was marked low confidence | The measurements disagreed. Check the stick figure and correct it by hand. |
| Source or profile errors | Tools needs an opaque picture with ordinary (SDR) values; FS & Tone and Combine also need its colour profile. |
| PhotoCraft is not connected | Check that agents are on in PhotoCraft and a document is open; see [PhotoCraft connection](../README.md#photocraft-connection). |
| Photoshop is not connected | Open the Skin Tools Connector panel; see [Photoshop setup](photoshop.md). |
| Local saving fails | Check the reported folder, permissions and free disk space. |
| Closing the window did not stop Tools | It hides to the tray. Use **Show Tools** to return or **Quit Tools** to stop. |
| Work is gone after a refresh or restart | Unsent previews are not kept, and presets hold settings only. |

Use normal **Restart** only after dealing with work you want to keep. **Force Restart** is a last resort. Neither
stops or starts your editor.

### What to collect when asking for help

Read the visible status first. **Skin Mask > Image analysis > Log** holds analysis and operation notes;
**Settings & Info > Calculation timings** is separate and temporary. Log files are in
`%LOCALAPPDATA%\shp-portrait-tools\state` (Windows) or `~/.local/state/shp-portrait-tools` (Linux).

Report the version, operating system, tab and action, connection, exact error, and whether the problem repeats.
Remove tokens, personal paths and private image information before sharing logs.
