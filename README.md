# BoardLab 0.89

BoardLab is a Python CAD application for designing and editing symmetric surfboards. It represents a board as longitudinal cubic Bézier curves and transverse design sections, with one half of each section reflected about the stringer plane. The PySide6 desktop editor and the headless Python API share the same geometry model and editing controllers.

BoardLab is an independent implementation inspired by the functionality and workflow of Shape3D. It was developed without access to Shape3D’s source code. The project aims to match or improve on Shape3D’s usability, geometric control and editing flexibility.

BoardLab can open, edit and save unencrypted Shape3D S3DX files. Native saves retain standard Shape3D geometry alongside a BoardLab-specific XML extension. This arrangement is designed to let Shape3D read the edited geometry from the same file that BoardLab uses to restore its full editing state. BoardLab can also export a plain S3DX copy without the extension. See [Interoperability and validation limits](#interoperability-and-validation-limits).

BoardLab exports board geometry directly to native FreeCAD FCStd documents. These files can be opened in FreeCAD for further CAD operations, geometric analysis, CAM toolpath generation and CNC machining preparation.

The model uses millimetres. X is projected distance from the tail towards the nose, Y is lateral distance from the stringer and Z is height. Top (XY), Side (XZ) and Slice (YZ) are views of one design. An editable longitudinal projection determines the corresponding coordinate on every design slice. Where the slice owns that coordinate, the longitudinal projection is derived from the section data.

## Quick start

1. Install [Python 3.13](https://www.python.org/downloads/) with pip and virtual environment support. On Windows, include the Python launcher.
2. Choose **Code > Download ZIP** on GitHub and extract the ZIP, or clone the repository. Open a terminal in the extracted folder containing `main.py` and `requirements.txt`.
3. Run the commands for your system. They create a local Python environment, install the desktop requirements and start the editor.

**Windows (Command Prompt)**

```cmd
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

**Linux and macOS (Terminal)**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

4. Next time, run just the last command from the same folder. BoardLab opens an untitled copy of `examples/NFB-v4.s3dx`. Use **File > Save As** to save your own board.

**Optional FreeCAD export.** Run the pip command again with `requirements-cad.txt` in place of `requirements.txt`. The editor runs without Shape3D or FreeCAD. Linux and macOS support depends on the available Qt and CAD libraries for your system.

## Contents

1. [Model and runtime](#model-and-runtime)
2. [Editor controls and state](#editor-controls-and-state) · [Selection](#selection-and-navigation) · [Measured guides](#measured-guides-and-fitting) · [Fitting rules](#fitting-rules) · [Image underlays](#image-underlays)
3. [Coordinate ownership](#coordinate-ownership) · [Projection transitions](#projection-ownership-transitions) · [Tangent invariants](#tangent-ownership-invariants)
4. [Topology operations](#topology-operations)
5. [Geometric analysis](#geometric-analysis)
6. [Fin boxes](#fin-boxes)
7. [Export representations](#export-representations)
8. [Architecture and terminology](#architecture-and-terminology) · [Headless API](#headless-application-api) · [Rail edit](#rail-edit-through-the-model-api)
9. [Geometry engine](#geometry-engine)
10. [Rulers and measurements](#rulers-and-measurements)
11. [Native project format](#native-project-format)
12. [Shape3D exchange](#shape3d-exchange) · [Control codes](#tangent-and-control-codes) · [XML write policy](#standard-xml-write-policy)
13. [Fin geometry and XML](#fin-geometry-and-xml)
14. [FreeCAD and surface construction](#freecad-and-surface-construction) · [Export example](#headless-export-example)
15. [Source map](#source-map) · [Controller and view lifecycle](#controller-and-view-lifecycle) · [Fitting algorithm](#fitting-algorithm) · [Fitting without Qt](#fitting-without-qt)
16. [Troubleshooting](#troubleshooting)
17. [Verification and maintenance](#verification-and-maintenance)
18. [Code index](#code-index)
19. [References and release notes](#references-and-release-notes)

## Model and runtime

### Geometric representation

| Entity | Definition | Consequence |
|---|---|---|
| Longitudinal feature | A named curve such as Rail, with one corresponding anchor on each design slice | Top and Side projections can have different knot counts and X positions |
| Design slice | A stored transverse half-perimeter at a fixed projected X, ordered from Stringer top to Stringer bottom | Anchor positions locate features. Transverse handle vectors determine the shape between them |
| Intermediate section | A section evaluated at an X between design slices | Longitudinal curves supply anchor positions. The [interpolation algorithm](#interpolating-an-intermediate-slice) derives transverse handles |
| Calculated envelope | An extremum of the evaluated cross-section | The named Apex can lie inside the maximum half-width. The lowest point can lie off the bottom stringer |
| Measured guide | A physical coordinate pair used for comparison or fitting | Entering a measurement leaves the board geometry unchanged. Applying a fit replaces the working geometry in one undoable edit |

For a feature at station `x`, the two projections supply `(x, Y(x))` and `(x, Z(x))`. The corresponding Slice anchor is `(Y(x), Z(x))`. Identical anchor coordinates can produce different rail profiles, areas and volumes because the transverse handles are independent geometric data.

### Runtime dependencies and entry points

| Component | Dependencies and entry point |
|---|---|
| Desktop editor | `main.py` creates the Qt application and editor. `editor.py` is the compatibility entry point. Desktop settings use `QSettings("BoardLab", "BoardLab")` |
| Headless session | `boardlab.application.BoardLabApplication` owns the document, controllers and workspace. Core operations such as open, scale and undo run with the Python standard library |
| Desktop and numerical fitting | `requirements.txt` specifies PySide6 Essentials ≥6.10 and <7, NumPy ≥1.24 and SciPy ≥1.11 |
| FreeCAD export | `requirements-cad.txt` adds the OpenCascade Python bindings through `cadquery-ocp-novtk`. Export constructs FCStd data directly without launching FreeCAD |
| Development checks | `requirements-dev.txt` includes the desktop requirements, Ruff and mypy. Static analysis targets Python 3.10. Recommended runtime versions are Python 3.12–3.14 |

The repository root is the working directory for the commands and code examples. In the Windows CMD examples, `python` denotes the interpreter in the configured environment.

```cmd
python main.py
```

### Initial state and resources

| Resource | Role |
|---|---|
| `examples/NFB-v4.s3dx` | Startup and Reset read this file afresh. Changes to its geometry appear on the next launch or Reset. Other example files are ignored |
| `boardlab/io/blank.xml` | Standard XML template for boards without retained source XML |

`BoardLabApplication()` loads the startup board and selects the middle slice. Direct construction of `Board()` creates the separate [model template](#template-and-model-assumptions). The two initial geometries differ.

### File commands

| Action | Shortcut | Effect |
|---|---|---|
| Open board | Ctrl+O | Reads the standard geometry and uses a compatible, intact BoardLab snapshot when present |
| Save S3DX | Ctrl+S | Saves both representations in one document |
| Save S3DX as | Ctrl+Shift+S | Chooses a new project destination |
| Import standard geometry only | Ctrl+I | Deliberately ignores native editing data |
| Export plain Shape3D copy | Ctrl+E | Writes the standard representation without the BoardLab extension |
| Export FreeCAD | File menu | Writes a separate FCStd document |
| Preferences | Ctrl+, | Changes display, measurements and the interpolation method for automatic Top and Side curves |

After **Open board** or **Import standard geometry only**, a single warning lists up to ten geometry findings. It flags adjacent slices or Top and Side control points less than 0.1 mm apart along straight X, incoming handles pointing right or outgoing handles pointing left in those views, and consecutive points at exactly the same position on an interior slice. Tail and nose sections are excluded from the last check because features often meet there. Slice and point numbers start at 1. Close slice pairs are reported once across curves. The checks make no changes.

### Document state and persistence

| State | Storage and restoration |
|---|---|
| Interoperable geometry | The standard `Board` element contains the Shape3D representation. Standard import ignores the native extension |
| Native editing state | The sibling `BoardLab` element uses schema 3. Its model includes feature IDs, slices, projections, permissions, relative handles, tangent ownership, hardware, measured guides and curve styles |
| Document path | Startup, Reset, plain import and recovery produce a document without a native save destination. The first Save requests one |
| Session state | Preferences, history, visibility, clipboard contents and comparison geometry remain outside the native model |

If you reopen the current file with unsaved changes, **Save** opens the version you just wrote. **Discard** loads the version on disk. **Cancel** keeps your edits and undo history.

**Reset** cancels any active drag and starts an unsaved copy of the startup board. Undo and redo across Reset restore each board’s filename, save destination, curve styles and saved outline. If you saved or exported the new board over the old file, undo restores the earlier geometry without a save destination. Ctrl+S then asks where to save it.

A metadata or geometry change inside `Board` can invalidate the native snapshot. Scene changes outside that element leave the board digest unchanged. A rejected snapshot produces a warning and a standard-geometry import. Visual agreement alone cannot establish preservation of IDs, passive controls, tangent ownership or styles. See [validation and recovery](#validation-recovery-and-disk-writes).

[Back to contents](#contents)

## Editor controls and state

### Measured guides and fitting

**Guides…** manages measurement sets, curve residuals and fit previews. Table headers use the active set’s units, initially the board units. **Show** controls visibility separately in Top and Side. **Show Upper** and **Show Lower** apply across the document’s design slices. Hidden measurements remain available to the table, CSV export and fitting. Visibility changes preserve a pending preview.

Ordinary crosses are yellow in Top, Side and Slice Upper, and orange in Slice Lower. The Slice selector uses the same colours. Visible crosses remain on the canvas after the dialog closes. **Edit points** enables canvas placement, dragging and keyboard nudging.

| Tab | Columns | What the fitter uses |
|---|---|---|
| Top | X, Y | One set of Apex half-width measurements |
| Side | X, Z | Separate sets of heights for Stringer bottom and Stringer top |
| Slice | Y, Z | One Upper set and one Lower set per design slice. Select the design slice to fit. The two surfaces meet at its single Apex |

**Set identity.** The Top set belongs to Apex. Side has independent Stringer bottom and Stringer top sets. Each design slice has its own Upper and Lower sets. **Fit both** combines only the current slice’s two surfaces.

**Target changes.** The active Side target determines the table, visible crosses, errors, ruler and fitting anchors. A target without measurements has one empty entry row. Switching targets restores the corresponding set, clears the selected cross and discards any pending fit. **Clear** and **Paste** affect the active set.

| Input | Effect |
|---|---|
| Final empty row or **+ Row** | Starts a coordinate pair. Tab advances to the suggested second coordinate |
| Row selection | Identifies the corresponding canvas cross |
| Arrow keys with canvas focus | Nudge by 0.1 mm, Ctrl by 0.01 mm, Shift by 1 mm |
| Delete or Esc | Delete removes the selection. Esc cancels an unfinished gesture |
| **Undo points** and **Redo points** | Operate on measurement history. A drag or import is one edit |
| Ctrl+Z and Ctrl+Y | Follow recent measurement edits while Guides is open. After a fit is applied they operate on board history |

#### Measurement placement

With **Edit points** enabled, a left-click in empty canvas space adds a measurement to the visible active set and selects the corresponding row, including in sorted tables. A press on a cross starts a drag. The Slice selector determines the active surface. Shift+click in Top retains its scan function. Disabling point editing restores normal geometry picking.

**Top and Side.** X is clamped to the interval from zero to projected board length. The measured Y (Top) or Z (Side) is retained. Each target accepts one interactive measurement at each end. A repeated click leaves the existing value unchanged. The ordinate remains editable. Moving the point inward releases the endpoint. The stringer ruler displays the corresponding distance along the rocker.

**Slice.** The outer boundary is the widest point of the entire section, including a folded rail that extends beyond the named Apex.

| Y entered or clicked | Upper | Lower |
|---|---|---|
| `min`, zero or below | Snap to Stringer top | Snap to Stringer bottom |
| Between stringer and maximum width | Independent yellow measurement | Independent orange measurement |
| `max`, maximum Y or beyond | Shared red measurement at the chosen Z | Same shared red measurement |

A stringer snap completes the row and locks both cells until an inward drag. The single outer measurement appears in both tables and is drawn once in red whenever either surface is visible. Further clicks beyond the boundary leave it unchanged. A vertical drag or a Z edit in either table updates both rows. An inward drag transfers the point to the active surface and releases the shared position. Delete removes the shared point from both tables. Each gesture records one guide edit.

#### Coordinate suggestions

Tab, Enter or focus in the second cell requests the current curve ordinate. The selected suggestion can be overwritten. Leaving the cell accepts the value. Tab or Enter skips the read-only error column and advances to the next entry row. Editing one coordinate preserves the other except at a Slice stringer snap.

| View | First column | Suggested second column | What `max` means |
|---|---|---|---|
| Top | X | Y of the selected editable projection | Nose X on the selected ruler |
| Side | X | Z of the selected editable projection | Nose X on the selected ruler |
| Slice Upper | Y | Highest Z on the upper surface at that Y | Maximum section Y |
| Slice Lower | Y | Lowest Z on the lower surface at that Y | Maximum section Y |

The first column accepts case-insensitive `min` and `max` for zero and the applicable limit. Tab after `max` in Side displays the nose height. A second Tab accepts the full-precision suggestion, independent of fractional display rounding. Spreadsheet and CSV inputs require numeric pairs.

Suggestions always sample the working board, even while a pink preview is visible. Adding the pair discards that preview. For a folded rail, the geometric maximum Y can lie beyond the named Apex. For interior entries BoardLab searches only the selected surface, including when **Fit both** is on. If there is no intersection, the second field stays blank for manual entry. An imported longitudinal measurement outside the board disables **Preview fit** until corrected or removed.

#### Ruler conversion and reinterpretation

**X along stringer** applies separately to Top and each Side stringer. Select it for measurements taken along the bottom rocker. Clear it for horizontal distances measured on a bench. An empty set changes immediately. When the active set contains measurements, choose what should remain fixed.

| Choice | Cross positions | X readings | Guide undo |
|---|---|---|---|
| **Recalculate X values** | Stay fixed | Converted to the new ruler | Display change only |
| **Keep X values** | Recomputed from the original readings under the new ruler | Stay fixed | One edit restores the previous positions and ruler |
| **Cancel** | Unchanged | Unchanged | No change |

For a 1,000 mm rocker measurement imported as projected X, enabling the stringer ruler with **Keep X values** retains the 1,000 mm reading and moves the cross to the corresponding projected position. **Undo points** reverses the correction. Either accepted choice discards a fit preview. Cancel preserves it.

Ruler choices belong to the current session and reset to projected X on opening a board. The native file stores the actual projected coordinates. Changing the guide ruler leaves the main editor ruler, the other measurement set and the board geometry alone.

#### Spreadsheet and CSV exchange

**Export CSV** writes Top, both populated Side targets and every populated slice surface to one UTF-8 file, even when the active table is empty. **Import CSV** replaces only the sets present. For example, importing Stringer top leaves Stringer bottom, Top and all Slice tables untouched. The TargetCurve column distinguishes the two Side sets. One **Undo points** reverses the entire import, including the restored ruler, units, target and slice selection. A malformed row, inconsistent settings, unavailable target or conflicting Slice positions rejects the file before any change. An empty export cannot overwrite an existing file.

Each row carries its measurement context. A subset of rows with the original header is a valid partial import. The following records include two projected stations at X = 900 and 1200 mm.

```csv
View,Surface,Units,XAlongStringer,TargetCurve,X,Y,Z
Top,,mm,False,Apex,500,184,
Side,,cm,True,Stringer bottom,50,,2.4
Side,,mm,False,Stringer top,500,,82
Slice,Upper,mm,,,900,100,51
Slice,Lower,cm,,,90,10,0.4
Slice,Upper,mm,,,1200,100,47
```

- Supply X and Y for Top, X and Z for Side, and X, Y and Z for Slice. Leave unused fields blank. Keep settings consistent within each set. Use decimal points and commas as field separators.
- **Units** accepts `mm`, `cm`, `in` or fractional-inch display codes such as `in/64` (denominators 8, 16, 32, 64, 128 or 256). File values use decimal readings even for fractional display. Imported units apply to that set for the session. Changing the main display units clears imported unit overrides.
- **XAlongStringer** is True for bottom-rocker distances and False for projected X. Each longitudinal set restores its own checkbox and editable **TargetCurve**. Import uses the receiving board’s bottom rocker to convert distances. Use the same geometry to reproduce projected positions.
- **Slice X** is projected distance from the tail in the row’s units, independent of the stringer ruler. Each distinct X identifies a station, with either or both surfaces present. In the example, 900 mm and 90 cm specify the same slice. Import selects the exact station when present, otherwise the nearest existing station. A midpoint goes to the smaller X. The editor selects the first imported slice. A brief notice shows the first nearest substitution in mm. Two different positions mapping to one design slice cause the entire import to be rejected to protect both sets. Duplicate coordinate pairs within a set also reject the input. No slice is created and Y and Z remain unchanged. Older CSVs with a separate `SliceX_mm` field remain readable. Importing one surface can change the selected station while leaving the other surface’s coordinates untouched.
- Imported and pasted measurements retain their supplied coordinates. Snapping applies to interactive entry. Only exact Slice stringer matches lock. The two surface sets store matching rows for the shared point. Conflicting heights at maximum Y in one CSV are rejected. The shared marker is determined from the current width, so recheck it after changing the outline.

**Two-column files and clipboard.** Paste or Ctrl+V replaces just the active table. Ctrl+C copies selected rows as pairs. Import CSV also accepts plain numeric pairs in the active units and ruler. Separate columns with commas, tabs or semicolons. An optional header must match the axes. Parenthesised pairs such as (0,60), (300,25) also work.

After a successful export, the status line briefly shows the saved filename. A failed export opens a **CSV export failed** warning. Click **OK**, close the file in Excel if necessary, then retry or choose another writable destination. The writer stages the CSV in a temporary file and reports success only after committing it.

Example Side measurements in mm for trying the controls on NFB-v4 are synthetic.

```csv
X,Z
0,60
300,25
800,2
1200,8
1500,30
1800,100
1839.75616,111
```

#### Sorting measurements

Click **X**, **Y**, **Z** or **Error (mm)** to sort from smallest to largest. Click the same header again to reverse the order. The arrow marks the active column and direction. Each set remembers its own sort while the Guides window is in use.

- Coordinates and error move together. Row numbers always run 1, 2, 3… from the top. The entry row stays last, including while the second coordinate is pending.
- The comparison uses the full numeric values before display rounding, including negatives and fractional inches. Equal values keep their measurement order. Missing errors stay below numeric ones.
- Clicking a cross selects the matching row. Editing a sorted value can move its row. **Delete** acts on the selected measurements. Ctrl+C and **Export CSV** follow the visible order for the active table. Other sets export in measurement order.
- Sorting leaves the measurements, undo history, saved project order and solver input unchanged. It preserves a pending preview. When errors change after preview or cancellation, an active error sort updates with them.

#### Fitting rules

Choose the curve or slice and the measurements to use. BoardLab determines which variables can change. These rules apply during fitting. Normal manual editing still uses the [editor constraints](#constraints-and-direction).

| View | Adjustable anchor coordinates | Fixed positions |
|---|---|---|
| Top | Apex Y including tail and nose | Every projected X |
| Side | Selected stringer Z including tail and nose | Every projected X |
| Slice | Z of intermediate controls including Apex unless Side owns it | All Y, both stringer anchors and all anchors on tail and nose slices |

**Key measurement anchors.** In Top and Side, the tail is green and the nose is blue. In Slice, Stringer top is green and Stringer bottom is blue. The shared Slice Apex is red. Anchor crosses are slightly thicker and their table rows use matching bold text. Preview fit stays disabled until the required measurements are present. The dialog lists missing anchors. The same checks apply to scripted fits.

| Fit | Required measurements |
|---|---|
| Top or Side | Tail at X = 0 and nose at X = board length in that view |
| Slice Upper | Stringer top and shared red Apex |
| Slice Lower | Stringer bottom and shared red Apex |
| Fit both | Both stringers and the shared red Apex |

Use `min` and `max` to enter exact boundaries without rounding. A Slice stringer measurement must match both coordinates of its current anchor. Dragging the red cross inward removes the shared Apex measurement and disables fitting until a shared measurement exists again. Hidden measurements still count.

**Measured points stay fixed.** The required measurements participate in the fit with the other readings. Smoothing can leave some error at an anchor. Fitting never adds or removes controls. Inspect both ends and the resulting thickness before applying.

**Tangents.** Continuous handles share a direction with independent lengths. Existing Angular handles may rotate separately. Fixed angles stay fixed. Slice Apex handles remain vertical. Single stringer arms can change angle and length during Slice fitting. A horizontal stringer arm that tilts becomes Angular. You can adjust the slope in Slice after applying the fit.

**Slice scope.** Upper or Lower fits one surface. Only its own Apex handle can change length, but moving Apex Z affects both surfaces. **Fit both** uses both sets and counts the shared red point only once. The shared point contributes to the fit like other measurements and need not be matched exactly. Enabling a Side projection fixes that feature's Z in Slice even if the projection is unavailable for automatic fitting.

**Smoothness α** ranges from 0.00 to 1.00 in steps of 0.01. The default 0.50 gives the same smoothing as the previous default λ of 0.1. Move towards **Accuracy** for closer agreement or **Smoothness** for less curvature variation. The midpoint is a strength setting, not a percentage of error. Set zero for measurement error alone. Increase it to reduce sharp changes in curvature. Inspect the ends and sparse regions as well as the error figures.

#### Preview and apply

| Operation | Preconditions and state transitions |
|---|---|
| **Preview fit** | Requires the selected set’s key anchors and in-range projected X values. Starts a calculation on a detached board |
| Calculation | The editor, table, surface selector and smoothing controls are locked. A wait cursor and progress bar indicate activity |
| Preview result | Pink geometry overlays the working curve. Table errors refer to the candidate. The summary reports original and candidate RMS and maximum absolute errors in mm. An iteration-limit result is flagged |
| **Apply fit** | Commits one board edit. Ctrl+Z restores the previous geometry and Ctrl+Y reapplies the fit |
| **Cancel preview** or dialog close | Discards the candidate without modifying the working geometry. Both cancellation and application retain the measurements |

Changing a measurement, geometry, target, slice, surface scope or smoothness discards the preview. Preview again to see the effect of the change.

| Error column | Meaning in mm |
|---|---|
| Top | Fitted half-width minus the absolute measured Y at the measured X |
| Side | Fitted Z minus measured Z at the measured X |
| Slice | Nearest distance to the selected half-profile. For the red point, distance to the named Apex or, on a folded rail extending beyond it, the widest point |

Top and Side errors are signed. To find excursions on both sides of zero, inspect each end of the sorted error column. The maximum in the summary uses absolute values. With **Fit both**, the summary includes both surfaces and the table shows only the selected surface.

**Persistence.** Native Save stores measurements in millimetres. The board GuidePoints block stores Top, Stringer bottom (`Side`) and Stringer top (`SideTop`). Older files have a single unlabelled Side set, which opens as Stringer bottom. Each Slice stores its own optional GuidePoints block. Old files lacking a station assignment load their shared pair on the middle design slice. They affect the unsaved-change check. Scaling the board leaves measured coordinates unchanged. Loading another file replaces the measurements with that file's sets. Sort direction, smoothness, residuals and unapplied previews stay outside the project. Plain Shape3D and FreeCAD exports include the applied geometry only. Along-stringer input is converted to projected X against the current rocker at entry. Subsequent rocker edits can change the displayed along-stringer reading at that fixed physical X.

### Image underlays

**Images…** stores one underlay per projection. **Load…** replaces the current image only after successful decoding. Supported formats include WebP, PNG, JPEG, BMP and TIFF with the supplied Qt configuration.

Placement uses the full image rectangle, including margins. Top and Side assume tail left and nose right. Slice assumes a full-width section with the deck above the bottom.

| View | Initial placement and Reset placement |
|---|---|
| Top | Fit to projected length from tail to nose and centre on Y = 0 |
| Slice | Fit to the current design slice width, centre on Y = 0 and place the lower edge at its bottom stringer. A zero-width tip uses the board width |
| Side | Fit from tail to nose and place the lower edge at Z = 0 |

Loading an image or clicking its view button activates **Edit on canvas** if visible. The gold rectangle marks the active image. Drag inside to move. Drag a corner to resize proportionally about the opposite corner. Drag an edge to stretch one dimension with the opposite edge fixed. The mouse wheel zooms and the middle button pans. **Esc** or right-click ends editing and cancels an unfinished drag. Uncheck **Edit on canvas** or click **Done** to leave the image visible while editing board points. Adjustments take effect immediately.

- Use the arrow keys with the active canvas focused, or hold a Nudge button. Each step is 1 mm, Ctrl gives 0.1 mm and Shift gives 10 mm.
- Centre values use physical plane coordinates. X is projected from the tail even with the stringer ruler enabled. Inch inputs use decimal inches. **Link width and height** preserves the current proportions during numeric sizing. Edge drags always stretch a single dimension.
- **Rotation** in Side turns the image around its centre in 0.1° steps. Positive angles raise the nose. Side exaggeration applies after rotation.
- Adjust opacity independently from 0 to 100%. The default is 35%. **Ctrl+Space** hides or reveals the group and remembers each **Show** setting. **Space** controls the ghost separately.
- Switching slices or scanning with Shift-click keeps the same Slice image at the same physical coordinates. The camera can still move or zoom. **Reset placement** fits the image again using the current board or slice, clears its rotation and retains its opacity.
- **Remove** clears one view. **Remove all** clears the group. Images survive opening, resetting or scaling the working board during this session. They stay outside board undo, S3DX and CAD files. Reload them after restarting BoardLab.

### Ghost reference geometry

| Operation | Behaviour |
|---|---|
| **Ghost… → Load ghost…** | Reads an unencrypted S3DX reference. A successful replacement starts with zero translation and rotation. Cancellation or failure preserves the existing reference |
| Appearance | Defaults to RGB (132, 140, 147), 0.7 pt and 50% opacity. **Show Top** and **Show Side** filter longitudinal curves independently. Slice displays the complete reference section where available |
| Space | Toggles the reference in all views, including during scanning. **Unload ghost** releases the reference and disables the shortcut |
| Translation | Dragging a reference line changes X/Y in Top or X/Z in Side. Working controls have picking priority. A selected line accepts arrow nudges of 1 mm, Shift 10 mm or Ctrl 0.1 mm. Esc cancels the drag or clears selection |
| Rotation | Pitch about the bottom stringer at half the original projected length. Translation carries the pivot. Positive angles raise the nose. Input range −180° to +180°, two decimal places, 0.1° arrow increment |
| Rotation preview | Only Side previews pitch. **Done** applies it to all views. Esc or closing the dialog discards pending pitch. Other settings take effect immediately |
| **Reset position** | Clears translation and rotation. Committing 0° separately preserves translation |

Reference geometry, pose and appearance persist across document changes within the session. They are excluded from board history and exports. The grey saved outline works independently of the Ghost board.

**Rotated sections.** Slice intersects the pitched reference at the working station or scan X. Near the ends the intersection may be partial or empty. Side uses rotated Bézier geometry. Top and Slice use numerical approximations at nonzero pitch and the original evaluators at zero pitch.

### Board and ghost scaling

**Scale…** links percentage and target length independently for the board and ghost. The ghost row requires a loaded reference. Percentage input accepts two decimal places with a 0.1 percentage point arrow increment. Each row has an independent reset.

Length input uses the active unit and length basis. Inch modes accept mixed fractions such as `77 3/4`. Explicit `6' 5 3/4"` and `77.75"` both represent 1974.85 mm in any mode. A rotated reference uses its design length before rotation.

| Length display | Arrow increment |
|---|---|
| Millimetres | 1 mm |
| Centimetres | 0.1 cm |
| Decimal inches | 0.05 in |
| Fractional inches | One step at the selected fractional precision |

The percentage displayed after a length edit rounds to two decimal places. Apply uses the full ratio of target length to original length. The feet and inches in brackets are a rounded reference. An invalid target disables Apply until the row is corrected or reset.

| Control | Meaning of 100% | What happens on Apply |
|---|---|---|
| Board | Working size when the dialog opened | Changes the editable design and adds one undo entry if the size changed |
| Ghost | Original size from the loaded file | Updates the session reference while keeping the current rotation and XYZ offsets |

Gold curves preview the proposed working size over the existing board. The ghost previews at its own colour and opacity if visible. The camera stays fixed during preview, so large increases can move the tips off screen. Dimensions use the active display units and length convention. The width and thickness follow the same sample convention as the board summary. At 110% the lengths grow by 10%, area grows by 21% and a 30 L board becomes 39.93 L.

**Apply** or Enter accepts both rows. **Cancel** or Esc discards both previews. Reset changes only its own row to 100%. Ctrl+Z restores the complete working board before scaling, and Ctrl+Y reapplies it. Ghost-only adjustments and unchanged sizes leave the undo and redo stacks untouched. Reopening Scale starts the working board at 100% of its new size. Two successive 110% board edits produce 121% of the starting size.

All geometry scales uniformly about XYZ zero. This includes rocker, stations, active and locked projections, transverse curves, handles and recognised fin-box positions and dimensions. Check the scaled box dimensions against the physical hardware before machining. Angles, dimensionless parameters, IDs, line styles and edit permissions stay unchanged. Unrecognised Shape3D objects retained only in the source XML are outside the scaling operation.

### Selection and navigation

| Control or input | Effect and constraints |
|---|---|
| Left-click an anchor or handle | Selects the arrow-key target, marked by a gold ring. A dashed grey ring denotes a locked anchor. The inspector identifies the selected part and permitted axes. Handles can remain editable on locked anchors |
| Control point list | Selects an anchor by identity even when markers overlap. Incoming handles are green, anchors red and outgoing handles blue |
| Right-click a point, **Edit coordinates** | Opens coordinate entry in the current display units. Enter or Tab commits a field |
| Arrow keys | Request 0.1 mm per keypress, 0.01 mm with Ctrl or 1 mm with Shift, independent of zoom and units. Angle constraints project the displacement onto the permitted line. Display rounding can conceal small changes. Each keypress is undoable |
| **Show** | Toggles a Top or Side projection together with its markers and handles. Slice geometry and editing permissions are unaffected. Stringers appear only in Side among the longitudinal views |
| **Edit** | Assigns coordinate ownership and reveals the curve in that view. Dimmed boxes indicate fixed settings |
| Station line away from anchors or design slice list | Selects a slice. Only the positive half is editable. Reflections are previews |
| Longitudinal anchor operations | Insertion at a specified X preserves the curve. Removing an interior anchor refits the two inward handles and can change the shape. Endpoint X coordinates stay fixed |
| Wheel, middle drag, divider drag | Zoom about the cursor, pan or resize panes respectively. Slice uses true scale. V/H reports the vertical exaggeration of each view |
| Double-click empty space or press F | Double-click fits one pane. F fits all panes to the starting extents and current section |
| **Pointer** | Reports active-view coordinates in the selected units and ruler. Long readings wrap within the sidebar so pointer movement and dragging leave canvas dimensions unchanged |
| Ctrl+Z, Ctrl+Y or Ctrl+Shift+Z | Ctrl+Z undoes a model edit. Both other shortcuts redo. History retains up to 100 model edits |
| Esc during a drag, **Reset** | Esc cancels the drag. Reset restores the starting board |

### Selecting overlapping points

A click and release with at least two anchors or visible handles within nine screen pixels of the pointer opens the picker. A single candidate selects directly. Hidden curves and background slice overlays are excluded. Collapsed handles are candidates on the first click, even on an unselected anchor. Missing endpoint handles and passive points contribute no handle candidates.

Each row identifies the curve by colour and name and reports the position, part and coordinates. Bold text marks the current target. Escape or an outside click dismisses the picker. A right-click on the cluster followed by row selection focuses the first editable coordinate.

The selected part draws above overlapping markers in its own colour with a text label. Arrow keys act immediately on that part. Within a cluster, dragging the gold ring starts a tangent drag after one pixel or an anchor drag after three pixels. A shorter click reopens the picker.

### Editing controls

- **Rail profile**. Click in Slice and press Ctrl+C. Choose a destination station, then press Ctrl+V in Slice. Both commands are in the Slice right-click menu. Copy takes an internal snapshot that can be pasted repeatedly. Both sections need positive width and thickness and the same curve names in the same order from deck to bottom. You can paste between compatible boards even if their curve IDs differ. Ctrl+Z reverses the entire paste.
- Y scales with the ratio of half-widths. Z scales with the ratio of stringer thicknesses about the bottom stringer. Each locked coordinate stays at its target value. Both transverse handles are scaled relative to their new anchor, including stringer handles. Tangent types and fixed directions transfer. Longitudinal control points on editable guides stay put. Extra curves such as channel points participate under the same rules.
- **Continuous slice**. Shift-click in Top and move the mouse. In Preferences, enable “Hold bottom stringer fixed and move Z scale” to remove rocker motion on screen. The Z labels still show real heights. Leave it off for the original fixed datum. This is independent of station overlay alignment.
- **Longitudinal curves**. Click the longitudinal curve name to set its colour and width in points for Top and Side. At zero the field reads “Use global width”. Confirming Reset to defaults clears both settings. Preferences can clear all local widths while retaining colours. Styles match by longitudinal curve name. Use the point selector or click in Slice to select an anchor.

### Continuous slice preview

Shift+left-click in Top starts a scan, including over a control point. Horizontal pointer movement sets the projected X, clamped to the board interval. The button may remain down or be released. Gold lines identify the same station in Top and Side. Slice displays a mirrored section at true aspect ratio. The sidebar reports X, full Apex width, stringer thickness and bottom rocker in the active units. Scanning hides the editing controls and the overlay of other slices. The saved outline remains visible when enabled.

A click in a drawing pane, Esc or **Exit scan** restores the previous station, selection and Slice viewport. Opening Preferences also ends the scan. Scanning creates no geometry or history entry.

At stored stations the section is an exact copy. Elsewhere each anchor uses the longitudinal Top and Side cubics evaluated at the current X. Transverse handle offsets are linearly interpolated as fractions of local half-width and stringer thickness. Degenerate dimensions use direct interpolation. This is a preview method and has not been validated against Shape3D between stations.

### Comparing edits and adjusting tangents

**Preferences > All views > Show saved outline** is on by default. A faint grey line in Top, Side and Slice shows the geometry as it was when you opened the board or last saved it. Dragging, arrow nudges, numeric edits and pasting all use the same reference. Switching panes or slices, pressing Esc, undoing and redoing leave it intact. Esc during a drag cancels that drag.

The snapshot keeps the actual control points and tangents in memory. Changing the interpolation method or pressing **Recalculate** only affects the working board. Continuous scan samples the saved curves at the same X as the live section.

**Save S3DX** and **Save S3DX as** refresh the outline after a successful write, even when hidden. Cancelling, a failed save and exporting a separate Shape3D or FreeCAD copy leave it unchanged. Startup and Reset use a fresh copy of the template. Undoing Reset restores the earlier board and its reference.

Slice compares the two shapes at the same projected X. At a new station the saved board supplies an interpolated section. Beyond its length there is no reference section. The grey lines cannot be selected or dragged and never enter exported geometry. Turning them off preserves the reference and leaves the separate Ghost board alone.

At an interior point, Continuous handles rotate together with independent lengths in all three views. Mouse, arrow and numeric edits preserve the opposite length. In Top and Side, rotation stops if the opposite handle would extend beyond the adjacent segment in X. Continuous means G1 continuity. Do not resize the opposite handle to match curvature.

The nine-pixel hit tolerance is independent of marker size.

### View and unit preferences

Click Preferences in the toolbar or press Ctrl+comma. Select **Geometry Rules** for a read-only table of anchor locks, available tangent types and handle movement in Top, Side and Slice. The table also explains each tangent type. Close it to return to Preferences with your pending choices and line preview intact.

The rules live in the source file `boardlab/model/rules.py` and apply to every design. Board files store the design's own points, handles, tangent modes and projection settings. The rule definitions, help text and calculated editing permissions stay out of board files and user preferences.

Preferences persist locally across launches. Reset restores NFB-v4 and leaves display preferences alone.

- Global line width previews changes across all three views. Scale preserves relative stroke weights (100% by default). Absolute gives curves, overlays and tangent lines one common width in points, including 0.5, 1 and 2 pt. Grid lines, stations and markers keep their own sizes. OK saves the settings and Cancel reverts the preview.
- Overall length in the toolbar and both Scale rows includes feet and fractional inches in parentheses, for example 1974.85 mm (6′ 5 3/4″). Both readings use the selected length basis. The second reading uses the fractional inch precision set in Preferences, even in metric modes.
- Model geometry always uses full-precision floating-point millimetres. Display units affect coordinates, fields, the grid, station labels, board length and guide insertion. Units are mm, cm, decimal inches and fractional inches with precision from 1/8 to 1/256 inch. One inch equals 25.4 mm. Enter 7 3/8, 7-3/8 or 7.375 in either inch mode. Display rounding does not resample the design.
- Top reflects all visible guides across the stringer. Edit the positive half. Side defaults to true scale with adjustable Z exaggeration from 1× to 10×. Fit reduces horizontal magnification if necessary to preserve the chosen ratio.
- Absolute scale keeps the same slice magnification across stations, including manual zoom. Clear it to fit each selected section when switching. Overlay all draws the remaining slices faintly as read-only references. Enable Overlay all in the sidebar or Overlay all slices in Preferences. Fit includes all sections while overlay is enabled, even at the nose or tail. Press F to restore the overview after zooming.
- The default overlay aligns each bottom stringer to the selected slice. Choose Actual Z heights to compare rocker at the common datum. Both modes only transform the display.

### View proportions

Top now uses equal pixels per millimetre on X and Y at every zoom level and pane size. The initial Top pane is taller and Side is shorter. Drag the dividers to adjust the layout. Press F to fit all views.

### X measurements

Open **Preferences → X measurements**. Choose **Along a straight line** for projected X or **Along the bottom stringer** (default on fresh installations) to follow the rocker from the tail. BoardLab remembers the choice across sessions for all boards. Existing preferences are preserved.

Save, Save As and plain S3DX export write the current choice to the standard Board element as StringerMeasurement (1 for stringer, 0 for straight line). Opening a file preserves the global preference. All geometric X coordinates remain projected.

The board length, Top and Side rulers, pointer, anchor and handle coordinates, slice positions, context menus, live scan, numeric X edits, guide insertion and horizontal keyboard steps use the selected measurement. In stringer mode each X value measures the length of the bottom stringer to that projected position. This applies even to points on the deck or outline. Changing the rocker updates the ruler. Past the tail and nose the ruler extends in straight millimetres.

The drawing retains its physical proportions. Grid marks at equal stringer distances can be closer together near the ends. The preference leaves Y, Z, stored coordinates and exported geometry unchanged. Switching between modes does not edit the board.

[Back to contents](#contents)

## Coordinate ownership

### Coordinate and tangent ownership

Internal X is projected distance from the tail in mm. The display can instead measure distance along the bottom stringer. Y is half-width from the stringer and Z is height. Top uses XY, Slice uses YZ and Side uses XZ. A **station** is a stored slice at a fixed X. A **longitudinal curve** connects corresponding section points along the board.

| Longitudinal curve | Top controls Y | Side controls Z | Editable Slice coordinates by default |
|---|---|---|---|
| Apex | Always | Optional, initially off | Z |
| Stringer top and bottom | Y fixed at zero | Always | Neither |
| Deck 1, Rail and added curves | Optional, initially off | Optional, initially off | Y and Z |

**Tangent type** depends on the point you select. Hover over the selector for a hint about the selected point. The coordinate fields and arrow keys use the same locks. An endpoint has just one handle. Choose **Angular** to change its slope by dragging the handle, pressing the arrow keys or entering coordinates.

| Selection | Tangent choices | What you can move |
|---|---|---|
| Tail or nose of any editable Top curve | Angular or Vertical | Angular lets you move the handle in X and Y. Vertical keeps it at the anchor's X |
| Tail or nose of any editable Side curve | Angular or Horizontal | Angular lets you move the handle in X and Z. Horizontal keeps it at the anchor's Z |
| Slice Stringer top or Stringer bottom | Horizontal or Angular | Horizontal keeps the handle level. Angular lets you change both Y and Z. Both anchor coordinates stay locked |
| Slice Apex | Vertical only | Adjust the two handle lengths independently. Top owns Apex Y. Change Apex Z in Slice when Side Edit is off, or in Side when it is on |

In Top and Side, the tail and nose anchors stay at X = 0 and X = board length respectively. Each handle stays within the adjoining X interval. Switching to Horizontal or Vertical keeps the handle length, including zero, up to that limit. Switching to Angular keeps the current slope until you move the handle. Interior points retain their usual tangent choices. Passive anchors can slide along editable curves.

**Imported geometry.** Opening a file or selecting a point preserves the original controls. A sloping Slice stringer handle appears as Angular even on an older board. Pasting a profile scales both components of the handle. Inserting a slice keeps the interpolated slope.

Enabling Top locks Y in Slice. Enabling Side locks Z in Slice. These locks apply to the anchor only. Active slice tangents remain directly editable. Guide anchors can move independently of stations. Evaluate the guide at each station X instead of matching point numbers.

**Tangent ownership is separate.** Each optional curve has one automatic or manual setting for Top and another for Side. The setting covers all handles in that view. Apex Top, both Side stringers and all transverse Slice handles use direct editing.

### Control points

Each longitudinal curve has one Bézier curve per applicable view. Both stringers have Side only. A checkbox changes edit permission and which view controls the corresponding slice coordinate. Toggling never rebuilds the path, changes the number of points or resets handles. With editing enabled, all the original knots are available, including the intermediate points of imported calculated curves. Locked projections show a grey dot at every actual control point. A dashed slice line alone never creates a dot. Closely spaced controls may overlap at normal zoom. A selected control stays highlighted read-only when locked.

### Comparing longitudinal interpolation

Open **Preferences → Tangent interpolation**, choose a method and press **OK**. This refits locked Top and Side curves with automatic tangents. Changing the method leaves manual and editable curves alone. Switching editing off preserves the current shape until a relevant edit or recalculation.

**Recalculate** applies the dialog and repeats the fit even if the method is unchanged. Reopen Preferences to see the last calculation time and any fallbacks. An explicit fit also reports litres and the largest section protrusion beyond Apex sampled at 32 subdivisions per slice interval. A zero reading is a sampling result, not a guarantee of clearance everywhere.

| Method | How it determines automatic handles |
|---|---|
| Original | Uses a shape-preserving cubic (PCHIP) for the change in relative width or height. This was previously called Improved. |
| Slice blending | Interpolates relative positions at intervals of at most 10 mm in projected X, then fits handles through the real knots. |
| Superset solver (best but slower) | Splits the references virtually at the combined target and reference knots, solves for a smooth curve influenced by nearby reference curvature, then fits back to the original knots. |

Superset solver is the desktop default. The desktop remembers your last choice across launches. Saved Improved and Original choices both select the proportional method. Headless scripts start with Original and can select any of the three methods explicitly.

For a plain Shape3D file, BoardLab uses the supplied handles, even on locked curves. A missing projection starts automatic and takes its anchors from the slices. The startup template `examples/NFB-v4.s3dx` stores all design slices and only three longitudinal curves, Top Apex and the two Side stringers. On startup, Reset or opening this plain file, BoardLab fits **Deck 1, Rail, Bot 1 and Bot 2** in Top and Side, plus **Apex** in Side. All nine start with **Auto-fit** checked and use your selected interpolation method.

Use a BoardLab save to keep Auto-fit choices with an edited design. A plain Shape3D export can contain calculated control points and tangents. If you replace the template with such an export, supplied projections will start as manual again.

**Superset checks.** After fitting, BoardLab checks for sharp bends that the solver may have missed between samples. It retries only a projection whose error estimate remains unstable at a higher sampling density. This can add time when releasing a drag, importing a board or recalculating. The interpolation method and Auto-fit setting stay selected. If a retry cannot resolve the fit, the calculation summary reports a fallback to Original.

The numerical fits use NumPy and SciPy. An unavailable or failed solver or slice blend falls back to Original for that projection. Original can use proportional slopes alone when its Top fit is unavailable. The Top fit limits handles at the centreline and penalises excursions beyond Apex, allowing for transverse handles and existing folds. In Side the Rail can go below the bottom and the deck above the top.

Drags preview with Original. The selected method runs once on release for affected automatic curves. The editor waits for the fit before accepting another edit or export. Changing method can change geometry, volume and CAD output. Undo restores geometry while the local preference remains selected. Use Recalculate to reapply it. Native saves retain fitted handles and the curve setting. Plain Shape3D files lack this setting and Shape3D may recompute locked curves.

### Projection ownership transitions

For Deck 1 on the initial NFB-v4 board, Slice 4 lies at approximately X = 949.13 mm. Its X belongs to the station. The automatic projection starts with a knot at each slice. After you enable Edit, you can position interior knots independently along X.

| Editable projections | Source of Slice Y | Source of Slice Z |
|---|---|---|
| Neither | Slice anchor | Slice anchor |
| Top only | Top cubic at station X | Slice anchor |
| Side only | Slice anchor | Side cubic at station X |
| Both | Top cubic at station X | Side cubic at station X |

Moving a Top knot along X changes the cubic sampled at the station. The station itself remains fixed. Disabling Top retains the sampled lateral positions and manual handles. The transverse handles remain editable under either ownership state. The fixed stringer and Apex rules above take precedence over this table.

### Automatic and manual tangents

Use **Longitudinal Curves > Auto-fit** in the sidebar. Top and Side have independent checkboxes for each optional curve. Permanent reference projections have no checkbox. Ctrl+Z undoes a change.

- **Clear Auto-fit** to keep the current handles. Moving an anchor in Slice carries its handle vectors with it. Changing a reference curve leaves manual handles alone.
- **Check Auto-fit** to refit the whole projection using the method in Preferences. This replaces manual adjustments, preserves angular joins and makes passive subdivisions explicit. Use **Preferences > Tangent interpolation > Recalculate** to repeat the fit on all eligible curves.
- Editing a handle or changing its tangent type makes the entire curve manual in that view. Moving an anchor or toggling editing leaves the setting alone.
- **Edit** disables the Auto-fit checkbox while the curve controls the slices. Turn Edit off to use the retained setting. Manual handle edits clear the check mark. With Edit off, changes to slice positions or references can trigger an automatic fit.
- Inserting a slice into a manual curve subdivides its cubic. This can shorten handles while preserving the path. Removing a slice keeps the surviving manual vectors.

### Passive points

**Drag a passive point** to slide it along its existing curve. It stops just short of either immediate neighbour, including another passive point. The point stays passive. Numeric coordinates and arrow keys remain locked. Press Esc to cancel or Ctrl+Z to undo the drag.

- In Top or Side, enable **Edit** for that projection. The other projection's Edit setting is independent.
- In Slice, both **Top Edit** and **Side Edit** must be off for that feature. Sliding keeps the selected section's shape but moves the feature on its calculated Top and Side curves. This can change intermediate sections and board volume.

Select an interior anchor and choose **Passive** under Tangent type. BoardLab fits the same curve as **Remove point** and keeps the selected point on it without independent handles. It skips consecutive passive points to find the nearest active point on each side. For example, when Bot 2 and Bot 1 are passive, making Rail passive fits the span from Apex to Stringer bottom.

- Slice Apex and both stringers must stay active. In Top and Side, editable interior points can become passive, including points on the Top Apex curve. Endpoints must stay active. If either active neighbour is missing, the command is unavailable. Hover over Tangent type for the reason.
- An exact split recovers the original cubic. Otherwise the two handles facing the join are fitted together. The shape can change, especially at sharp corners. Compare against the grey saved outline and use Ctrl+Z to undo.
- Choose **Continuous** or **Angular** to make a point active again. This splits the current curve at the point's stored position and keeps the other passive points on their respective spans. A direction constraint such as Horizontal or Vertical can then change the shape. Undo the original conversion to recover the exact pre-fit profile.
- **Passive** acts on the selected point. In Slice, **Remove point** deletes an added feature across all sections. Required features keep their existing deletion protections.

On import, code 128 identifies a passive point. The editor uses the original parent handles from Tangents_2_Passifs and Tangents_1_Passifs. Drawing and CAD export use the saved subdivided controls at file precision. Editing a parent subdivides its cubic again at the stored u values. Both standard S3DX and BoardLab saves retain passive information. Use the original Shape3D file for testing when an older native schema cannot be recovered.

Longitudinal passive points retain their projected X. Slice points respect coordinates owned by editable projections. BoardLab rejects a join if it cannot place those points in order or satisfy their locks. Inserting a control point preserves passive neighbours. A later conflicting guide or profile edit, a calculated guide rebuild or an automatic tangent reset can still turn affected subdivisions into active points.

### Tangent ownership invariants

| State transition | Expected result |
|---|---|
| Enable Apex Side on the initial board | The displayed profile is unchanged |
| Rotate the outgoing arm of a Continuous point | The incoming arm rotates at constant length. The whole Side curve becomes manual |
| Disable Apex Side | Manual handles persist. Slice controls Apex Z again |
| Reset locked Apex Side to automatic | The curve follows the stringer references. Undo restores the manual vectors |
| Remove a station after editing Apex Side and disabling it | The surviving manual handles stay in place. Toggling editability preserves the profile |

[Back to contents](#contents)

## Topology operations

### Insertion scope

| User action | Model method | Scope |
|---|---|---|
| Insert a slice | `insert_slice` | Add one slice, based on a detached `section_at` preview |
| Insert a slice point | `insert_longitudinal_curve` | Split the corresponding transverse span at every slice and create new projections |
| Insert a projection knot | `insert_projection_knot` | Split one editable projection at a projected X |

These operations can invalidate indices. The editor rebuilds its selector after structural edits. Re-resolve point references after undo, since restoring a snapshot replaces the board object.

### Right-click insertion

Locked anchors in all views are solid grey circles without outlines. Locked Top and Side markers cannot be selected for dragging. Use the sidebar Auto-fit checkboxes to control their tangents. Show controls both the curve and its markers. Scan mode hides all markers.

- In Top or Side, right-click anywhere along the board. The menu shows X in the selected measurement mode. Add slice creates and selects a design section using the continuous preview at X. Existing stations are excluded. The original named stations keep their names. Additional slices are numbered in X order.
- A new slice has one point per longitudinal curve. Slice-driven projections receive an anchor at that X, including when later made editable. Already editable projections keep their independent anchor lists and supply the new section by evaluation.
- Under Add control point, select a visible editable curve. The menu orders them by distance to the click at that X, accounting for the reflected Top outline. Choosing one splits its cubic without adding a station. Existing anchors on that curve are excluded. Clicks within half a screen pixel of a station or guide anchor snap to that X. Zoom for finer placement.
- An extra guide anchor remains associated with its projection when editing is disabled. Re-enabling restores the guide, reconciled with any subsequent slice edits. Tangent ownership stays with the projection.
- In Slice, right-click at the desired Y on either half. The menu lists deck and bottom intersections in order of proximity to the clicked Z. Choose a surface and name the new longitudinal curve. Each slice is split at the same segment parameter, preserving its section. The requested Y applies to the selected slice. No new station is added.
- Left-click empty drawing space to deselect the active point or handle. Its controls disappear and arrow keys stop editing. A click on a station line selects that station without activating a point. Ctrl+Z and Ctrl+Y undo and redo insertions.

### Removing a slice

Right-click a station line in Top or Side, or right-click the current section in Slice. Choose **Remove slice** by number and X. The tail, nose and at least one interior slice must remain.

This deletes the section and all its points. For a locked automatic curve, the editor joins the two affected spans with a local fit to the existing shape. In Top, the numerical fit checks clearance against Apex and can adjust the two facing handles without moving adjacent spans. The join is an approximation. Check the section near the tail and nose after removing a station. A locked manual curve retains the surviving handles. Editable longitudinal curves and protected longitudinal points at the same X survive. Press Ctrl+Z to restore the original geometry.

### Removing points and retaining selections

Right-click an editable anchor and choose Remove control point. For overlapping anchors the menu identifies the curve and point number. The sidebar Remove point button uses the same rules. Ctrl+Z restores the complete previous geometry. If the removed geometry was present at the last save or open, the saved outline shows it until you save again.

- Top and Side protect both endpoints and the final interior anchor. The editor will not remove a knot if that would leave fewer than three.
- Slice protects Stringer top, Deck 1, Apex, Rail and Stringer bottom. Removing an extra point removes its named longitudinal curve across all sections, including any edited guides. A confirmation identifies the longitudinal curve before removal.
- Toggling Top or Side preserves the selected point or handle, including no selection. If its projection is turned off, the retained selection becomes read-only. Other locked points remain outside the picker.

The editor first tests whether the two spans are an exact subdivision of a single cubic. Otherwise it fits the two handles facing the removed point. In Top and Side it minimises sampled squared Y or Z error at fixed projected X using a bounded search over handle X positions and least squares for free heights. It keeps the existing handles as a baseline. Surviving active anchors, outside spans and tangent constraints stay intact. The result is an approximation. Automatic Rail and Deck 1 tangents update from the fitted references, retaining their own station coordinates. In Slice, the fit keeps the two handle directions and adjusts their lengths to minimise squared distances between points at matching fractions of arc length. This lets it follow vertical and folded rails. Removing an already passive point keeps the existing parent cubic.

### Geometric effect of a topology change

A transverse handle changes the section between named anchors. A longitudinal knot changes the available control along X. A design slice adds a complete transverse section. A new slice point adds a corresponding feature to every section by splitting the selected span at t = 0.5.

A bottom channel requires corresponding features for its walls and floor. Passive points preserve the feature sequence in sections where the parent span determines the shape. Intermediate sections near the channel ends can overshoot the saved profiles.

[Back to contents](#contents)

## Geometric analysis

### Volume distribution

**Volume** opens a non-modal distribution chart. The toolbar and chart update shortly after a committed edit, including a mouse release, undo, redo, reset or file load. Repeated keyboard edits trigger one calculation after the last keypress.

Read the profile from tail to nose. Dashed lines divide projected length into quarters even when the editor ruler follows the stringer. Each colour matches the litres and percentage of total volume shown above that quarter. The header gives the whole board and both halves. Values round independently.

The unfilled curve shows litres per interval across 240 equal lengths. Each interval covers about 7.67 mm on NFB-v4. The profile is read-only and has no selectable points. A higher curve indicates more volume over the same distance. When comparing different board lengths, remember that the physical length of an interval also changes.

The readout uses the current geometry even if a file contains an older volume estimate. See [Distance, area and volume](#distance-area-and-volume) for the integration method and limitations.

### Calculated curves

The **Calculated Curves** panel controls five independent dashed overlays. Each label matches its line colour. All five overlays are hidden initially. Visibility persists across sessions. F fits the visible geometry.

| View | Overlay | What it shows |
|---|---|---|
| Top | Outline | Actual half-width against projected X, mirrored about the stringer |
| Top | Developed Outline | The same widths laid out along bottom-stringer distance from the tail |
| Side | True Apex | Height at the widest point of each section |
| Side | Profile Top | Highest point anywhere across each section |
| Side | Profile Bottom | Lowest point anywhere across each section |

The named Apex is a design point. Outline and True Apex can coincide with its projections. Hide the design curve to inspect a coincident overlay. On a concave board, compare Profile Bottom with Stringer bottom.

Developed Outline is a separate flat template drawn from the same tail origin. Its nose normally extends beyond the projected nose. The pointer and ruler still describe the design canvas. Changing the X measurement preference does not move these lines.

Overlays are read-only. They disappear while a point moves and refresh on release. They add no selectable points, undo entries or XML geometry. Volume, width summaries and CAD export keep their existing calculations.

[Back to contents](#contents)

## Fin boxes

BoardLab reads both current `Box_N` and legacy `Fin_System_N` groups. The default NFB-v4 board opens with one centre box and one mirrored pair. On save, recognised legacy groups become standard `Box_N` groups with CNC cutting off. Completing missing curves during import preserves existing box heights and leaves modern CNC settings intact. Check placement and tilt in Shape3D before machining. Unsupported fittings are preserved in their original format to avoid data loss.

Open **Fin boxes…** in the top toolbar. Add a centre box for a single, a side pair for a twin, both for a thruster or two pairs for a quad. Each pair is mirrored automatically. The starter dimensions and positions are editable examples. Check each placement in the tail preview. **OK** commits the complete edit as one undo step. **Cancel** discards it.

- Tail distance uses the current straight or along-stringer ruler. Lock distance from rail to follow the apex, or clear it to measure from the stringer. Switching keeps the current location.
- Enter toe in degrees, as an inward displacement over the measurement length, or as a projected convergence distance forward from the reference point. A 3/16 inch toe over 4 inches is about 2.684 degrees. Zero toe means parallel. Movement keeps the angle fixed.
- For a side pair the toe angle starts highlighted. The last edited toe reading, including measurement length, uses normal text. The other three stay editable in muted text. Convergence uses the selected units with feet and fractional inches alongside in parentheses. Parallel fins have no finite convergence distance.
- Box dimensions and local X/Y adjustments describe the footprint separately from the fin reference. Style 3 is provisionally treated as Futures. The centre has zero cant and left/right cant is built into the side hardware. The inner slot is illustrative.
- Boxes and dashed guides are optional Top overlays. They do not change curves, volume or FreeCAD solids. Use the preview to check clearance and overlaps. The overhang warning samples the outline and does not verify fit or depth.

Both save formats include standard Shape3D boxes. BoardLab also saves the editable groups with stable IDs in its native snapshot. Unchanged Step-Up placements retain the original surface data. New or repositioned hardware uses BoardLab's interpolated underside and estimated tilt. These can differ from Shape3D. Generated and repositioned boxes have CNC cutting disabled. Verify exported placements in Shape3D before use.

### Layouts and positioning

| Layout | Centre groups | Pair groups | Physical boxes |
|---|---:|---:|---:|
| Single | 1 | 0 | 1 |
| Twin | 0 | 1 | 2 |
| Thruster | 1 | 1 | 3 |
| Quad | 0 | 2 | 4 |
| Five boxes | 1 | 2 | 5 |

Each group has a longitudinal position X, a lateral reference and a toe setting. Rail-relative positions follow outline changes. Stringer-relative positions retain their Y offsets. The reference dot identifies the positioning datum, which is offset from the footprint centre. The dashed axes show orientation.

**Toe convention matters.** BoardLab 0.89 uses a projected measurement length. The Shape3D manual uses a length along the tilted fin. For an exact comparison enter the angle or the projected convergence distance. See [Fin geometry and XML](#fin-geometry-and-xml).

Hardware is edited through the dialog. The drawn slot is indicative. There is no editable fin foil, cant angle, routed pocket or interference analysis. Hiding the drawings leaves the hardware in the project.

[Back to contents](#contents)

## Export representations

### Standard output

Both Save and Export Shape3D use the indexed Top and Side curves and design slices. The standard Board section omits Otl, StrDeck, StrBot, SliceTail, SliceCenter, SliceNose and ProfilTopDef, including on an unchanged import. The full editable BoardLab snapshot remains in native saves. Plain export contains no BoardLab extension.

### Interoperability and validation limits

External validation requires comparison of the edited station, neighbouring sections, projection ownership, rocker, volume and hardware in Shape3D. Converter checks on sample files cover the standard geometry. Direct verification in Shape3D remains outstanding.

- Edited exports use the original standard XML as a template. NFB-v4 supplies the source XML for startup designs. Boards built without source XML use blank.xml.
- Shape3D orders points from bottom to deck and stores centimetres. BoardLab reverses the section and swaps the handle sides. Only numbered design slices become stations. The three reference slices are omitted on every export. The older relative-Z example is converted to absolute heights and its invalid XML reference-point tag is normalised.
- Vertical longitudinal handles use the fixed-angle code. BoardLab automatic settings and manual tangent ownership require the embedded BoardLab snapshot. Rebuilt calculated guides can differ from Shape3D between saved stations.
- Extra XML such as scene settings, unsupported fittings and layers is generally carried forward without repositioning. Ancillary derived data may be stale. Summary dimensions and volume are sampled estimates. Check unusual geometry independently before manufacturing.

### FreeCAD output

1. **Solid with design curves and slices** is recommended. Hide the Longitudinal curves and Sections groups in FreeCAD for a clean shaded view. Use the space bar on each group in the tree.
2. **Solid with dense curves and slices** samples that same surface. Defaults are 20 longitudinal tracks per half from deck to bottom and 50 sections including both ends. Mirrored pairs share a tree entry. Increasing these counts helps inspection and leaves the solid unchanged.
3. **Open skin mesh** makes a native triangular Mesh feature. Pick longitudinal station count and subdivisions per section span. The default is 161 stations and 12 subdivisions per span. Nose and tail openings remain uncapped. Use the solid for volume measurements.

The solid uses the BoardLab preview geometry at saved sections and a cosine-spaced sampling grid, followed by cubic spline fitting, mirroring, end caps and sewing. Its volume can differ from Shape3D. The exported shape excludes fin boxes, decorative layers and machining instructions.

### Dense FreeCAD curves

Use File → Export FreeCAD → Solid with dense curves and slices. The default remains 20 longitudinal lines per half and 50 slices. The line count includes the named guides. For a count below the number of guides, the exporter shows a subset including the two stringers and Apex.

Extra lines now divide the transverse distance between adjacent guides into equal arc lengths at each sampled section. Wider spans receive more lines. This avoids lateral drift caused by different handle lengths from slice to slice. The additional splines follow the fitted surface with an adaptive 0.002 mm sampling tolerance. This is a fitting target at the check points. Tangents can still vary with local curvature. The solid, sections and open mesh are unchanged.

[Back to contents](#contents)

## Architecture and terminology

### Session composition

The desktop is a client of **BoardLabApplication**. Each application instance owns a document, workspace, preferences, controllers and history. The headless API and desktop use the same edit operations. The geometry engine, file readers, writers and controllers import no Qt classes.

### Dependency direction

| Layer | Owns | Can call |
|---|---|---|
| Views | Widgets, menus, prompts, Qt settings, camera, picking and painting | Application, state, controllers and model queries |
| Application | Construction of one session and operations spanning the board and ghost | Controllers, state and model |
| Controllers | Editing transactions, selection, history, file decisions and ghost transforms | State, units, model and file adapters |
| State | Typed document, workspace, selection and preference data | Model and units |
| IO | Shape3D, native S3DX and optional FreeCAD codecs | Model |
| Model | Physical board, constraints, topology, derived geometry and hardware | Other model modules and numerical primitives |

`tests/controllers/test_architecture.py` checks import direction, cycles and a separate process with site packages disabled. Controllers emit typed `Change` values synchronously. The window subscribes once. Camera changes and local widget feedback stay in Qt. There is no global application instance.

### State ownership and lifetime

| Data | Owner | Persistence |
|---|---|---|
| Board, styles, current path and saved digest | `app.document` | Geometry, hardware and styles enter the native file. The path and digest stay local. |
| Current feature, part and station | `app.workspace.selection` | Captured alongside geometry for undo and redo |
| Saved outline | `app.document.reference` | Detached board geometry refreshed on open, Reset and successful native saves |
| Clipboard, preview section, hidden projections and scale preview | `app.workspace` | Session only |
| Ruler, units, exaggeration and display options | `app.preferences` and desktop settings | The desktop loads and saves preferences through QSettings. The chosen ruler is also written to Shape3D. |
| Image placements and visibility | `app.images` | Original decoded pixels stay in the desktop session. Each canvas projects them behind the grid |
| Ghost source, pose, transformed geometry and visibility | `app.ghost` | Independent of the working document and undo |
| Measurement tuples | `app.document.board.guides` | Included in the native S3DX snapshot in measurement order |
| Measurement history, selected cross and visibility | `app.guides` | Separate from board history and local to the session |
| Candidate board, options and revision | `app.fitting` | Temporary until applied or discarded |
| Row order, sort indicators and running worker | `GuideTable` and `FitPanel` | Desktop only |
| Pan, zoom, screen hits, popup choices and pointer offsets | Each Qt canvas | Local to that view |

### Headless application API

This standard-library example opens a design, scales the working copy, saves to a temporary directory and restores the original model through history.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from boardlab.application import BoardLabApplication

app = BoardLabApplication()
warning = app.documents.open("examples/NFB-v4.s3dx")
if warning:
    print(warning)
original = app.document.board.length
app.editing.scale_board(1.05)
print(app.document.board.dimensions().litres)
with TemporaryDirectory() as folder:
    app.documents.save_as(Path(folder) / "scaled.s3dx")
app.history.undo()
assert app.document.board.length == original
```

`scale_board` accepts a multiplier. `app.scale(board_percent, ghost_percent)` accepts percentages. Document open parses a candidate before the desktop asks about unsaved edits. Scripted open replaces the current document unless a confirmation callback is supplied. `app.documents.dirty` reports unsaved changes. The desktop passes QSaveFile as its write adapter. Scripts use a temporary sibling file followed by replacement.

#### Querying point rules

Use `app.editing.point_rules()` for the current selection or pass a key to inspect another point without selecting it. The controller and `board.point_rules(view, name, index)` return the same immutable snapshot. Query again after changing ownership, editing, undoing or reopening a file.

```python
from boardlab.application import BoardLabApplication
from boardlab.model.entities import BASE, SIDE

app = BoardLabApplication()
key = (SIDE, BASE, 0)  # Bottom stringer at the tail
rules = app.editing.point_rules(key)
assert rules.modes == ("Angular", "Horizontal")
assert rules.locks("anchor") == (True, False)  # X locked, Z free
assert rules.locks("incoming") == (True, True)  # No incoming handle
print(rules.mode, rules.hint)
print(rules.reason("Vertical"))
```

- `rules.rule.modes` describes the general point type. `rules.modes` contains only currently available choices and is empty for a locked projection.
- `rules.locks(part)` reports two booleans in view order, X/Y for Top, X/Z for Side and Y/Z for Slice. A true value means the coordinate is locked.
- `rules.reason(mode)` returns the restriction text or `None` when the mode is available. A permitted operation can still fail a geometric fit. Use `app.editing.set_tangent_mode(mode)` on the selected point for a transaction with undo.
- As of 0.89, requesting a disallowed Slice Apex mode raises `ValueError` just like other invalid mode changes. Earlier versions silently ignored some requests. The board and undo history stay unchanged on rejection.

### Migration from v0.63

The two launch commands above work from the project root. Scripts that used flat imports must use the package names shown below. The native BoardLab extension uses schema 3. The standard Shape3D format is unchanged. BoardLab supports only the current native layout. Older snapshots have no compatibility guarantee. When a snapshot is rejected, the editor opens readable standard Shape3D geometry with a warning. Save to a new file because native editing settings may be lost. Raw model methods are available for numerical work. For an editing session use the controllers so selection, history and notifications stay in sync. A board or control point reference can become stale after undo, redo, opening or scaling. Resolve it again through the application.

| Term | Meaning in BoardLab | Legacy terminology |
|---|---|---|
| Board | The editable design and its hardware, with source XML retained when available | Document sometimes also includes styles and path in the editor |
| Longitudinal curve | Named feature running along X, bound to one point on every slice | Family |
| Projection | Top or Side Bézier representation of that feature | Guide, plan or profile curve |
| Design slice | Stored section with its own transverse handles at one X | Couple in Shape3D |
| Station | A position along X. A design slice occupies one station. A preview can sample another | Some older UI code also uses station for a selected slice index |
| Transverse curve | The ordered half-perimeter of a section in Y/Z | Slice curve |
| Knot | A Bézier anchor in a control chain, possibly unrelated to a saved slice X | Control point, CP |
| Handle | A Bézier control displaced from an anchor | Incoming or outgoing tangent |
| Calculated curve | Read-only envelope or developed path sampled from the board | Overlay |
| Slice-driven projection | A real projection whose slice coordinates determine the path at design stations | Locked or unedited guide |
| Fin group | A single centre fitting or one mirrored pair | Box, plug |

**The key distinction.** A slice-driven Rail projection still owns real controls and may have manually shaped handles. It is saved. Profile Bottom is an observation of the finished sections. It can be recalculated and has no editable control chain.

### Object model

| Object | Responsibility |
|---|---|
| Board | Owns the ordered longitudinal curves, projected length and design slices. Entry point for edits. |
| LongitudinalCurve | Holds a persistent ID, display name and applicable projections. |
| Projection | Holds a Bézier curve, its editable flag and one automatic tangent setting for this view. |
| Slice | Holds projected X and an ordered set of transverse controls bound to longitudinal IDs. |
| BezierCurve | Sequence of ControlPoints. Each neighbouring pair defines one cubic. |
| LongitudinalPoint | A ControlPoint with a deletion setting for a Top or Side projection. |
| ControlPoint | Anchor, relative handles, tangent constraints and passive subdivision data. |
| Point2D | Immutable horizontal and vertical coordinates in mm. |
| FinBox | Immutable centre or mirrored hardware group attached to the underside. |
| Dimensions | Derived dimensions, area and volume. Calculated on request. |

A symmetric stringer has only a Side projection. Its transverse Y is always zero. Apex, Rail and Deck 1 have both projections. Apex Top and the two stringer Side curves permanently control their coordinates.

### Template and model assumptions

The standalone `Board()` used in numerical examples and regression tests is 1950 mm projected length with small finite end widths. Five initial stations are at quarter intervals. Additional stations may be irregularly spaced. The section runs clockwise from the top stringer along positive Y to the bottom stringer. The bottom stringer starts at a minimum Z of zero. Edits do not rebase Z. The template is for interaction testing. It has no manufacturing, crossing, thickness or fairness checks.

The engine runs without Qt. Board.longitudinal contains named curves in transverse order. Each curve has a stable identifier, and each slice binds its points to those identifiers. Projection.editable records coordinate ownership. A symmetric stringer has a Side projection only. ControlPoint.position exposes Point2D in mm. Relative handles use complex vector arithmetic internally. A missing endpoint handle is None.

Board.change is shared by mouse, arrow keys and numeric edits. Guide X is monotone within each cubic, with handles bounded to its X interval. Guide evaluation solves X(t) by bisection before evaluating the other coordinate. Board.sync updates only the driven slice component. The Top and Side checkboxes switch each axis independently between manual and slice-driven geometry.

### Identity and persistence

Traversal order runs from deck to bottom. A curve ID survives insertions, native saves and engine-level renaming of custom curves. The name index remains available for legacy UI selections. Built-in curve labels carry fixed roles. UI styles and selections remain name-based. There is no new rename command in the GUI.

### Reading a selection

The editor stores a key and a part separately. The part can be an anchor, an incoming or outgoing handle, or no active target. Indices start at zero.

| Key | How `Board.chain` resolves it | Meaning of real and imaginary parts |
|---|---|---|
| `(SECTION, "Rail", 2)` | Third slice, Rail's position in `board.names` | Y, Z |
| `(TOP, "Rail", 2)` | Third knot on the Rail plan curve | X, Y |
| `(SIDE, "Rail", 2)` | Third knot on the Rail profile curve | X, Z |

All three use millimetres. X runs from tail to nose. Y measures distance out from the stringer on the modelled half. Z measures height. The same physical Y appears vertically in Top and horizontally in Slice.

### Rail edit through the model API

The following model-level example starts with a slice-driven Rail. It bypasses application history.

```python
from boardlab.model.board import Board
from boardlab.model.bezier import Point2D
from boardlab.model.entities import SECTION, TOP

board = Board()
rail = board.longitudinal["Rail"]
section = board.slices[2]
point = section.point_for(rail.id)
before = point.position
board.set_projection_editable("Rail", TOP, True)
board.move_control_point(rail.id, SECTION, 2, Point2D(before.x + 10, before.y + 1))
assert point.position == Point2D(before.x, before.y + 1)
print(point.position, board.dimensions().volume / 1_000_000, "litres")
```

Top controls Y, so the attempted 10 mm change is ignored. The 1 mm change to Z is accepted. The Side projection is rebuilt. In this example Point2D.x means horizontal Y in Slice, and Point2D.y means vertical Z. The kernel still uses complex numbers for arithmetic.

### Rail edit propagation

With Rail Y owned by Top and Rail Z owned by the slice, a diagonal drag on the Slice Rail anchor can change only Z.

1. `Canvas.world` converts the cursor position and grab offset to Y/Z. `EditingController.update_drag` passes the selection, target and original drag point to `Board.change`.
2. `Board.locks` checks passive status and `projection_locks` checks ownership. Top keeps Y fixed. The model applies the requested Z.
3. `refresh_locked("Rail", SIDE)` updates the station. It preserves manual vectors or queues the automatic projection for fitting.
4. `Editor.refresh` updates the fields and views. On release, `History.end_drag` runs the selected fit and saves one undo entry for the entire drag if geometry changed.

After a knot moves on the editable Top Rail curve, `Board.sync` evaluates that curve at every slice X and supplies Y while retaining Z. Switching ownership via `Board.set_projection_editable` alone leaves the existing geometry intact.

**Tangent ownership is separate.** `Projection.tangent_auto` controls the whole curve. The controller collects pending curves when a transaction ends. `model/longitudinal/registry.py` reconciles locked anchors with the slices and dispatches the fit to Original, Slice blending or Superset solver. The same entry point handles live preview and explicit resets.

[Back to contents](#contents)

## Geometry engine

### Evaluating a Bézier span

For adjacent anchors A and B the cubic has four absolute controls. P0 = A, P1 = A + A.outgoing, P2 = B + B.incoming and P3 = B. For a subdivided span use the effective vectors returned by `segment`. With u = 1 − t and 0 ≤ t ≤ 1,

```text
P(t) = u³ P0 + 3 u² t P1 + 3 u t² P2 + t³ P3
P′(0) = 3 (P1 − P0)
P′(1) = 3 (P3 − P2)
```

A longitudinal curve is sampled by finding the span containing X, then bisecting t until its X coordinate matches. Half of a span's X distance need not occur at t = 0.5. At a shared knot the first matching span wins. A transverse section may double back in Y. `crossings` therefore searches for multiple intersections. An underside query takes the lowest Z among intersections and matching anchors.

### Constraints and direction

A control point stores a mode. The model resolves manual editing permissions in `boardlab/model/rules.py`. The read-only reference displays its point definitions and tangent descriptions. The sidebar, arrow keys, numeric fields and edit transactions use the resolved permissions. `constraints.py` applies them to the geometry. Passive and Remove share the check for two active neighbours. Direct assignment to an attribute can bypass the rules. Horizontal and Vertical refer to the visible axes. For Fixed angle, a requested vector v is projected onto a unit direction d as (v · d)d. For example, d = (0.6, 0.8) and v = (10, 0) give (3.6, 4.8) mm. A stored direction can remain present even when the selected mode does not use it.

Continuous keeps the two arms collinear with opposite senses. It preserves the opposite arm's length and constrains rotation when necessary to fit adjacent longitudinal spans. This gives geometric tangent continuity, G1. It does not guarantee equal derivatives or curvature. Angular permits independent arms. The longitudinal interior anchor X is bounded by its neighbours with a 0.01 mm margin. Slice Y and Top half-width are kept non-negative on anchor edits.

### Parent and split handle vectors

For an ordinary cubic, the four controls are the start anchor, start plus outgoing vector, end plus incoming vector and end anchor. `Point.at` returns absolute edit positions. `cubic` calls `Point.segment` for the vectors needed to evaluate a span.

A passive point marks a position on a parent cubic. Its parameter is measured on that parent. The active endpoints retain the parent handles. The split handles describe the smaller spans used for drawing and export. Recomputing these on every read could discard precision from the source file.

- `rebuild_run` re-subdivides a changed parent using the stored parameters.
- `PointConstraints.can_slide` checks ownership separately from direct coordinate locks. During a drag, `slide_knot` compares the current position, both neighbour limits and the turning points of squared distance in display proportions, including Side exaggeration. `_distance_turns` subdivides the derivative in Bernstein form to separate nearby minima on folded curves. Only the two adjoining spans get new split controls.
- `insert_knot` and `activate_knot` use the same cubic subdivision. Inside a passive run, insertion splits the displayed segment at its local parameter and activates that subdivision on the parent. The parameters of the remaining passive points are rescaled on each side.
- `release_runs` promotes the existing split controls when the parent relationship can no longer hold.
- `join_knot` uses `join_bounds` for both Passive and Remove. It passes the two unsplit parent cubics to `joined_handles`, then rebuilds the remaining subdivisions. The fit uses fixed projected X for longitudinal curves and arc length for transverse curves.

### Automatic projection behaviour

The rules below describe the shared reference handles used to initialise each fit. Original accounts for the changing fraction of width or height along X. Side adds the local thickness times the derivative of that fraction to the reference slope. Top fits the product of Apex width and the interpolated fraction. Live Top drags use a smaller sample grid and a limited number of iterations. The selected method runs in full on release.

Use `app.interpolation.select("solver")` on a `BoardLabApplication` for the same undoable calculation as Preferences. The other keys are `original` and `blending`. Direct model edits bypass the controller’s final fit. Native reopening restores saved geometry. Opening a plain file as a board or ghost fits missing projections with the selected method. Passing a constructed board via `initial_board` preserves its current geometry until a relevant edit or an explicit calculation.

- Apex always controls Y in Top. Enabling Apex Side transfers Z and tangent control to Side, starting from the visible profile. Disabling it retains the current Z at every slice and preserves independent guide anchors. Slice can then change Apex Z and the lengths of its vertical handles. A [Slice fit](#fitting-rules) can vary Apex Z when Side does not own it.

- Missing projections start with one anchor per slice. Top uses the Apex slope multiplied by the local half-width fraction Y / Y_apex. Side blends bottom and top stringer slopes by the local height fraction (Z - Z_bottom) / (Z_top - Z_bottom). Initial fractions are limited to 0 through 1. The same rules apply to custom curves. If a reference handle has zero length the next distinct control supplies its limiting direction.
- Reference handles are restricted to each station interval. A single cubic crossing an interior reference join approximates that join. These are editor defaults, with no claim of matching a Shape3D fitting algorithm.
- While a projection is locked, a change to its slice coordinates or reference curves recalculates automatic handles. Intermediate points retain their X positions and ordinates. BoardLab does not assume that an intermediate point is permanently attached to a nearby Apex or stringer point. Manual tangent vectors stay attached to their anchor, limited by the available span.
- Recalculating a locked automatic curve restores any missing station anchors before fitting. If a slice moves away from a locked manual curve at an X without a knot, the editor first subdivides the curve there. Undo restores the prior geometry.

**Superset integration and retries.** The first curvature fit uses 24 Gauss points per interval on the combined knot grid. BoardLab checks the weighted curvature error of both the virtual fit and the reduced curve at 96 points concentrated near the interval ends. The tolerance is 5% of the larger error norm, with the root mean square contribution across intervals as a floor so nearly zero terms do not dominate. If the difference exceeds that tolerance plus roundoff, BoardLab checks again at 48 ordinary points before retrying. This tolerance measures integration accuracy. It imposes no physical limit on tangent length or bend radius.

A projection gets at most one retry. The retry uses 48 points per interval and concentrates them near the ends of the affected intervals using a cosine transformation with matching integration weights. Free nonvertical arms there start at one third of the interval in X. Angular handles remain fixed. The retry must pass the independent check and reduce the virtual fit error on the same 96-point grid. Otherwise the existing Original fallback applies.

`PointRule.effective_mode` interprets stored labels for editing without modifying the original data. A free endpoint can carry a stored Continuous label from an older file or an automatic fit. It appears as Angular. Displaying that choice preserves the stored mode because the longitudinal solver treats authored Angular corners specially.

### Interpolating an intermediate slice

`interpolation.section_at` rejects non-finite X and clamps finite requests to the board. An exact design X returns a deep copy. Otherwise it locates the two neighbouring slices and computes t = (X − X₀)/(X₁ − X₀).

1. Evaluate every feature at X. Its Top ordinate gives Y, or zero for the stringers. Its Side ordinate gives Z. These are the new anchors.
2. Obtain the three local half-widths from Apex and the three centre thicknesses from the stringer height differences. There is one pair of measurements for each neighbour and one for the new section.
3. For a lateral handle component use the neighbouring half-widths as scales. For a vertical component use the thicknesses. Given neighbouring components a and b and scales S₀, S₁ and S, use S × [(1 − t)a/S₀ + tb/S₁]. If any scale is below 10⁻⁸, blend the raw components instead.
4. Use the effective handles of passive subspans. Two absent handles remain absent. One absent handle contributes zero. Preserve a shared Vertical, Horizontal or Angular mode. Otherwise non-collinear arms can become Angular.

**Worked example.** At the halfway station, neighbouring lateral arms of 20 and 15 mm on half-widths of 200 and 100 mm represent fractions 0.10 and 0.15. If the sampled half-width is 160 mm, the blended arm is 160 × 0.125 = 20 mm. A direct average would be 17.5 mm. This is why a section can taper naturally while the longitudinal curves still determine its anchor positions.

The result is detached. Scanning cannot create a design slice. Inserting one promotes the sampled shape into the design and updates affected projections. This algorithm describes BoardLab. Exact agreement with Shape3D between design slices has not been established.

### Computing the five envelopes

Call `board.calculated_curves()` for an immutable set of five Point2D sequences. `geometry.section_extents(section)` evaluates a single cross-section. It uses the actual cubic segments, including split handles. Endpoints and all interior roots of dY/dt and dZ/dt supply candidates. Maximum absolute Y and its corresponding Z give Outline and True Apex. Equal-width candidates favour the height nearest the designated Apex. Minimum and maximum Z give the two profiles.

Longitudinal display is sampled. The default grid has 400 cosine-spaced intervals plus every design slice and projection knot. Each section contributes to all five curves in one pass. Developed Outline uses the bottom stringer arc-length index from measurements.py. The other four paths keep projected X. A polyline can miss fine detail between samples, particularly at high zoom. Increase the intervals argument for denser headless sampling.

`overlays.py` owns the five Qt toggles and one transient cache. A single-shot timer advances the model iterator in short batches. A new edit stops pending work and discards stale results. The canvas draws only complete results, without adding hits. No work is scheduled when all overlays are hidden. The cache lives outside the board, its undo snapshots and its S3DX representation.

[Back to contents](#contents)

## Rulers and measurements

### Numeric entry and rulers

`Units.read` converts a typed value into millimetres. For a longitudinal X measured along the rocker, `Stringer.projected` then converts that distance to projected X. Display takes the reverse path through `Editor.display_x` and `Units.show`. Changing the ruler leaves the drawing's X coordinates alone.

Two cases merit special care in `controllers/editing.py`.

- `commit_field` compares the entry with the formatted value before changing geometry. Accepting an unchanged fractional-inch readout should preserve the original sub-fraction precision.
- `_move_measured_x` handles edits to the bottom stringer itself. Each candidate changes the ruler used to measure it. Trial boards keep those iterations out of the live model and undo history.

### Distance, area and volume

`measurements.py` builds an index from the bottom stringer cubics. It integrates the length of the derivative using adaptive eight-point Gauss–Legendre quadrature. A cumulative length table identifies the span and bisection locates a parameter. A rocker edit changes this ruler. Display units are applied only after the geometric conversion.

`geometry.dimensions` samples 241 uniformly spaced sections including both ends. It uses a separate approximation for summary developed length. Small discrepancies with the ruler are possible.

| Quantity | Calculation | Model units |
|---|---|---|
| Length | Projected tail-to-nose distance | mm |
| Developed length | Sum of 240 straight chords along the sampled bottom stringer | mm |
| Width | Largest sampled value of twice designated Apex Y | mm |
| Thickness | Largest sampled stringer top Z minus bottom Z at the same X | mm |
| Tail and nose rocker | Endpoint bottom heights relative to the board datum | mm |
| Projected area | Trapezoidal integral of the sampled full widths over X | mm² |
| Section area | Sum of −2 ∫ Y(t) Z′(t) dt over the ordered half-perimeter | mm² |
| Volume | Trapezoidal integral of section areas over projected X | mm³ |

Each entry of `Dimensions.volume_bins` holds one trapezoid. `Dimensions.quarter_litres` groups 60 consecutive intervals per quarter and converts each sum to litres. The sum of all 240 entries supplies `Dimensions.volume` and hence `Dimensions.litres`. A negative or non-finite bin makes the display unavailable. This check cannot detect every self-intersection.

The factor two reflects symmetry. The sign follows deck-to-bottom traversal. Each cross-sectional cubic uses a three-point Gaussian rule, sufficient for the degree-five polynomial product. The longitudinal integral remains sampled. Self-intersections can produce signed cancellation. Divide mm³ by 1,000,000 for litres. For example 39,000,000 mm³ is 39 L. This estimate includes the board skin envelope before any hardware cuts. The CAD solid is a distinct fitted representation.

A folded rail can put the maximum width somewhere other than the named Apex. A double concave can put the lowest point off the stringer. The calculated envelopes and summary dimensions answer different questions.

[Back to contents](#contents)

## Native project format

### Two representations in one S3DX

The standard `Board` and native `BoardLab` elements are siblings. The former supplies the interoperable design and settings. The latter preserves editing decisions that cannot be reconstructed reliably from the rendered shape. The reader must still be able to parse the standard board. A native snapshot alone is insufficient.

```text
Shape3d_design
  Board
    Indexed longitudinal definitions, numbered transverse sections, hardware and metadata
  BoardLab  version="0.89"  schema="3"  boardHash=…  modelHash=…
    Model  units="mm"  length=…
      LongitudinalCurves
        LongitudinalCurve  id=…  name=…
          Projection  view="Top" or "Side"  editable="true" or "false"  auto="1" or "0"
            Point
      Slices
        Slice  x=…
          Point  curveId=…
          GuidePoints  (optional Upper and Lower sets)
      FinBoxes
        FinBox
      GuidePoints  (optional)
        Set  name="Side"
          Point  x="300.0"  z="25.0"
      CurveStyles
        Style  curveId=…
```

This outline describes nesting. For complete XML inspect a native Save As file. The application version identifies the writer. The schema number determines structural compatibility. An older writer version alone does not disqualify a schema 3 snapshot.

### Native S3DX schema 3

The standard Shape3D Board uses centimetres. Its sibling BoardLab contains one Model in millimetres. The native writer and reader in s3dx.py share this layout.

| Element under Model | Meaning |
|---|---|
| LongitudinalCurves / LongitudinalCurve | Ordered named feature with a permanent id |
| LongitudinalCurve / Projection | Top or Side with independent `editable` (true or false) and `auto` (1 for automatic or 0 for manual) settings |
| Projection / Point | Ordered knots with handles, constraints and passive subdivision data |
| Slices / Slice / Point | Transverse anchor and handles linked by curveId |
| GuidePoints / Set / Point | Optional native measurements. Each named set occurs at most once within its board or slice. Top uses x,y. Side and SideTop use x,z. Upper and Lower use y,z. |
| FinBoxes / FinBox | One centre or paired group with its own ID and placement inputs |
| CurveStyles / Style | Colour and width linked by curveId |

Stringers carry only Side. Use Board.projection to query whether a plane exists. Reopening validates curve IDs, required projections, knot ordering and geometry. A missing or unsupported native schema cannot restore native state. Recovery uses the standard Board and warns when a snapshot was skipped. The editor tracks unsaved changes by comparing the native snapshot digest including curve styles.

### Point attributes

| Attribute | Interpretation | What to check |
|---|---|---|
| `p` | Absolute pair of plane coordinates in mm | X Y in Top, X Z in Side, Y Z in Slice |
| `incoming`, `outgoing` | Relative vectors in the same plane, mm | Add to p for editable handle positions. Missing and zero-length are different states |
| `direction` | Two components of the tangent axis | Dimensionless. Used by direction constraints. A default of 1 0 is horizontal |
| `mode` | Continuous, Angular, Horizontal, Vertical, Fixed angle or Passive | Restricts the permitted handle motion |
| `auto` | Compatibility copy of the projection setting, always 0 for Slice | Older snapshots without `Projection.auto` load as automatic only if all knots were automatic. Mixed curves load as manual to protect hand-edited handles |
| `preserveOnSliceDeletion` | 1 protects a longitudinal knot when removing a slice at its X | Required on Top and Side points only. Slice points cannot carry it |
| `u` | Parameter of a passive knot within the unsplit parent | Unitless and measured in BoardLab traversal order |
| `split_incoming`, `split_outgoing` | Effective relative handles after subdivision | Can appear on active neighbours as well as passive points |
| `curveId` | Association of a transverse point with a longitudinal feature | Projection points inherit their feature from the parent element |

For example, this illustrative Top point has its anchor at X = 500 mm and Y = 175 mm. Its outgoing handle is at (540, 180) and its incoming handle is at (480, 172). The vectors differ in angle and length, which Angular mode allows.

```xml
<Point mode="Angular" preserveOnSliceDeletion="1" auto="0" p="500 175"
       incoming="-20 -3" outgoing="40 5" direction="1 0" />
```

**Slice deletion policy.** The editor checks this flag only on slice-driven projections at the deleted X. It leaves editable projections intact. A manually inserted knot, an anchor moved in X or a pre-existing knot encountered when adding a slice to a locked projection gains protection. An ordinary knot generated for a slice goes with that slice.

**Import rule.** A valid native snapshot supplies the exact saved value, including protection at a slice. Plain Shape3D has no equivalent flag. For each Top and Side projection, knots between slices acquire protection and knots at a slice start unprotected. Equality uses the same projected X in mm as slice deletion, without snapping or merging nearby points. For example, with slices at 500 and 975 mm, an imported knot at 944 mm survives inserting and deleting a slice at 944 mm. Exporting a plain copy loses any explicit native override.

### IDs, styles and hardware

Curve order runs from Stringer top to Stringer bottom. Names support readable selection. Stable IDs link transverse points and styles to the right features after structural edits. Each slice has exactly one point for each feature. Native styles accept six-digit hex colours and positive widths up to six points. An absent style uses the application's fallback.

`FinBox` attributes are `id`, `name`, `style`, `pair`, `rail`, `x`, `offset`, `toe`, `length`, `width`, `height`, `radius`, `fin_length`, `dx` and `dy`. The two flags use 0 or 1. Lengths are in mm and toe in radians. The right and left placements share one group ID. Heights on the skin, the convergence point and mirrored geometry are derived. A native record is matched in order to the recognised standard boxes on reload, so source indices can change after a deletion. The native FinBoxes container is required even when empty.

### Validation, recovery and disk writes

1. `load_s3dx` parses the document, checks for a readable standard section and separates any native extensions. `load_shape` constructs the standard model first. A standard-only request stops here.
2. With one native extension, the supported schema and a Model, it checks both SHA-256 digests of canonical XML with surrounding text whitespace stripped. These checks detect changes and stale snapshots. They do not authenticate the author. A metadata edit inside Board can trigger recovery even when the curves look identical.
3. `unpack` checks units, identities, required features, projection applicability and editability, endpoints and order, finite vector components, allowed point modes and flags, and complete passive split controls. Native X arrays must start at zero, end at the declared length and increase strictly. Fin hardware is restored separately.
4. A rejected snapshot falls back to the standard model with a warning. Standard XML that cannot be interpreted is an open failure. Keep the original and save any recovered model separately.
5. On save, `export_shape` builds the standard representation. `snapshot` writes the model and styles. The writer updates both digests and serializes the document using ISO-8859-1 with explicit end tags. It reloads the bytes and checks warnings, slices, longitudinal curves and fin boxes before passing them to `QSaveFile` for commit. This does not independently validate Shape3D's interpretation.

Undo copies the board and selection. The unsaved-change check compares the current native snapshot digest, including styles and hardware, with the saved digest. Workspace preferences, visibility, clipboard contents and undo history are outside the snapshot.

### Opening and saving a board

`DocumentController.open` validates the selected file before asking about unsaved edits. After confirmation it reads the file again and parses it again only if the bytes changed. This covers Save As to the selected file and standard-only import. A failed read or parse leaves the current board and its history in place.

| Operation | Code path | What to check |
|---|---|---|
| Native S3DX save | `Files.save` → `DocumentController.save_as` → `save_s3dx` → `export_shape` and `snapshot` | Standard geometry uses cm. The BoardLab sibling stores mm, ownership, handles and styles. The writer reloads and compares geometry before committing. |
| Native open | `load_s3dx` → `load_shape` and, when valid, `unpack` | A stale snapshot produces a warning and recovery from standard geometry. The editor clears the native save path. |
| Standard import or export | `load_s3dx(standard_only=True)` or `export_shape` | Section order reverses across the boundary. Handle sides and passive parameters must follow that reversal. |
| FreeCAD export | `export_fc` → `surface_fit` or `skin` → `make_project` | Solid modes fit section controls along the board. Mesh mode leaves the ends open. |

Ordinary undo restores geometry and selection while retaining the latest Save As destination and saved digest. Only Reset snapshots include `ResetState`, which also tracks the path, suggested filename, import name, styles, saved digest and reference. A successful save or export clears any conflicting destination in Reset history. The native XML stores editable design data without UI history. The saved outline uses a separate in-memory copy of the board after fitting on open or writing a successful save. Only the working board participates in recalculation. A `Change.SAVED` event repaints the views without moving the cameras.

[Back to contents](#contents)

## Shape3D exchange

### Supported XML layout

This describes what `io/shape3d.py` and `fin_exchange.py` actually do with unencrypted S3DX. The [Shape3D X manual](https://www.shape3d.com/Support/User_Manual_V9.htm) documents user-facing concepts. It does not establish every XML identifier or numerical code used here. The example is a five-feature Step-Up. Extra channels or other features can change the indexing.

| Shape3D section | BoardLab treatment |
|---|---|
| `Board/Symmetry` | Requires the literal value 6 for the supported symmetric board layout |
| `Number_of_slices`, `Couples_0` … `Couples_N` | Ordered design slices, indexed from zero to count minus one. X comes from the first control point |
| `curveDefTopN`, `curveDefSideN` | Candidate projection definitions. The parent tag selects the plane and `BezierDef/NpCouple` selects the transverse feature |
| `BezierDef/Edited` | 1 gives an optional projection ownership. The three permanent projections always own their coordinates |
| `BezierDef/Bezier3d/Name` | Feature naming input. Endpoint roles and Apex and Rail flags also participate |
| `Otl`, `StrDeck`, `StrBot` | Fallback sources for missing Apex Top, Stringer top Side and Stringer bottom Side respectively. Indexed definitions win. All three roots are omitted on output |
| `SliceTail`, `SliceCenter`, `SliceNose` | Not design slices. Ignored for modelling and omitted from output |
| `ProfilTopDef` | Omitted. Neither this element nor the reference slices are regenerated |
| `StringerMeasurement` | 1 for bottom-stringer ruler, 0 for projected. GUI exports use the current preference |
| `Nb_Boxes`, `NbBoxesFastLoad`, `Box_N` | Counts and numbered fitting groups. See [Fin geometry and XML](#fin-geometry-and-xml) |
| Other layers, display, machining and scene metadata | Existing source XML may retain these. BoardLab cannot keep every unsupported dependency aligned after a shape edit |

### Worked five-point mapping

| Shape3D index k | Role | Top definition | Side definition | BoardLab slice index |
|---:|---|---|---|---:|
| 0 | Stringer bottom | None | curveDefSide0 | 4 |
| 1 | Rail | curveDefTop1 | curveDefSide1 | 3 |
| 2 | Apex | curveDefTop2 | curveDefSide2 | 2 |
| 3 | Deck 1 | curveDefTop3 | curveDefSide3 | 1 |
| 4 | Stringer top | None | curveDefSide4 | 0 |

For N points, transverse index k maps to N − 1 − k. This reverses traversal *within* each slice. The order of the slices remains tail to nose. With extra features, use `NpCouple` and the first section's control flags instead of assuming Apex always has index 2. A label such as `Fin_twin` does not determine the overall board configuration.

### Rail point mapping in NFB-v4.s3dx

This read-only example resolves a transverse Rail point in both S3DX representations. It reports the two coordinate systems, native feature ID and longitudinal projection samples at the same X.

```python
from pathlib import Path
from boardlab.model.entities import TOP, SIDE
from boardlab.model.bezier import value
from boardlab.io.s3dx import load_s3dx
from boardlab.io.shape3d import parse

raw = Path("examples/NFB-v4.s3dx").read_bytes()
board, styles, warning = load_s3dx(raw)
assert warning is None
standard = parse(raw).find("Board")
j = len(board.slices) // 2
section = board.slices[j]
rail = board.longitudinal["Rail"]
k = board.names[::-1].index(rail.name)
nodes = standard.findall(f"Couples_{j}/Bezier3d/Control_points/Polygone3d/Point3d")
print("Shape3D XYZ in cm", [float(nodes[k].findtext(a)) for a in "xyz"])
print("BoardLab curve ID", rail.id)
print("BoardLab X and YZ in mm", section.x, section.point_for(rail.id).position)
for plane in (TOP, SIDE):
    projection = board.projection(rail.name, plane)
    print(plane, projection.editable, value(projection.curve, section.x))
```

The example uses section order to find k. For other designs start with the file's role flags and NpCouple. Never assume the j-th longitudinal knot occurs at the j-th section. To test the exchange layer in isolation, call load_s3dx with standard_only=True. A new set of feature IDs is expected in that case.

### Import sequence and acceptance checks

1. Repair the legacy XML spelling `Ref. point` in tags so the parser can read it. Read the numbered couples and require at least two. Count the controls of the first section.
2. Index the projected definitions by k and view. Reject an out-of-range k. The two endpoints become stringers. On interior points flag bit 2 identifies Apex and bit 1 identifies Rail, with Apex tested first. Fill missing labels according to their side of Apex. Require an Apex and unique names.
3. Supply missing permanent definitions from the corresponding root copies when possible. Read projected length from the last X of Apex Top. Build an empty layout rather than starting from the demonstration board.
4. Reverse section traversal and swap incoming and outgoing geometry. Require stringer Y within 0.001 mm of the centre. Longitudinal sequences must be strictly increasing with projected endpoints within 0.05 mm of the board ends. Snap accepted endpoints to 0 and length.
5. Keep supplied projections, including their extra knots and handles, as manual regardless of editability. Build missing optional projections from sections and mark them automatic. The native BoardLab snapshot restores saved ownership when valid.
6. For older local-height sections, if every bottom section height is within 0.00001 mm of zero while rocker at a station exceeds 0.05 mm in magnitude, add the local bottom rocker to each section's anchor heights. Relative handles remain unchanged.
7. Reject an editable projection whose sampled ordinate differs from its corresponding section point by more than 0.5 mm. Read supported boxes and attach the source bytes for later reuse.

### Bézier fields and coordinate conversion

A curve is a degree-3 `Bezier3d`. BoardLab reads three equally long arrays of `Polygone3d/Point3d` entries. Each entry contains x, y and z in centimetres. There must be at least two anchors. Invalid coordinates and inconsistent array sizes cannot define a supported chain.

| Array or field | Meaning in the adapter |
|---|---|
| `Control_points` | Absolute anchors. Passive anchors also carry u |
| `Tangents_1` | Absolute incoming controls in file traversal |
| `Tangents_2` | Absolute outgoing controls in file traversal |
| `Tangents_1_Passifs`, `Tangents_2_Passifs` | Parent controls used to reconstruct runs containing passive points. Both full arrays are required on passive import |
| `Tangents_m` | Preserved from an existing curve when present. BoardLab neither evaluates it nor computes replacement entries. Meaning and consistency after topology edits remain unverified |
| `Tangent_type_point_j` | Per-point tangent mode, interpreted by plane |
| `Control_type_point_j` | Feature and ownership flags, distinct from tangent mode |
| `Plan` | Writer uses 1 for Top, 2 for Side and 3 for transverse |
| `Open`, `Symmetry` | Writer sets curve Open to 1 for Side and 0 otherwise. Polygon Open is 1. Symmetry is 0 for Side and 6 otherwise |

| Plane | Read into internal pair | Write back as XYZ in cm |
|---|---|---|
| Top | (10x, 10y) | (X/10, Y/10, 0) |
| Side | (10x, 10z) | (X/10, 0, Z/10) |
| Slice | (10y, 10z) | (station X/10, Y/10, Z/10) |

**Worked handle conversion.** A Top anchor (28, 14, 0) cm and outgoing control (32, 13.7, 0) cm become p = (280, 140) mm and outgoing = (40, −3) mm. Export sums the two vectors before dividing by ten. For Slice the incoming side in file order becomes outgoing in model order. A passive parameter of 0.2 becomes 0.8. Reversing a slice also swaps split vectors.

### Tangent and control codes

| File code | Top | Side | Slice |
|---:|---|---|---|
| 0 or unknown | Angular | Angular | Angular |
| 2 | Continuous | Continuous | Continuous |
| 16 | Horizontal | Fixed angle | Vertical |
| 32 | Fixed angle | Horizontal | Horizontal |
| 64 | Fixed angle | Fixed angle | Fixed angle |
| 128 | Passive | Passive | Passive |

This is the reader's interpretation. On a rebuilt curve, Fixed angle writes 64. Vertical in a longitudinal plane also writes 64. Thus a plain round trip can change a mode label without changing the control coordinates. Unchanged curve blocks can retain the original code. At a Top endpoint the editor recognises a vertical Fixed angle direction as Vertical. At a Side endpoint, code 32 keeps the handle Horizontal. Legacy vertical Side handles appear as Angular and keep their original coordinates until edited.

When rebuilding section flags the writer starts with 32, adds 64 when Y is locked, 128 when Z is locked, 2 for Apex and 1 for Rail. For longitudinal controls the writer uses 32 at endpoints and 0 inside. Code 128 in a *control* field and 128 in a *tangent* field are different. On import BoardLab takes optional projection ownership from Edited.

For ordinary spans the writer adds relative vectors to their anchors. An absent arm produces a control at the anchor. For passive runs the ordinary arrays use the split geometry and the Passifs arrays carry parent handles. Point components are written with nine decimal places in cm when a curve is rebuilt.

### Standard XML write policy

| Situation | Standard output |
|---|---|
| New board | Uses `blank.xml`, builds definitions, sections, summary fields and any managed boxes |
| Unchanged imported board | Reuses the original standard bytes when possible. The omission filter and ruler or hardware changes run before this shortcut |
| Only the ruler or boxes changed | Updates the relevant fields without rebuilding geometry when the indexed geometry is complete and unchanged |
| Primary definition came from a root | Creates the indexed definition before saving without the duplicate root |
| Geometry changed | Recalculates summaries, matches existing definitions by name and view and sections by X, updates indices and rebuilds changed Bézier blocks |
| Native save | Adds a fresh BoardLab sibling and formats the XML. Byte-for-byte preservation of the entire original file is not a goal |

The standard adapter compares the model with a fresh reading of its retained source. It does not require a persistent edit log. An unchanged chain can be reused even when a different chain changed. Rebuilding a chain replaces its Bézier block, so arbitrary extra fields inside that block may disappear. Legacy relative heights are exported as absolute geometry on a rebuild. Both indexed definition counters `nbcdTop` and `nbcdSide` are kept at least three times the feature count on rebuild. They are not reliable counts of the visible curves.

**Summary units deserve special attention.** Length, LengthDev, Width, Thickness, Tail_rocker and Nose_rocker are model mm divided by 10. SurfaceProj is mm² divided by 100. The v0.83 writer sets Volume to mm³ divided by **100,000**. A 39 L board therefore writes 390 in that field. This records the implementation's scaling, not a verified universal Shape3D unit. Check a known board in Shape3D before changing the conversion. In the Step-Up example the original field reads 391.821, consistent with 39.1821 L under this interpretation. BoardLab independently calculates about 39.226 L from the imported sections. A resave of untouched geometry can retain the original summary.

[Back to contents](#contents)

## Fin geometry and XML

### Position and handedness

The reference X is a projected distance from the tail in the model. The dialog applies the selected ruler. On a rail lock the positive reference Y equals the sampled Apex half-width minus the stored distance in from the rail. With a stringer reference the offset is Y itself. A centre group has zero Y, toe and lateral adjustment. The other hand of a side group reflects the full placement across the stringer.

Let θ be positive inward toe in radians. Let L be box length, dx and dy the local adjustments, and (X,Y) the positive reference. In plan, v = L/2 + dx. BoardLab positions the footprint centre at (X + v cos θ + dy sin θ, Y − v sin θ + dy cos θ). The guide crosses the stringer at projected X + Y/tan θ. At zero toe, the guides run parallel and there is no finite convergence point. Distance *ahead of the nose* is the crossing X minus projected board length.

### Worked Step-Up example

| Quantity | Centre | Side pair |
|---|---:|---:|
| Reference X, projected mm | 90.68002 | 287.43505 |
| Absolute reference Y, mm | 0 | 146.50033 |
| Rail lock | Off | On, about 35.36 mm in |
| Box length × width × depth, mm | 150 × 32 × 15.5 | 150 × 32 × 15.5 |
| Corner radius, mm | 16 | 16 |
| Local dx, dy, mm | −15, 0 | −15, 3.2 |
| Measurement length, mm | 101.6 | 101.6 |
| AngleOz, radians | 0 | 0.0469 |
| Forward convergence distance from reference, mm | Undefined | 3,121.38379 |

The side pair therefore points inward about 2.687°. The crossing lies at X ≈ 3,408.82 mm from the tail, about 1,445.80 mm beyond this board's projected nose. A convergence value larger than the board length is entirely plausible. The toe guides in the viewport may end at its boundary before reaching that point.

### Toe, surface tilt and cant

The [Shape3D X manual, plug positioning](https://www.shape3d.com/Support/User_Manual_V9.htm#:~:text=The%20tilt%20angle%20can%20also) uses **toe = fin length × sin θ** and the projected axis-distance relationship **Y / convergence = tan θ**. The v0.83 FinDialog instead uses **toe = measurement length × tan θ**. The two toe readings are about 4.7633 and 4.7685 mm for the example. They agree at typical fractional-inch display precision. The mathematical distinction is whether the specified run follows the angled line or its X projection. For comparison use θ or convergence. Do not silently reinterpret saved angles.

Hardware cant belongs to the handed fitting in the current design. There is no numeric cant field. The two surface angles describe how the box follows the underside. A centre box with zero hardware cant can still pitch with the rocker. For generated placement, BoardLab samples the lowest section intersection at the reference and centre. It estimates gradients at the centre using ±1 mm probes, shortened to at most one sixteenth of the smaller box dimension for miniature boxes. Ox uses the negative arctangent of the lateral gradient and Oy the arctangent of the longitudinal gradient. These signs and the centre transform describe the adapter, pending direct verification in Shape3D.

A rigid tangent plane approximates a curved, possibly channelled surface. In the Step-Up file the original reference heights are about 44.66 and 26.05 mm. BoardLab's local underside evaluation gives about 42.85 and 24.85 mm. Preserving an original placement and recomputing one can therefore give different results. A preview overhang warning samples the rounded boundary against the Apex curve. It does not check pocket depth, overlap, rail thickness or collision with other hardware.

### Standard box dictionary

Legacy `Fin_System_N/Box` groups use a rear reference (`Ref. point`, normalised to `Ref_point` on read). For supported style 3 boxes BoardLab uses zero local shift, half the diameter as corner radius and the centre spacing `C1C2` as the toe measurement run. These are import assumptions. Side toe comes from `atan(Y / PtConvergence)` for positive convergence distances. The legacy `Angle` can occur even on a centre box and is not interpreted as plan toe. The system count can include both hands of a pair, so the importer reads actual numbered groups. The two numbering schemes are independent. If the same placement appears in both, the modern definition wins.

| Shape3D field | BoardLab interpretation or write policy |
|---|---|
| `Box_N/Box/Name` | User label. The group flags determine handedness |
| `Style`, `Style2` | Recognises 3 as the provisional Futures mapping. No verified FCS style number is assumed |
| `Even`, `Central` | 1/0 for a mirrored pair, 0/1 for a centre box |
| `Face`, `FixedTail`, `RefPointCenter`, `SymNoseTail`, `AutoAjusteSurface` | Supported values are 1, 1, 0, 0 and 1 respectively. The importer assumes those values and style 3 when corresponding checks have no field |
| `Length`, `Width`, `Height`, `CornerRadius` | Footprint dimensions and depth. Convert cm to mm. Radius cannot exceed half the smaller plan dimension |
| `FixedRail`, `DistRail` | For a locked pair, derive the offset from current Apex Y minus PointRef Y to avoid rounding the original position. Write DistRail only for rail lock |
| `PointRef/Point3d` | Input x and y establish placement. Recomputed z follows the underside |
| `PointRefDx`, `PointRefDy` | Local centre adjustments in cm in the file. These are not toe components |
| `PointCenter/Point3d` | Preserved on untouched boxes. Recomputed from footprint and surface for new placements |
| `AngleOz` | Inward plan angle in radians. The dialog displays degrees |
| `FinLength` | Length used for toe entry, distinct from the footprint length |
| `PtConvergence` | For positive distances the reader uses atan(Y/distance) if within 0.000051 rad of AngleOz. Otherwise the angle wins. Removed for parallel boxes |
| `AngleOx`, `AngleOy` | Estimated mounting tilt when placement is generated |
| `CutCNC` | Set to 0 when projecting new or changed placements. Original flags can survive an unchanged group or a name-only change |
| Display, weight, material, margin and label fields | Existing group metadata generally survives. New boxes use limited defaults. BoardLab has no complete editor for these settings |

Imported groups outside this supported subset can remain in XML without appearing in Fin boxes. Missing or invalid fitting data can also leave an opaque group. On structural changes the writer fills managed slots, preserves unrelated groups in order, appends extra managed boxes and renumbers wrappers and counts. After a board geometry change, managed boxes are projected again. Unsupported fittings do not follow new geometry automatically.

[Back to contents](#contents)

## FreeCAD and surface construction

### From a section to a solid

`freecad_export.py` generates an FCStd archive directly. NumPy handles sample arrays, SciPy fits splines and OpenCascade through OCP builds the boundary representation. The Qt editor is not required to call the exporter. The file contains FreeCAD geometry and display groups. It does not contain a live BoardLab constraint solver or a reversible S3DX project.

1. **Control net.** At each X, `net` takes the transverse chain and forms four XYZ controls for every neighbouring pair. A five-point section gives four cubic strips per half. Adjacent strips share a boundary.
2. **Longitudinal sampling.** For board length L use X = L(1 − cos u)/2, with u from 0 to π. The base grid has 161 positions and concentrates samples near the tips. Convert every design X into angular coordinates. Remove grid samples within 0.001 radians of a design value and insert the exact design positions.
3. **Spline fit.** Interpolate the array of controls with cubic B-splines along u. Set the second and penultimate longitudinal control X values to 0 and L respectively. Surface parameter u is an angle-like parameter, distinct from both projected distance and a passive point's local u.
4. **Mirroring and closure.** Build a bicubic surface for each strip. Reflect Y and reverse traversal on the opposite half. Use end isocurves to assemble cap wires at the tail and nose. Sew faces with a 0.00001 mm tolerance. Require one shell with no free edges, make a solid, orient it and run the OpenCascade validity check.
5. **Assembly.** The two solid modes share the same fitted solid. A group of longitudinal edges and a group of section edges support inspection. Hide these groups to inspect the skin alone. No fin box subtraction, laminated layers or machine toolpaths are generated.

### Design curves and dense inspection curves

The export dialog permits 3–250 tracks per half and 2–500 sections including ends. Mesh settings allow 3–600 stations and 1–64 intervals per transverse span.

In mode 0 the longitudinal edges follow the named boundaries of the fitted surface. These are three-dimensional B-splines. An editable Top projection and a Side projection can have different knots. The exporter therefore does not simply combine their control arrays by index. The design slices are taken from the section nets at exact saved X.

In mode 1 the line count includes both stringers. With fewer tracks than named features the exporter keeps the stringers and Apex and fills remaining slots with separated features. For more tracks, it estimates span lengths at 65 sections using 33 transverse samples. Wider strips receive more interior tracks. Interior positions use arc-length fractions and an adaptive spline approximation. The 0.002 mm check is a sampling target for those extra lines, not a global surface error bound. Dense sections are equally spaced in projected X. Bisection in the fitted parameter locates each section.

### Open mesh

Mode 2 samples the board independently, mirrors the interior section samples and shares the stringer vertices. It joins adjacent rings with two triangles per quad. Let S be the number of transverse spans per half, M subdivisions per span and N longitudinal stations. Each ring has 2SM vertices. There are N × 2SM vertices and (N − 1) × 4SM triangles before any external processing. The default five-feature board has four spans. At 161 stations and 12 subdivisions this gives 15,456 vertices and 30,720 triangles. Both ends remain open.

### Headless export example

Run from the extracted application folder after installing the CAD dependencies. This example creates a file and refuses to replace one with the same name.

```python
from pathlib import Path
from boardlab.model.board import Board
from boardlab.io.freecad_export import export_fc

board = Board()
data = export_fc(board, mode=1, n=20, m=50, title="BoardLab example")
with Path("BoardLab_example.FCStd").open("xb") as stream:
    stream.write(data)
```

### Diagnosing a CAD discrepancy

Start by comparing a named design section at the same projected X. Verify units and the chosen ruler first. Next compare intermediate sections, followed by the solid and only then its display tessellation. A coarsely displayed BREP edge can look faceted. Increasing dense track count cannot repair an underlying section problem. If stitching fails, inspect collapsed spans, overfolds, self-intersections and end sections. Export an open mesh to localise the defect. Do not treat the open mesh as a watertight volume reference.

[Back to contents](#contents)

## Source map

Paths are relative to `boardlab/` unless marked root.

| File or folder | Responsibility |
|---|---|
| Root main.py and editor.py | Desktop launcher and backwards-compatible launch command |
| application.py | Session construction, joint scaling and reset |
| state/document.py, state/workspace.py | Document identity, workspace, selection and preferences |
| controllers/document.py | Open, recovery, dirty check, native save, export and curve styles |
| controllers/editing.py | Constrained editing, measured entry, topology, scale and fin operations |
| controllers/history.py | Snapshot, rollback, transaction boundaries, undo and redo |
| controllers/selection.py | Selection, visibility, scan and resolving unavailable handles |
| controllers/underlays.py | Qt-free image fitting, transforms, visibility and editing gestures |
| views/dialogs/images.py | Non-modal panel, shortcut and original pixel storage |
| views/image_layer.py | Image decoding, camera projection, edge picking and screen handles |
| controllers/guides.py, controllers/fitting.py | Replacement, guide history, preview invalidation and fit application |
| model/guides.py, model/curve_fitting.py | Physical coordinate series, fixed fitting policy, residuals, fairness and numerical solver |
| model/guide_sampling.py | Sample the selected projection or slice surface, including folded rails and interior extrema |
| model/fit_geometry.py | Propagate fitted positions to dependent curves while preserving point types and passive subdivisions |
| io/guide_points.py | Plain pairs, clipboard text and optional native XML |
| io/guide_csv.py | Read and write rectangular multi-view measurement files |
| controllers/guide_exchange.py | Validate targets and units, resolve nearest station, convert readings and define reversible guide edits |
| views/guide_layer.py | Surface colours, measurement crosses, pointer placement, picking, nudging and pink preview |
| views/dialogs/guides.py | Non-modal measurement editor, surface choices and temporary edit lock |
| views/dialogs/guide_entry.py | Coordinate editor, acceptance of precise suggestions and keyboard navigation |
| views/dialogs/guide_table.py | Numeric row ordering, selection, source indices, coordinate edits, clipboard and CSV |
| views/dialogs/guide_fit.py | Smoothness controls, worker dispatch, progress, cancellation and result presentation |
| controllers/ghost.py | Independent reference board, pose and transformation caches |
| controllers/events.py | Typed synchronous notifications |
| model/board.py, model/entities.py | Board API, persistent identities, sections and longitudinal projections |
| model/bezier.py, model/joins.py | Cubic controls, subdivisions, activation, passive runs and shared join rules |
| model/fitting.py, model/section_join.py | Inverse subdivision, fixed-X longitudinal fits and arc-length slice fits |
| model/rules.py | Shared point definitions, tangent choices, ownership, locks and reasons for blocked edits |
| model/constraints.py, model/editing.py | Apply constraints to point motion, tangent edits and profile paste |
| model/topology.py, model/projections.py | Structural changes, automatic tangents and cross-view propagation |
| model/longitudinal/ | Method registry, reference frames, virtual stations and constrained handle fitting |
| controllers/interpolation.py, views/interpolation.py | Resolve pending projections at transaction boundaries and run numerical work on a Qt worker |
| model/interpolation.py, model/geometry.py | Section sampling, extrema, area, volume and calculated curves |
| model/measurements.py, units.py | Ruler transformation and formatting |
| model/ghost_geometry.py, model/fins.py, model/template.py | Rotated reference geometry, hardware and the five-slice test board |
| io/s3dx.py, io/shape3d.py, io/blank.xml | Native snapshot, standard reader and writer, fresh board XML template |
| io/fin_exchange.py, io/freecad_export.py | Fin interchange and optional FCStd assembly |
| views/main_window.py, views/toolbar.py, views/sidebar.py | Window, shortcuts, toolbar, selection inspector and curve controls |
| views/widgets.py, views/palette.py | Shared widget factories, style sheet, colours and axes |
| views/canvas.py, views/camera.py | Qt event entry points, fit, pan, zoom and coordinate transforms |
| views/interaction.py, views/picking.py, views/context_menu.py | Pointer and key gestures, screen hits, overlapping points and menu actions |
| views/rendering.py, views/ghost_layer.py, views/overlays.py | Per-frame rendering, reference geometry and incremental overlay calculation |
| views/file_menu.py | Desktop menu, confirmation, path selection and QSaveFile |
| views/dialogs/geometry_rules.py | Read-only reference built from the model definitions and opened from Preferences |
| views/dialogs/ | Preferences, curve styles, ghost, scale, fins and volume widgets |
| Root compare_engines.py and compare_views.py | Isolated v0.63 regression comparisons |

### Controller and view lifecycle

1. The canvas turns Qt input into a projected position. `picking.nearby` ranks eligible screen hits. The overlap chooser resolves ambiguous points.
2. `SelectionController` tracks the key and handle. `History.begin_drag` takes one copy. Each move calls `EditingController.update_drag` using that baseline. `History.cancel_drag` restores the copy. `History.end_drag` records a single changed state.
3. Discrete edits use `EditingController.apply`. Exceptions restore the original board and selection before propagating. Unchanged geometry preserves redo. A changed edit clears redo and retains at most 100 snapshots. Styles affect the dirty check independently of geometry undo.
4. `Editor.on_change` dispatches notifications. Selection syncs the inspector. Drag previews suspend derived calculations. Completed edits schedule volume and curve updates. Structural edits rebuild the controls and reconcile camera framing. Ghost-only changes request repaint without touching document history.
5. `Frame` draws the grid, references, working section or longitudinal curves, markers, selection and labels. The longitudinal layer also paints calculated curves and Top hardware. Only working anchors and handles populate ordinary hits. Ghost strokes have their own picking paths.

### Fitting algorithm

The measurement controller replaces immutable coordinate tuples on the board or selected Slice. A session ID keeps measurement history associated with each slice through reindexing and scaling. Deleting a slice removes its sets. Board undo restores the slice and measurements. If the next guide undo references a deleted slice, restore that slice first. Ordinary board undo retains the current measurements. A separate guide history tracks the most recent 100 measurement changes. Opening a document or changing board identity clears that history. Measurements have no dependency on selection or drawing pixels.

**Placement and exchange.** The view maps a pointer position through the camera and resolves the nearest boundary pixel. The controller clamps canvas X to the board interval. `Guides.place` applies `model.guides.boundary` to clicks, edits, drags and nudges. Drag checks use the original point so passing through an endpoint does not trap the pointer. File intake follows a separate validation path. `guide_exchange.prepare` resolves file metadata into an `Entry`. `Guides._install` swaps only the affected fields and returns their inverse for undo or redo.

**Entry and precision.** `GuideEntry` supplies a selected suggestion only in the last row. The first coordinate is held in millimetres until the second is committed. For longitudinal curves, X is converted to projected distance before sampling. For a Slice, `guide_sampling` splits the chain at the named Apex and combines cubic intersections with endpoints and derivative roots. This includes tangential contacts and vertical spans. The table formats the displayed value separately from the exact suggestion.

**Ruler corrections.** `Guides.change_ruler` converts the stored projected X through the previous ruler to recover its exact reading. For **Keep X values** it applies the inverse of the new ruler and validates all pairs before replacing the set. Ruler reinterpretation and multi-view imports include ruler state in guide history. Ordinary point edits leave the active ruler alone.

**Display order.** Each `MeasurementItem` carries its source index and an unrounded numeric key. `GuideTable.render` suspends sorting while pairing coordinates and residuals by source index. Qt then reorders complete rows. Selection, editing and deletion resolve back to the source index. Clipboard and active-table CSV output traverse the visible rows. The solver reads the board's original tuples, so sorting cannot change its summation order or the starting geometry.

**Preview lifetime.** `Fitting.start` creates a detached board and revision token. `FitPanel.start` submits a `FitJob` to the Qt thread pool. A zero-range progress bar animates in the normal GUI event loop. The worker uses no widgets. Its queued result returns to `FitPanel.complete` on the GUI thread. Only a result matching both the running job and the controller revision may become a preview.

`FitPanel.discard` invalidates the revision, signals cancellation and releases the edit lock. The optimiser checks for cancellation at objective evaluations. A late reply cannot clear the busy state of a newer job. Failure to start a worker and numerical errors also restore the cursor and editor. `Fitting.apply` calls `EditingController.replace` once with the verified current candidate.

**Numerical method.** The solver uses bounded SciPy nonlinear least squares. Longitudinal errors use bisection to solve each cubic at fixed projected X. For a transverse observation, the solver seeds a nearest-point search on each cubic of the chosen surface and refines it with bounded Newton iterations, comparing endpoints too. Both components of the separation vector enter the objective. This is a numerical approximation for folded profiles.

**Smoothness conversion.** The interface calls `smoothing_weight(alpha)` once when building the fit options. At α = 0 the weight is exactly zero. For positive α the mapping is λ = 10^(10α − 6). Each 0.10 increase multiplies a positive weight by ten. The headless API continues to accept λ directly in `FitOptions.smoothing`.

| α | 0.00 | 0.20 | 0.40 | 0.50 | 0.60 | 0.80 | 1.00 |
|---|---|---|---|---|---|---|---|
| λ | 0 | 0.0001 | 0.01 | 0.1 | 1 | 100 | 10,000 |

The objective is the mean squared distance in mm² plus λ times the mean squared change in signed turning angle scaled by 100 mm per radian before squaring. Fairness samples each fitted surface separately at 33 equal arc-length positions on a densely sampled polyline. It approximates curvature variation. The statistics exclude this penalty. The solver searches locally from the current geometry, with up to 90 function evaluations under SciPy's evaluation count. The Guides window reports when the iteration limit is reached. Review it before committing.

**Permitted changes.** `FitOptions(surface, target, station, smoothing=0.1)` has no constraint switches. `Variables` excludes fixed anchors and externally owned coordinates from the optimisation vector. `Variables.build` works from a fresh copy of the control chain at every evaluation. Nonzero handles may scale to between 5% and 300% of their original lengths, subject to the available span. Length multipliers start at 1 so an angle on its bound cannot leave the optimiser with a vanishing initial step. A zero-length handle may grow up to the adjacent chord length. An absent handle stays absent. A common rotation preserves Continuous joins. Angular rotations are independent. Longitudinal handles must point into the adjoining X interval.

**Passive controls and propagation.** For a longitudinal passive knot the model solves the new parent cubic at the original projected X before subdividing it again. Slice fitting holds the horizontal components of passive parent spans fixed and protects Side-owned heights. A stringer arm on such a span may still change its vertical component if the passive heights are free. Installation samples a fitted projection at every design section including tail and nose and updates affected slice-driven projections. If a passive span cannot meet its ownership constraints, fitting reports the conflict and leaves the working board untouched. Inspect thickness and possible crossings before using a fitted shape for manufacture.

#### Fitting without Qt

This example uses the supplied starter board and synthetic Side measurements in mm. Run it from the release root with NumPy and SciPy installed. The controller handles history while the model solves synchronously on the copy.

```python
from boardlab.application import BoardLabApplication
from boardlab.model.curve_fitting import FitOptions, residuals, solve, statistics
from boardlab.model.entities import BASE, SIDE

app = BoardLabApplication()
nose = app.document.board.length
points = (60j, 300 + 25j, 800 + 2j, 1200 + 8j, 1500 + 30j, 1800 + 100j, nose + 111j)
app.guides.replace(SIDE, points)
options = FitOptions(SIDE, BASE, app.workspace.selection.station, smoothing=0.1)
revision, detached = app.fitting.start(options)
candidate, converged = solve(detached, options)
print("Original RMS and max (mm)", statistics(residuals(detached, options)))
print("Preview RMS and max (mm)", statistics(residuals(candidate, options)))
if converged and app.fitting.receive(revision, candidate):
    app.fitting.apply()
    app.history.undo()
else:
    app.fitting.cancel()
assert app.guides.points(SIDE) == points
```

### Extension points

| Intended change | Start in | Also check |
|---|---|---|
| New fitting rule | model/curve_fitting.py and model/fit_geometry.py | Both projections, Slice ownership, passive knots, tangent modes and S3DX round trips |
| New point or handle rule | model/rules.py for policy and model/constraints.py for geometry | Geometry Rules, sidebar, headless queries, numeric entry, keyboard nudges, dragging and undo |
| New curve or slice operation | topology.py and projections.py | IDs, passive spans, selection restoration, standard and native round trips |
| Different intermediate shape | interpolation.py | Scanning, insert slice, hardware heights, dimensions and CAD |
| New calculated overlay | geometry.py and overlays.py | Cache invalidation, view fitting and exclusion from project geometry |
| New persistent point field | bezier.py and s3dx.py | Editing, copying, equality, recovery, standard mapping and tests |
| New plug style | model/fins.py and io/fin_exchange.py | Recognised flags, defaults, drawing, source preservation and untouched imports |
| New file type | file_menu.py and a separate adapter | Keep path selection and disk commit outside geometry |
| New display unit | units.py | Rulers, pasted numeric values, fractional round trips and fin dialog |

Use Board methods for edits. Keep widget state out of the model and unit conversions at the interfaces. A new derived readout should have a clear source and invalidation rule. Only persist enough information to reproduce the user's design decisions.

[Back to contents](#contents)

## Troubleshooting

| Symptom | Likely explanation | Check first |
|---|---|---|
| Preview fit is unavailable | Missing key measurement anchors or a projected X outside the board | Check the target, units, X convention and both surface sets if Fit both is selected |
| A large error remains at the nose or tail | Sparse measurements or smoothing | Include an endpoint measurement and compare previews at lower smoothness |
| A point changes rows after an edit | Its sort key changed | Use the highlighted cross and column arrow to follow the measurement |
| An error changes sign or position when previewing | The error now refers to the pink candidate | Cancel preview to see the original errors and order for that sort |
| An editor control is disabled during preview calculation | An active worker owns a detached copy | Wait for the moving bar to disappear or choose Cancel preview |
| A slice point will only move vertically | Top owns its Y | Inspect the Top checkbox and whether the feature is a stringer or Apex |
| An anchor will not move but a handle will | Both coordinates are driven, or the anchor is constrained | Check both projections and the tangent mode |
| Changing a handle affects the opposite arm | Continuous mode | Compare the opposite length before and after. Choose Angular to break directional coupling |
| A passive point has no handles but neighbouring points have split fields | The point belongs to a parent span | Inspect u and the nearest active endpoints |
| A projection dot is grey or remains after toggling | It is an existing knot in a locked projection | Inspect ownership before deleting anything |
| A new X reads differently after changing rocker | The ruler follows the bottom stringer | Compare projected X and stringer distance |
| A tiny nudge appears to do nothing | Display rounding or a constraint absorbs the requested change | Use decimal mm and inspect the permitted axis |
| Side looks overly steep | Vertical exaggeration is active | Check V/H and restore 1× |
| Calculated curves briefly disappear | An edit invalidated the cache | Finish the drag and wait for the batch to complete |
| A group appears in XML but cannot be selected | Unsupported plug configuration or incomplete fields | Compare flags with the standard box dictionary. Inspect original XML before editing |
| Fin position changes after a shape edit | Rail locking or underside placement was recomputed | Compare PointRef X/Y, rail distance, centre and surface angles separately |
| Shape3D opens the file but styles disappear on return | The native extension may be absent, stale or skipped | Use Ctrl+O on the native project. Keep a separate plain copy |
| Import reports no readable board | Missing standard geometry, incompatible document or encryption | Compare import results for the supplied plain demo and a known readable original |
| A solid fails but a mesh can be displayed | The mesh has no closure requirement | Check sections, end caps and the reported sewing or validity error |
| CAD dependencies appear missing after installation | Different Python environments may be active | Compare `python -c "import sys; print(sys.executable)"` with the VS Code interpreter and run `python -m pip show scipy cadquery-ocp-novtk` |

[Back to contents](#contents)

## Verification and maintenance

### Automated checks

The full suite includes offscreen Qt integration tests. The development checks use `requirements-dev.txt`. Solid and mesh tests additionally require `requirements-cad.txt`. Commands run from the repository root in Windows CMD with the project interpreter.

```cmd
python -m unittest discover -s tests -t . -v
python -m ruff check boardlab tests main.py editor.py compare_engines.py compare_views.py
python -m ruff format --check boardlab tests main.py editor.py compare_engines.py compare_views.py
python -m mypy
```

The Qt-independent test commands are `python -m unittest discover -s tests/controllers` and `python -m unittest discover -s tests/model`. The full suite adds offscreen Qt integration tests. Mypy checks the application, controllers, state and units. The Qt widgets and numerical engine are outside that type-check scope. The tests protect numerical and visual behaviour under the same runtime. They do not independently establish Shape3D compatibility.

### Test coverage by module

| Module | Purpose |
|---|---|
| test_scale.py | Geometry, fin hardware, passive handles, file round trips, keyboard entry, reset and undo |
| test_ghost.py | Reference isolation, filters, scanning, dragging, nudging, rotation, plane cuts and unloading |
| test_guides.py, test_guide_points.py | CSV, native persistence, separate history, numerical fits, shared Apex, preview and apply |
| test_point_rules.py, test_geometry_rules_dialog.py | Headless permissions, rejection reasons, undo, sidebar and reference agreement, read-only display and pending preferences |
| test_endpoint_tangents.py | Top and Side end constraints, legacy modes, Slice stringer slopes, passive spans, paste, insertion and native and plain S3DX reload |
| test_curve_fitting.py | Adjustable endpoints and fixed X, Slice ownership, tangent modes, vertical starting tangents, dependent passive spans and S3DX reload |
| test_fit_preview.py | Background delivery, responsive event loop, editing lock, cancellation, stale replies, worker errors and cursor restoration |
| test_guide_sampling.py | Folded surfaces, geometric maxima, smoothing map, ruler history and native storage |
| test_guide_exchange.py | Mixed units and rulers, independent slices, structural undo, partial files, invalid rows, exact and nearest station selection, legacy CSV and atomic undo |
| test_guide_entry.py | Independent surface visibility, canvas and keyboard entry, boundary locks, duplicate prevention, CSV restoration, precise suggestions, swatches, ruler prompt, slider and export messages |
| test_guide_sorting.py | Header clicks, numeric ordering, selection and editing, missing errors, fractional display, CSV and identical fit results after sorting |
| test_editor.py | Save on reopen, Reset undo and redo with Ctrl+S, saved outlines, Qt interaction, selection, history, display and viewport stability with pointer readings in all four unit formats |
| test_geometry_edits.py, test_units.py | Geometry operations and ruler formatting without Qt |
| test_interpolation.py (controllers and integration) | Per-curve tangent settings, method selection, fixed saved outlines across recalculation, ghost matching, station reconciliation, local deletion fits and drag history |
| test_superset.py | Slice 2 curvature and tail width, sampling weights, selective retries and fallback |
| test_longitudinal_clearance.py | Folded sections, nonnegative Top widths and angular controls |
| test_application.py | Transactions, undo, rollback, scaling, hardware, ghost isolation, file validation, Save As on open and document identity across Reset |
| test_architecture.py | Dependency direction, cycle detection and headless launch |
| test_engine.py | Feature identities, projections, subdivisions and snapshot associations |
| test_passive.py, test_passive_joins.py, test_passive_splits.py | Parent spans, Remove and Passive equivalence, geometric error, projection locks, sliding on folded curves, consecutive subdivisions, reactivation, insertion and file round trips |
| test_calculated.py | Section extrema, read-only curves and display behaviour |
| test_s3dx.py | Standard and native reads, writes and recovery |
| test_release.py | Rail profile order and cross-board compatibility, measurement and release-level regression checks |
| test_volume.py | Tapered prism with known quarter volumes, fitted curve bounds, section edit and history |
| test_fins.py | Fin placement, linked readings, rail locking, opaque XML, round trips, undo and Top-only drawing |

### Release verification procedure

1. Start BoardLab and check the current NFB-v4 geometry. Verify Auto-fit on the nine derived projections after startup and Reset. Save a native copy and export a plain copy, then compare geometry, styles and IDs. On Slice 2, check that Apex Y stays fixed and Z moves only when Side Edit is off. Choose Angular on each Slice stringer, drag its handle up or down, then switch to Horizontal and undo. Check both tail and nose. Top Apex should offer Angular and Vertical. Both Side stringers should offer Angular and Horizontal. Choose Horizontal and confirm that dragging the handle keeps it level with its anchor.
2. Enable Auto-fit for Rail in both views. Enable Top Edit, move a Top handle, then disable Edit. Check Auto-fit is clear for Top and checked for Side. Recalculate, verify the manual handles survive, then check Top Auto-fit and undo.
3. Insert and remove a slice, a projection knot and a longitudinal feature separately. Undo each operation. Inspect the passive controls of adjoining spans.
4. Save, reopen, save again and compare native model data. Import the standard section independently. Inspect planes, section order, tangents, omitted roots, hardware and summary fields.
5. Compare hardware at fixed Y and fixed rail offset. Change only the side toe and check that the centre group's geometry and all board curves stay unchanged.
6. Inspect the exported standard copy in Shape3D when available. Compare the same projected X before judging a discrepancy. Check volume and the plugs independently.
7. Export the two solid modes and an open mesh. Compare solid validity and geometry separately from inspection curves and mesh appearance.

### Fitting verification procedure

1. In the starter board, open Guides → Side and paste the [sample measurements](#measured-guides-and-fitting) in mm. Record the starting RMS and check the current tail and nose Z.
2. Click Error twice. Confirm that the sign order reverses, the numbers run from 1 down the table and the entry row stays last. Select an interior measurement and check its yellow cross. Check the green tail and blue nose crosses and their matching bold rows.
3. Preview. For a long calculation, check that the bar moves, the measurement controls are disabled and Cancel preview restores editing. Preview again, then sort by X and confirm that the pink candidate stays visible.
4. Apply and check that endpoint X stays fixed and Z follows the measurements. Undo and redo, then save and reopen the native S3DX. Confirm the measurement tuples are still in entry order. Export a plain copy and compare the applied geometry separately.
5. Repeat in Slice with both surfaces. Check both stringer positions and every Y. Drag the shared red point inward and undo. Verify Apex Z stays fixed when Side owns it. Inspect the control point types and shared tangent. Change the target to invalidate the preview.

### Comparing implementations

Run the following from the v0.89 directory with the original v0.63 source extracted to a separate directory. Use a trusted local source tree. The two implementations run in separate Python processes.

```cmd
python compare_engines.py ../BoardLab_v0.63 --demo --cad
python compare_views.py ../BoardLab_v0.63
```

The `--demo` option loads the current NFB-v4 example in both engines. The comparison checks geometry and tangent data. Dedicated tests verify the new deletion policy separately.

The visual comparison uses the same five-slice test board in both releases. It hides the newer Images and Guides toolbar buttons for the v0.63 comparison and checks the remaining window and three individual views across seven states under the same offscreen Qt runtime. Differences in fonts or rendering environments can change pixels. The engine comparison always runs the template. Additional filenames are optional. Omit --cad without the CAD dependencies. Each run compares geometry and handle records after structural changes and 500 seeded operations, 1,001 sections before and after editing, canonical standard XML excluding fin box subtrees and the seven intentionally omitted elements, and the native reload. CAD mode compares BREP and mesh files inside the FCStd archives. The comparison ignores random native IDs. The separate engine tests exercise these ID relationships. Agreement with v0.63 cannot establish how Shape3D interprets the output.

[Back to contents](#contents)

## Code index

[bezier](#module-bezier) · [canvas](#module-canvas) · [compare_engines](#module-compare_engines) · [rules](#module-rules) · [constraints](#module-constraints) · [editing](#module-editing) · [main window](#module-main-window) · [controllers](#module-controllers) · [entities](#module-entities) · [shape3d](#module-shape3d) · [file_menu](#module-file_menu) · [fin_exchange](#module-fin_exchange) · [fin dialog](#module-fin-dialog) · [fins](#module-fins) · [measured guides and fitting](#measured-guide-modules) · [fitting](#module-fitting) · [freecad_export](#module-freecad_export) · [geometry](#module-geometry) · [ghost](#module-ghost) · [ghost_geometry](#module-ghost_geometry) · [interpolation](#module-interpolation) · [measurements](#module-measurements) · [board](#module-board) · [overlays](#module-overlays) · [projections](#module-projections) · [scale dialog](#module-scale-dialog) · [s3dx](#module-s3dx) · [template](#module-template) · [topology](#module-topology) · [units](#module-units)

This index covers the main interfaces and numerical helpers. The [source map](#source-map) distinguishes geometry algorithms from editing controllers. Properties are accessed without parentheses. `Point` is an alias for `ControlPoint`.

### Module bezier

| Symbol | Responsibility |
|---|---|
| `unit(v)` | Return a direction of length one, using positive horizontal for a zero vector. |
| `cubic(a, b)` | Return the four absolute controls from a to b, including both anchors. |
| `blend(a, b, t)` | Interpolate a scalar or vector from a to b at fraction t. |
| `subdivide(a, b, t)` | Split a cubic at parameter t and return the new interior Point. |
| `passive_runs(points)` | Yield the two active endpoints of each subdivided cubic. |
| `rebuild_run(points, lo, hi)` | Subdivide the original parent at absolute u values, in order. |
| `slide_knot(points, index, target, vertical_scale)` | Move a passive subdivision between its immediate neighbours on the parent cubic. |
| `release_runs(points, index=None)` | Keep exact segment geometry when topology or a constraint breaks a run. |
| `insert_knot(points, index, t)` | Split the visible span after index and insert an active point, preserving passive neighbours. |
| `activate_knot(points, index)` | Split the parent once, retaining passive siblings on either side. |
| `locate(points, x)` | Return (span index, local parameter, position) for projected X in mm. |
| `value(points, x)` | Sample half-width Y in Top or height Z in Side at projected X. |
| `crossings(a, b, y)` | All interior intersections with a constant lateral Y, including folded rails. |
| `split_at_x(points, x)` | Insert a knot in place at projected X and return its list index. |
| `reference_span(points, x0, x1)` | Endpoint handles of the reference restricted to [x0,x1]. |
| `slope_blend(lower, upper, f)` | Blend two tangent slopes and their X extents separately. |
| **Point2D** | Horizontal and vertical coordinates in the current plane, in mm. |
| `Point2D.from_vector(cls, vector)` | Expose a kernel position as a pair of named coordinates. |
| **BezierCurve** | Ordered ControlPoints shared by transverse and longitudinal geometry. |
| `BezierCurve.controls(self, index)` | Return four absolute positions defining the span after index. |
| `BezierCurve.sample_x(self, x)` | Sample a longitudinal projection. |
| **ControlPoint** | One Bézier anchor and the handle vectors on either side of it. |
| `ControlPoint.position` | Absolute anchor in the current view. |
| `ControlPoint.segment(self, side)` | Return the relative handle for a rendered span, preferring its split control. |
| `ControlPoint.copy_tangents(self, source)` | Transfer relative handles and their constraints without moving the anchor. |
| `ControlPoint.at(self, part)` | Return an absolute edit target, or None for a hidden or absent handle. |

### Module canvas

Canvas is the thin Qt entry point. Camera methods delegate to camera.py. Picking and menu calls go to picking.py and context_menu.py. Keyboard and mouse events go to interaction.py. Frame in rendering.py owns one paint pass. Its layers are grid, references, section or longitudinal, handles, selection and labels. The volume chart and incremental calculated overlays have their own widgets.

| Symbol | Responsibility |
|---|---|
| **Canvas** | Paint a single board view and translate Qt input into editor actions. |
| `Canvas.__init__(self, editor, view)` | Bind this view to the shared editor and initialise its camera and gestures. |
| `Canvas.offset(self, index)` | Return a visual Z shift in mm for bottom-aligned slice comparisons. |
| `Canvas.fit(self)` | Recompute the camera framing from the geometry in this projection. |
| `Canvas.scales(self)` | Return pixels per mm on each axis, including Side vertical exaggeration. |
| `Canvas.screen(self, p)` | Map a complex model position to Qt pixels, reversing the vertical axis. |
| `Canvas.world(self, p)` | Invert screen for picking and dragging, including unequal Side scales. |
| `Canvas.line_width(self, default)` | Resolve the stroke in pixels from physical points or a relative percentage. |
| `Canvas.paintEvent(self, event)` | Draw this projection and rebuild the screen positions used for picking. |
| `Canvas.nearby(self, pos)` | Return nearby (key, part, pixel position) hits ordered by pointer distance. |
| `Canvas.hit(self, pos)` | Return the nearest selectable part or None over empty space. |
| `Canvas.insertion_actions(self, menu, pos)` | Populate insertion commands using the view and position of the click. |
| `Canvas.choose_point(self, pos, hits, numeric)` | Let the user disambiguate overlapping parts before editing or entering values. |
| `Canvas.pick(self, key, part, numeric)` | Select a part and optionally transfer focus to its numeric field. |
| `Canvas.keyPressEvent(self, event)` | Handle slice copy/paste and constrained nudges in the focused view. |
| `Canvas.wheelEvent(self, event)` | Zoom about the cursor by keeping its model position fixed. |
| `Canvas.mousePressEvent(self, event)` | Route a press to selection, dragging, panning or context actions. |
| `Canvas.mouseMoveEvent(self, event)` | Update a scan, pending pick, pan, drag or coordinate readout. |
| `Canvas.mouseReleaseEvent(self, event)` | Resolve a pending click or commit a complete drag as one history entry. |
| `Canvas.mouseDoubleClickEvent(self, event)` | Fit this view on a double-click away from selectable geometry. |

### Module compare_engines

| Symbol | Responsibility |
|---|---|
| `fingerprint(value)` | Compare complete numerical records without passing live Python objects. |
| `exercise(path, cad)` | Run the same deterministic edit sequence in one implementation. |

### Module rules

| Symbol | Responsibility |
|---|---|
| `POINT_RULES`, `MODE_DESCRIPTIONS` | Read-only definitions behind Preferences > Geometry Rules |
| `PointRule.effective_mode` | Interpret the current handle mode without modifying legacy or automatic curves |
| `resolve`, `PointConstraints` | Compute available modes, reasons, tooltips and locks for one point |
| `can_toggle`, `is_editable`, `projection_locks` | Resolve ownership separately from passive status |
| `join_bounds(points, i, view, name)` | Check structural eligibility for Passive and Remove and locate active neighbours |

### Module constraints

| Symbol | Responsibility |
|---|---|
| `limit(points, i, side, v)` | Constrain a longitudinal handle vector to its adjoining X interval. |
| `edit_handle(points, i, part, target, policy, baseline=None)` | Move one handle to an absolute target subject to the point mode. |
| `set_mode(points, i, mode, longitudinal)` | Apply an active tangent mode and realign existing handles in place. |
| `set_projection_editable(board, name, view, on)` | Change projection ownership without resampling or replacing any knots. |
| `move_anchor(view, points, i, target, locks)` | Apply symmetry, ownership and X ordering before limiting nearby handles. |

### Module editing

| Symbol | Responsibility |
|---|---|
| `make_passive(board, key)` | Use the removal fit and keep the selected point as a subdivision. |
| `change(board, key, part, target, *, baseline=None)` | Apply an anchor, handle or mode edit and propagate it to related curves. |
| `_edit_active(board, key, points, i, part, target, baseline)` | Apply a local change before rebuilding dependent geometry. |
| `paste_profile(board, source, index)` | Map an independent snapshot into the section's local Y/Z frame. |

### Module main window

`Editor` in views/main_window.py composes the widgets, binds preferences, presents errors and dispatches events. `Editor.on_change` maps the controller notifications to the appropriate view update. `Editor.rebuild` and `Editor.refresh` delegate to the sidebar. `Editor.scan` and `Editor.stop_scan` coordinate the temporary section camera and the scan panel.

| Entry point | Responsibility |
|---|---|
| `toolbar.build` | File, scale, ghost, volume, undo, redo, camera and preference actions |
| `sidebar.build` | Construct the inspector, scan panel and calculated-curve controls |
| `sidebar.rebuild` | Recreate projection controls and selectors when topology changes |
| `sidebar.refresh` | Update enabled fields, locks, readouts and selection feedback |
| `Editor.run_edit` | Present recoverable errors returned by editing operations |
| `Editor.commit` | Send a modified numeric field to the controller in the selected units |
| `Editor.cancel` | Cancel pointer and ghost gestures, leave scan and roll back an active drag |
| `Editor.update_distances` | Rebuild ruler data, length and station labels |
| `Editor.save_options` | Persist desktop preferences using QSettings |
| `Editor.closeEvent` | Honour save, discard or cancel when closing a modified document |
| `Editor.scale_dialog` | Cancel gestures and show the independent scale controls |

### Module controllers

| Entry point | Responsibility |
|---|---|
| `BoardLabApplication()` | Create one independent session and bind its controllers |
| `BoardLabApplication.preview_scale`, `clear_scale_preview`, `scale` | Preview or apply board and reference percentages |
| `BoardLabApplication.reset` | Install the starter design and keep the previous board and its document identity in history |
| `DocumentController.signature`, `dirty` | Compare editable content and styles with the last saved state |
| `DocumentController.open`, `save_as`, `export` | Load a candidate, commit verified bytes or create a separate export |
| `SelectionController.select`, `deselect`, `station`, `visibility` | Resolve model keys, selections and visibility without Qt |
| `SelectionController.scan`, `stop_scan`, `reconcile` | Sample a preview, leave it, or recover from an unavailable handle |
| `EditingController.apply` | Run one undoable operation with rollback |
| `EditingController.commit_field`, `nudge`, `move_control_point` | Handle numeric edits, arrow keys and absolute movement |
| `EditingController.display_x`, `projected_x`, `_move_measured_x` | Apply the current ruler convention, including a moving rocker |
| `EditingController.point_rules(key=None)` | Inspect the selected point or an explicit key without editing |
| `EditingController.copy_profile`, `paste_profile` | Keep the clipboard detached and paste through constraints |
| `EditingController.toggle`, `auto_tangents`, `set_tangent_mode` | Adjust projection ownership and tangent controls |
| `EditingController.insert_curve`, `add_guide_at`, `add_slice_at` | Insert topology and select the resulting geometry |
| `EditingController.remove_slice_at`, `remove_anchor` | Delete geometry and remap selection |
| `EditingController.scale_board`, `update_fin_boxes` | Uniform scale by factor or commit staged hardware |
| `History.snapshot`, `record`, `restore`, `undo`, `redo` | Manage complete geometry and selection snapshots |
| `History.begin_drag`, `EditingController.update_drag`, `History.end_drag`, `History.cancel_drag` | Treat all previews in a drag as one transaction |
| `Changes.subscribe`, `emit` | Deliver typed changes to the current session synchronously |

### Module entities

| Symbol | Responsibility |
|---|---|
| **Projection** | An XY or XZ Bézier curve. |
| **LongitudinalCurve** | One named feature across slices. |
| `LongitudinalCurve.supports(self, view)` | A symmetric stringer lies on Y=0 and needs no plan curve. |
| `LongitudinalCurve.define(self, view, points, editable=False)` | Install the projection during import or after rebuilding its geometry. |
| `LongitudinalCurve.editable` | Views that drive slice coordinates, derived from projection ownership. |
| `LongitudinalCurve.active(self, view)` | Return the editable curve or None for a locked or absent view. |
| `LongitudinalCurve.locked_views(self)` | Yield views whose coordinates are determined by slice points. |
| **SectionPoints** | Index transverse control points by curve ID, with name lookup for the UI. |
| `SectionPoints.__init__(self, curves, points)` | Bind the slice controls to the feature identities in their transverse order. |
| `SectionPoints.bind(self, curves, new_curve, point)` | Add a point and adopt the board's transverse order. |
| `SectionPoints.relabel(self, old, new)` | Change the name index while preserving every point association. |
| **Slice** | One transverse half-section at projected X, ordered deck to bottom. |
| `Slice.curve` | Ordered view of the live controls. |
| `Slice.point_for(self, curve_id)` | Find the same longitudinal feature at this slice regardless of its name. |

### Module shape3d

| Symbol | Responsibility |
|---|---|
| `codes(view)` | Map Shape3D tangent codes to modes in the specified projection. |
| `xml(root)` | Encode a document using the Shape3D character encoding and explicit end tags. |
| `parse(raw)` | Parse XML bytes after normalising a legacy tag containing a space. |
| `read_shape(root, raw)` | Read an already parsed standard tree and retain its source bytes. |
| `read_curve(e, view)` | Decode one cubic chain into model coordinates and relative handle vectors. |
| `load_shape(raw)` | Build a Board from symmetric Shape3D XML bytes and retain its source. |
| `field(e, k, v)` | Find or create a child field, set its text and return the element. |
| `write_curve(e, pts, v, name='', station=None, flags=None, old=None)` | Update a standard curve element from a model chain. |
| `measures(board, b)` | Translate native dimensions into the Shape3D summary fields. |
| `export_shape(board, *, along_stringer=None)` | A caller without UI preferences retains the source measurement setting. |
| `serialize_shape(root)` | Encode the XML and verify that the standard reader can reopen it. |

### Module file_menu

| Symbol | Responsibility |
|---|---|
| `write_file(path, data)` | Commit the complete byte stream through QSaveFile or raise OSError. |
| `options(parent)` | Return FreeCAD export mode and sampling counts, or None on cancellation. |
| **Files** | Manage file actions, confirmation prompts and desktop write adapters. |
| `Files.__init__(self, e, bar)` | Connect the editor's file actions and capture the initial document state. |
| `Files.run(self, fn)` | Cancel any ongoing gesture and report file operation failures in the UI. |
| `Files.state(self)` | Use the same native model and style data as Save for dirty checks. |
| `Files.confirm(self)` | Return whether the pending action may discard the current document. |
| `Files.open(self, shape=False)` | Read a candidate before replacing the document and resetting history. |
| `Files.destination(self, ext, plain=False)` | Ask for an output path and return None when the dialog is cancelled. |
| `Files.save(self, as_new=False)` | Save verified native S3DX and update the clean state only after commit. |
| `Files.export(self, cad)` | Write a FreeCAD or plain Shape3D copy without changing the native path. |

### Module fin_exchange

| Symbol | Responsibility |
|---|---|
| `wrappers(b, prefix="Box_")` | Collect numbered Shape3D wrappers in document order. |
| `read_boxes(board, b)` | Recognise bottom-mounted style 3 groups. |
| `put(e, k, v)` | Create or update one XML child field. |
| `project(board, f, w)` | Refresh placement and dimensions while retaining unrelated imported settings. |
| `equivalent(f, g)` | Ignore native IDs and numerical noise from cm conversion. |
| `write_boxes(board, b, original, same_geometry)` | Reuse unedited groups and preserve opaque fittings through renumbering. |
| `store(model, boxes)` | Store inputs once per group. |
| `restore(model, standard, modern_slots)` | Reconnect native identities and recover legacy hardware omitted by older snapshots. |

### Module fin dialog

| Symbol | Responsibility |
|---|---|
| `draw_boxes(q, board, groups, screen, scale, guides, selected=None)` | Paint both hands from one definition. |
| `manage(editor)` | Commit the entire hardware change in one undo step, without a curve ghost. |
| **Preview** | A fixed-scale tail preview lets the user see staged edits before applying. |
| `Preview.__init__(self, dialog)` | Set up the local preview for the hardware dialog. |
| `Preview.paintEvent(self, event)` | Draw the staged fin groups over the tail outline. |
| **FinDialog** | Stage group changes locally. |
| `FinDialog.__init__(self, editor)` | Build the staged hardware list, numeric inputs, preview and display toggles. |
| `FinDialog.current` | Return the currently selected staged fin group, if any. |
| `FinDialog.select(self, index)` | Refresh controls without writing rounded display readings to the model. |
| `FinDialog.sync(self, skip=None)` | Update all dependent readings except the field currently being typed. |
| `FinDialog.check(self, error=None)` | Check group placement and control the acceptance and warning state. |
| `FinDialog.edit(self, key)` | Last edited toe reading sets the angle. |
| `FinDialog.toggle_rail(self, on)` | Re-express the lateral offset relative to the other reference without moving the group. |
| `FinDialog.add(self, pair)` | Create a centre or paired group and select it. |
| `FinDialog.delete(self)` | Remove the selected staged group. |

### Module fins

| Symbol | Responsibility |
|---|---|
| `half_width(board, x)` | Use the design apex at the reference station for rail locking. |
| `underside(board, x, y)` | Find the lowest section crossing, including exact anchors and folded rails. |
| `starter(board, pair)` | Editable starting values based on the Step-Up, independent of any file. |
| **FinBox** | One centre box or one handed pair, positioned by a fin reference point. |
| `FinBox.lateral(self, board)` | Resolve the current reference distance from the stringer. |
| `FinBox.convergence(self, board)` | Projected distance forward from the reference to the axis intersection. |
| `FinBox.centre(self, board)` | Rotate the local footprint about the reference in plan. |
| `FinBox.validate(self)` | Reject inconsistent or non-finite hardware before projection. |
| `FinBox.overhangs(self, board)` | Screen the rounded perimeter against the apex for a placement warning. |
| `FinBox.surface(self, board)` | Sample underside heights and estimate longitudinal and lateral tilt. |

### Measured guide modules

| Symbol | Responsibility |
|---|---|
| `Guides.replace`, `begin`, `move`, `finish`, `travel` | Validate measurement pairs, group drag edits and maintain the guide undo stacks |
| `constraints.align_slice_point` | Keep Angular stringer handles free and align constrained Slice handles while preserving lengths |
| `Guides.place`, `locked`, `guides.boundary` | Apply the selected station’s endpoint constraints and prevent duplicates |
| `Guides.export_csv`, `import_csv`, `guide_exchange.prepare` | Capture and validate all supplied tables as one history operation |
| `Guides.change_ruler` | Change the display convention or reinterpret one entire set with undo |
| `GuideEntry.setEditorData`, `setModelData`, `eventFilter` | Offer, accept or replace coordinates and advance past the error column |
| `guide_sampling.maximum`, `ordinate`, `geometry.extrema_candidates` | Resolve curve limits and sample the selected half-profile or projection |
| `smoothing_weight` | Map normalised α to the existing numerical solver weight λ |
| `Guides.convert`, `import_text`, `export_text` | Convert projected and along-stringer X at the interface and handle coordinate pairs |
| `Fitting.start`, `receive`, `cancel`, `apply` | Isolate the candidate, reject stale work and record an accepted fit in board history |
| `FitOptions.chain`, `groups` | Resolve the editable longitudinal projection or transverse chain and the measurement sets |
| `Variables.build` | Apply only the parameters allowed by the [fitting rules](#fitting-rules) |
| `residuals`, `statistics`, `fairness` | Compute observation errors in measurement order, summary values and turning-angle differences |
| `solve`, `fit`, `install` | Optimise on a detached board, return a candidate with or without convergence status, and propagate its changes |
| `fit_geometry.rebuild_at_fixed_x`, `update_dependents` | Retain passive subdivisions and reconcile linked slice and projection coordinates |
| `MeasurementItem.__lt__`, `GuideTable.render`, `highlight`, `commit` | Order numeric rows and map table actions to the source measurements |
| `GuideDialog.set_fitting`, `FitPanel.start`, `complete`, `discard`, `FitJob.run` | Manage busy feedback, dispatch a preview and release the editor on exit |

### Module fitting

| Symbol | Responsibility |
|---|---|
| `join_knot(board, key, *, keep)` | Fit one parent and rebuild the surviving passive subdivisions. |
| `joined_handles(left, mid, right, plan=False, section=False, source=None)` | Fit only the two handles facing the removed knot. |

### Module freecad_export

| Symbol | Responsibility |
|---|---|
| `require(ok, message)` | Raise a user-facing validation error if a CAD precondition fails. |
| `array(values, integer=False)` | Copy scalar values into a one-based Open CASCADE integer or real array. |
| `build(spline)` | One tensor-product B-spline face per mirrored cubic strip, plus end caps. |
| `compound(items)` | Combine shapes into an Open CASCADE compound for one document object. |
| `poles(points)` | Convert XYZ triples to a one-based Open CASCADE control-point array. |
| `make_project(assembly, title, length)` | Write FreeCAD XML and Open CASCADE BREP directly, without starting FreeCAD. |
| `net(board, x)` | Return a half-section array indexed by span, cubic control and XYZ. |
| `rail(data, t)` | Evaluate a transverse position across stations using span index plus fraction. |
| `skin(board, nx, segments)` | Native little-endian MeshKernel. |
| `arc_points(strip, fractions)` | Evaluate fixed fractions of transverse arc length on each cubic. |
| `interior_tracks(fit, k, intervals, tolerance=0.002)` | Refine longitudinal splines against the fixed surface, in mm. |
| `dense_tracks(fit, names, count)` | Yield knots, control poles and labels. |
| `surface_fit(board)` | Interpolate section control nets on a longitudinal cosine grid. |
| `export_fc(board, mode=0, n=20, m=50, nx=161, segments=12, title='BoardLab')` | Return a FreeCAD document as bytes for the requested representation. |
| **Assembly** | Collect object hierarchy and geometry for the FCStd writer. |
| `Assembly.__init__(self)` | Create an empty document tree and shape lookup. |
| `Assembly.add(self, name, shape=None, color=(230, 230, 230), parent=None, show=True)` | Add a shape or group under parent and return its mutable tree node. |

### Module geometry

| Symbol | Responsibility |
|---|---|
| `dimensions(board)` | Sample 241 sections with the original export integration convention. |
| `_turns(a, b, c, d)` | Interior roots of one cubic coordinate's derivative, including linear cases. |
| `section_extents(section)` | Find actual extrema on every transverse cubic, including passive splits. |
| `curve_samples(board, intervals=400)` | Yield the five corresponding points at each projected X, from tail to nose. |
| **Dimensions** | Lengths in mm, projected area in mm², volume in mm³. |
| **SectionExtents** | Geometric envelope of one symmetric transverse section, in mm. |
| **CalculatedCurves** | Read-only polylines in mm. |
| `CalculatedCurves.from_samples(cls, samples)` | Transpose the shared section samples into five display paths. |

### Module ghost

The application owns one `GhostController` outside the working document. `GhostDialog` builds the display controls from the reference board’s own projections. The canvas paints the ghost after the grid and before the working curves. Only the stroked Top and Side paths participate in ghost picking. They never enter the control-point hit list.

| Method | Purpose |
|---|---|
| `GhostController.load(path)` | Read a separate model with load_s3dx, clear previous curve filters and zero the translation. |
| `draw_ghost(editor, view, trace)` | Reuse the current camera and cubic drawing routine. Reflect points first, then translate both halves together. |
| `GhostController.section(working_x)` | Subtract the X offset and evaluate the original section or intersect the rotated skin. |
| `GhostController.move(view, delta, origin)` | Apply a drag relative to its starting position or a nudge relative to the current position. |
| `GhostController.toggle()` | Toggle drawing in all views and clear ghost selection. |
| `GhostController.reset()` | Zero XYZ and rotation without changing line settings. |
| `GhostController.cancel()` | Roll back an unfinished drag and release the selection. |
| `Canvas.ghost_hit(pos)` | Test a screen position against the painted strokes with a pixel tolerance. |

### Module ghost_geometry

The original board remains separate from the committed display geometry. `GhostController.preview_angle` creates a provisional `Pitch`. `GhostController.finish_angle` commits or discards it. Each angle starts from the original coordinates, including split handles on passive knots. `GhostController.unload` releases the source, cached rows and display geometry.

For pivot (x₀, z₀) and angle θ, the rotated coordinates before translation are

- X′ = x₀ + (X − x₀) cos θ − (Z − z₀) sin θ
- Y′ = Y
- Z′ = z₀ + (X − x₀) sin θ + (Z − z₀) cos θ

The canvas applies Side exaggeration after rotation. Both halves share the same translation after reflection. Changing the angle leaves the translated pivot fixed.

| Function | Purpose |
|---|---|
| `Pitch.rotate` | Rotate physical XZ around the bottom stringer midpoint. Handle vectors rotate without translation. |
| `sample_rows` | Retain design stations and guide knots. Subdivide intervals longer than 12 mm or with a transverse control midpoint deviation above 0.012 mm, subject to subdivision limits. Cache these unrotated rows across angle changes. |
| `weights` | Choose matching transverse sample parameters for adjacent rows using cubic curvature bounds. |
| `RotatedSkin` | Project each named longitudinal path into Top and index rotated section rows by X extent. |
| `RotatedSkin.vertices` | Evaluate only rows needed for the current cut, caching up to 32 rows. |
| `RotatedSkin.cut` | Intersect the triangulated skin and flat end faces with the working X plane. Return separate YZ line segments so gaps stay open. |

The refinement thresholds control sampling. They do not bound total intersection error, particularly near grazing cuts. The display mesh never enters saved geometry, exports or volume calculations.

### Module interpolation

| Symbol | Responsibility |
|---|---|
| `section_at(board, x)` | Return a detached read-only preview at projected X in mm. |

### Module measurements

| Symbol | Responsibility |
|---|---|
| `_index(curves)` | Cache the arc-length index by immutable cubic control coordinates. |
| `stringer(board)` | Return the ruler for the board's current bottom-stringer geometry. |
| **_Span** | One bottom-stringer cubic with a parameter from zero to one. |
| `_Span.__init__(self, controls)` | Precompute the derivative coefficients used by repeated length evaluations. |
| `_Span.x(self, t)` | Evaluate the projected X coordinate at parameter t. |
| `_Span.speed(self, t)` | Return the magnitude of the curve derivative in mm per unit parameter. |
| `_Span.integral(self, start, end)` | Estimate arc length over a parameter interval by Gauss-Legendre quadrature. |
| `_Span.intervals(self, start, end, whole, depth=0)` | Yield (start, end, length) pieces after adaptive subdivision. |
| **Stringer** | Arc-length index shared by rulers, coordinate fields and hit readouts. |
| `Stringer.__init__(self, curves)` | Index each integration interval by both end X and cumulative length. |
| `Stringer.distance(self, x)` | Convert projected X to cumulative rocker length from the tail in mm. |
| `Stringer.projected(self, distance)` | Invert a ruler reading to projected X with a bracketed Newton iteration. |

### Module board

| Symbol | Responsibility |
|---|---|
| **Board** | A symmetric board with ordered longitudinal features and design slices. |
| `Board.__init__(self, length=1950.0)` | Initialise the illustrative board with a projected length in mm. |
| `Board.from_layout(cls, length, names, ids=None)` | Allocate imported geometry without constructing a demonstration board. |
| `Board.configure(self, names, ids=None)` | Initialise a fresh curve registry for a template or document reader. |
| `Board.names` | Return the traversal order from the authoritative curve registry. |
| `Board.make_slice(self, x, points)` | Bind named control points to permanent curve identifiers. |
| `Board.by_id(self, curve_id)` | Resolve a persistent feature ID even after insertion or renaming. |
| `Board.rename_curve(self, curve_id, name)` | Rename a custom feature without moving it or changing any point links. |
| `Board.projection(self, name, view)` | Return the projection or None for an inapplicable view. |
| `Board.knots(self, name, view)` | Return available knots while a projection is being constructed. |
| `Board.curve(self, name, view)` | Get the live control points of an applicable projection. |
| `Board.move_control_point(self, curve_id, view, index, position: Point2D, part='anchor')` | Move an anchor or absolute handle target in the selected view's plane. |
| `Board.calculated_curves(self, intervals=400)` | Sample five immutable display curves without changing design geometry. |
| `Board.dimensions(self)` | Return calculated physical dimensions and volume in native units. |
| `Board.section_at(self, x)` | Return a detached read-only preview at projected X in mm. |
| `Board.samples(self, name, view)` | Project each section anchor into an X/Y or X/Z sample in section order. |
| `Board.reference_projection(self, name, view)` | Reconcile slice ordinates with existing knots only on a real edit. |
| `Board.calculate_tangents(self, pts, view)` | Initialise reference handles on the supplied longitudinal knots. |
| `Board.refresh_locked(self, name, view)` | Reconcile a slice-driven projection with its stations and preserve manual vectors. |
| `Board.set_tangent_auto(self, view, name, automatic=True, *, defer=False)` | Freeze a projection or reset it with Original. The controller defers reset to use the selected method. |
| `Board.refresh_dependents(self, view)` | Refresh locked automatic curves after a reference changes in this view. |
| `Board.editable_curve(self, name, view)` | Return a writable projection or reject an edit to a locked projection. |
| `Board.sync(self, name, view)` | Sample an editable projection at every section and update its owned axis. |
| `Board.can_toggle(self, name, view)` | Check whether the user can transfer control of this axis to or from slices. |
| `Board.set_projection_editable(self, name, view, on)` | Change projection ownership without resampling or replacing any knots. |
| `Board.slice_label(self, i)` | Label exact quarter sections by position and others by sequence number. |
| `Board.insert_slice(self, x)` | Insert a preview as a design section and return its sorted index. |
| `Board.can_remove_slice(self, index)` | Allow interior deletion only if at least three sections will remain. |
| `Board.remove_slice(self, index)` | Drop a section, leaving independent projections and all other slices intact. |
| `Board.section_options(self, index, y, z)` | Rank section intersections at absolute Y by proximity to the requested Z. |
| `Board.insert_longitudinal_curve(self, after, name, t=0.5)` | Add a named point to every section at the same local cubic parameter. |
| `Board.insert_projection_knot(self, name, view, x)` | Split one editable projection at X and return the independent knot index. |
| `Board.can_remove(self, view, name, index)` | Check the feature or projection deletion rules for a selection key. |
| `Board.remove_projection_knot(self, name, view, i)` | Remove one interior projection knot and propagate the result to the slices. |
| `Board.remove_longitudinal_curve(self, name)` | Remove a non-core feature across all sections and refit each affected join. |
| `Board.chain(self, view, name, index)` | Resolve a selection to its ordered points and local point index. |
| `Board.point_rules(self, view, name, index)` | Return an immutable snapshot of the current editing rules for a point. |
| `Board.locks(self, view, name, index)` | Return horizontal and vertical anchor locks, including passive status. |
| `Board.projection_locks(self, view, name, index)` | Return axis locks from ownership and endpoint rules alone. |
| `Board.make_passive(self, key)` | Let the adjacent active anchors define a single cubic. |
| `Board.change(self, key, part, target, *, baseline=None)` | Apply an anchor, handle or mode edit and propagate it to related curves. |
| `Board.paste_profile(self, source, index)` | Map an independent snapshot into the section's local Y/Z frame. |

### Module overlays

| Symbol | Responsibility |
|---|---|
| **CurveOverlays** | Share one sampling pass between both canvases and all enabled lines. |
| `CurveOverlays.__init__(self, editor)` | Create overlay toggles and the timer for incremental sampling. |
| `CurveOverlays.visible_keys(self, view)` | List enabled paths in paint order for this view. |
| `CurveOverlays._repaint(self)` | Request view updates after the overlay state changes. |
| `CurveOverlays._toggle(self)` | Visibility changes reuse current geometry and do not dirty the document. |
| `CurveOverlays.invalidate(self, dragging=False)` | Drop stale results. |
| `CurveOverlays._batch(self)` | Yield to Qt after about 5 ms so editing can interrupt a pending pass. |
| `CurveOverlays.draw(self, painter, canvas)` | Draw dashed paths only. |

### Module projections

| Symbol | Responsibility |
|---|---|
| `samples(board, name, view)` | Project each section anchor into an X/Y or X/Z sample in section order. |
| `reference_projection(board, name, view)` | Reconcile slice ordinates with existing knots only on a real edit. |
| `calculate_tangents(board, pts, view)` | Initialise reference handles on the supplied longitudinal knots. |
| `refresh_locked(board, name, view)` | Reconcile a slice-driven projection with its stations and preserve manual vectors. |
| `set_tangent_auto(board, view, name, automatic, *, defer=False)` | Change tangent ownership for one whole projection. |
| `refresh_dependents(board, view)` | Refresh locked automatic curves after a reference changes in this view. |
| `sync(board, name, view)` | Sample an editable projection at every section and update its owned axis. |

### Module scale dialog

`LengthSpin` holds a full-precision millimetre value separately from its formatted text. `Units.read_length` accepts a feet and inches entry in any unit mode. `ScaleDialog.add_row` links fields using signal blocking so updates never feed back through rounded values.

`ScaleDialog.preview` changes display factors only. The ghost uses proposed percentage divided by committed percentage. The slice plane follows the proposed working station and is mapped into the current ghost before drawing. For each source the dialog computes dimensions once, then multiplies lengths by the scale factor and litres by its cube.

`Board.scaled(factor)` returns a deep copy, scaling every distinct control point once, including split vectors on passive spans. Rebuilding tangents would change the shape, so this operation scales the stored vectors directly. Fin groups are immutable and receive replacement records with the same IDs and toe angles.

`ScaleDialog.done` calls `BoardLabApplication.scale`, which prepares the working copy before committing any size change. `GhostController.set_scale` starts from the loaded source and rebuilds the pitch and rotated skin at the requested size. Returning to 100% reuses the original reference. The editor restores and records a changed working board once, refreshes derived measurements and fits the cameras. Session-only ghost settings never enter the snapshot.

### Module s3dx

| Symbol | Responsibility |
|---|---|
| `digest(node)` | Compute a canonical XML digest for detecting changes across saves. |
| `write_point(parent, p, automatic=False)` | Store anchor and handle components in mm and a compatibility copy of the projection setting. |
| `read_point(e, *, longitudinal=False)` | Read an anchor, relative handles and passive subdivision state in mm. |
| `snapshot(board, styles)` | Store only the projections that exist in the geometry engine. |
| `validate_spans(points)` | Each passive subspan must carry the two controls used for drawing. |
| `check_positions(xs, length)` | Both slices and longitudinal knots must run from tail to nose. |
| `unpack(model)` | Read schema 3 directly into the engine. |
| `save_s3dx(board, styles=None, *, along_stringer=None)` | Return verified S3DX bytes containing one fresh BoardLab snapshot. |
| `load_s3dx(raw, standard_only=False)` | Styles are None for an ordinary or recovered Shape3D file. |

### Image underlay implementation

The application creates one Underlays controller per session. Placement is immutable and uses complex millimetre coordinates like the camera. Placement.dragged computes each update from the original grab position, transforming movement into image axes. Corner drags project movement onto the starting diagonal. The controller publishes Change.IMAGES without recording board edits. ImageTools retains the decoded QImage. The image layer projects three corners through the existing camera to build an affine transform, so the original pixels are reused for every repaint. Hit testing uses screen pixels for the edge tolerance and local image coordinates for the interior. Tests in tests/controllers/test_underlays.py and tests/integration/test_underlays.py cover both layers.

### Module template

| Symbol | Responsibility |
|---|---|
| `initialise(board, length=1950.0)` | Build the example board, scaling template X coordinates to length in mm. |

### Module topology

| Symbol | Responsibility |
|---|---|
| `insert_slice(board, x)` | Insert a preview as a design section and return its sorted index. |
| `can_remove_slice(board, index)` | Allow interior deletion only if at least three sections will remain. |
| `remove_slice(board, index)` | Drop a section, leaving independent projections and all other slices intact. |
| `section_options(board, index, y, z)` | Rank section intersections at absolute Y by proximity to the requested Z. |
| `insert_longitudinal_curve(board, after, name, t=0.5)` | Add a named point to every section at the same local cubic parameter. |
| `insert(board, name, view, x)` | Split one editable projection at X and return the independent knot index. |
| `can_remove(board, view, name, index)` | Check the feature or projection deletion rules for a selection key. |
| `remove(board, name, view, i)` | Remove one interior projection knot and propagate the result to the slices. |
| `remove_longitudinal_curve(board, name)` | Remove a non-core feature across all sections and refit each affected join. |

### Module units

| Symbol | Responsibility |
|---|---|
| **Units** | Immutable display settings shared by coordinate fields, grids and readouts. |
| `Units.factor` | Return millimetres per selected display unit. |
| `Units.symbol` | Return the unit suffix for labels, shared by both inch formats. |
| `Units.board_length(self, mm)` | Show overall length in the selected units with feet and fractional inches alongside. |
| `Units.show(self, mm, compact=False)` | Format mm as a decimal or reduced mixed fraction without a unit suffix. |
| `Units.read(self, text)` | Parse a display value into mm, accepting mixed fractions in inch modes. |
| `Units.grid(self, scale)` | Choose grid spacing in mm for a scale expressed in pixels per mm. |

[Back to contents](#contents)

## References and release notes

### Shape3D documentation

The following official references explain operations in Shape3D. Use the named search terms in the full manual if a browser does not jump to a passage. Its screenshots and available controls can differ by licence and edition.

| Subject | Official reference | How it relates to BoardLab |
|---|---|---|
| Complete product manual | [Shape3D X user manual, web edition](https://www.shape3d.com/Support/User_Manual_V9.htm) and [PDF edition](https://www.shape3d.com/Manuals/User_Manual_V9.pdf) | Look up the original tool terminology and workflows |
| Curves and editable projections | [Curves list](https://www.shape3d.com/Support/User_Manual_V9.htm#:~:text=True%20Apex) | Compare a named Apex with the location of maximum width. BoardLab makes all five envelope overlays read-only |
| Tangent choices and passive points | [Passive point](https://www.shape3d.com/Support/User_Manual_V9.htm#:~:text=passive%20point) | Explains the role of a redundant point when sections must share a point count. BoardLab's split-vector representation is documented above |
| Length measurement | [Stringer measurement](https://www.shape3d.com/Support/User_Manual_V9.htm#:~:text=Stringer%20measurement) | Distinguish straight distance from distance along the rocker |
| Fittings and positioning | [Distance to convergence point](https://www.shape3d.com/Support/User_Manual_V9.htm#:~:text=Distance%20to%20convergence%20point) | Compare reference location, rail attachment, angle and toe conventions |
| Feature vocabulary | [Shape3D X Design](https://shape3d.com/Products/Design.aspx) | Check which features belong to the reference application. A Shape3D feature is not automatically available in BoardLab |

For BoardLab behaviour, the source and tests in this archive take precedence. For XML meanings outside the implemented subset, keep an original readable example and test a single change at a time. The file field tables describe the v0.83 adapter. They do not constitute a complete vendor specification.

### Selected milestones

| Release | Relevant change |
|---|---|
| 0.19 | Equal Top-view axis scales |
| 0.21 | Dense FreeCAD inspection tracks |
| 0.24 | Projection controls retained across editability changes |
| 0.25 | Passive points and parent subdivision state |
| 0.27 | Straight and bottom-stringer X measurement |
| 0.53 | Simplified standard output omits redundant root and reference blocks |
| 0.54 | Centre and mirrored fin groups, linked toe controls, Top rendering and persistence |
| 0.89 | Shared point rules for desktop and headless edits, with a read-only Geometry Rules reference in Preferences |
| 0.88 | Top endpoints offer Angular or Vertical. Side endpoints offer Angular or Horizontal. Slice stringers offer Horizontal or Angular while Apex stays Vertical. NFB-v4 starts with nine automatic projections |
| 0.87 | Passive and Remove share a local fit. Reactivation and insertion share a curve split and preserve neighbouring passive points |
| 0.86 | Persistent grey comparison in Top, Side and Slice against the opened or last saved board, with a visibility preference |
| 0.85 | Superset curvature validation and selective refitting near under-sampled joins |
| 0.84 | Sidebar Auto-fit controls, Slice Apex height editing, linked fin readings with feet and inches, and Quick Start instructions |
| 0.83 | Automatic or manual tangents per Top and Side curve, three interpolation methods with Superset solver as the desktop default, and support for legacy Shape3D fin boxes |
| 0.82 | Independent Show Upper and Show Lower controls for Slice guide crosses |
| 0.81 | Per-slice Upper and Lower measurements, multi-slice CSV and native storage, exact endpoint snaps that release on inward drag |
| 0.80 | Slice CSV uses X in row units, with nearest-station matching and substitution feedback |
| 0.79 | Fixed Slice anchor positions and tangent axes, tail and nose snapping for longitudinal guide placement |
| 0.78 | All-set guide CSV with ruler and target metadata, direct canvas placement and shared Slice endpoint constraints |
| 0.77 | Fixed Slice Apex, normalised smoothness, curve suggestions, min/max entry, independent X rulers, CSV alerts and surface colours |
| 0.76 | Automatic fitting constraints, responsive preview with progress and cancellation, and numeric guide table sorting |
| 0.75 | Measured guides, optional native storage, editable curve fitting and one-step fit undo |
| 0.74 | Independent image underlays, placement tools and Ctrl+Space visibility |
| 0.73 | Startup and Reset load an untitled copy of NFB-v4 with Slice 4 selected. |
| 0.72 | Native schema 3 stores preserveOnSliceDeletion on longitudinal points only. Plain Shape3D imports protect knots between slices. |
| 0.71 | Shared Shape3D XML handling and a single native reader requiring the FinBoxes section |
| 0.70 | Qt-independent application controllers, package layout and automated architecture and visual comparisons |
| 0.63 | Linked length and percentage fields for scaling the board and ghost |
| 0.62 | Feet and fractional inches alongside overall board and ghost lengths |
| 0.61 | Finer scale increments and updated ghost appearance |
| 0.60 | Independent uniform scaling for the working board and ghost, with preview and board undo |
| 0.59 | Ghost rotation, faster ghost nudges and Unload ghost |
| 0.58 | Movable reference board with independent curve visibility and continuous section comparison |
| 0.57 | Separate Show and Edit controls for Top and Side |
| 0.56 | Fitted volume profile with litres and percentage by quarter |
| 0.55 | Toolbar volume in litres and interactive distribution chart |
| 0.54 documentation revision | Consolidated user, architecture, exchange, CAD, test and code references in this README |

### Open engineering questions

- Verify the numeric plug-style mapping and surface-angle convention against controlled Shape3D examples. Check toe entry using a larger angle where sine and tangent differ clearly.
- Compare intermediate sections on boards with steep rocker, folded rails, channels and passive features. Compare like-for-like X coordinates and distinguish interpolation error from display sampling.
- Review whether untouched `Tangents_m` metadata remains appropriate after point-count changes. Its preservation is an implementation choice.
- Compare the summary fields with vendor displays and the fitted solid before treating a volume difference as a regression.

### Keeping this manual current

Maintain one README. Update the relevant chapter whenever a feature changes. Put current behaviour in the main text and record the historical change briefly in the milestone table. For each new feature cover the user workflow, stored versus derived data, constraints and units, functions involved, native and standard file behaviour, test cases and known limitations. Recheck the function index against the source. Remove obsolete instructions from the main text. Keep uncertainty explicit where a format assumption has not been tested.
