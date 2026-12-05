# PackIT

Design 3D-printable holders that pack out a tool box on Windows. Measure the inside of any tool box, tool bag or tool chest drawer, drag holders into a to-scale plan, and export every part ready to print.

PackIT is a fork of [BinMaker](https://github.com/dbarton52/binmaker) and works the same way, with holders for tools instead of drawer bins. It isn't tied to any brand of box: you set the size and shape.

## Install

Download `PackIT-<version>-setup.zip` from the [Releases](../../releases) page, unzip it, and run `PackIT-<version>-setup.exe`. The installer:

- asks where to install (default `C:\Program Files\PackIT`),
- adds PackIT to the Start menu and puts an icon on the desktop (untick it if you don't want one),
- adds PackIT to **Settings > Apps** so it can be uninstalled there,
- makes `.packit` files open in PackIT.

Windows may show a SmartScreen warning the first time, because the installer isn't code-signed. Click **More info**, then **Run anyway**.

## Using it

1. Pick a box from the list in the toolbar, or type its inside width, depth and height. Fractions work: `19 3/4`, `19.75in` or `500mm`. **Box settings** has the corner radius, the lid depth, the base plate, the peg spacing and your printer's bed size.
2. Drag holders from the left into the box. Press **R** while dragging to turn one. Red means it won't fit there. Double-click a holder in the list to drop it in the first free spot.
3. Click a holder to change it on the right: how many holes or slots, their size and spacing, the holder's height, how far the tool sticks up, and an engraved label.
4. Switch to **Lid organiser** to lay out the inside of the lid.
5. **Export…** writes 3MF, STL, OBJ, PLY or GLB files and a print list.

Press **F1** for keyboard shortcuts.

### How the parts fit together

- **Base plate.** The plate has a short peg at every grid point (12 mm apart by default). Each holder has matching sockets underneath, so it drops onto the plate and can't slide, and you can rearrange holders later. If the plate is bigger than your print bed, PackIT splits it into tiles with dovetail joints.
- **Clips.** Where two holders touch, a small dog-bone clip sits flush in a slot across the seam and locks them together. Print the clips from the export with everything else.
- **Other ways to mount.** In Box settings you can print the holders onto the plate as one piece per tile, or skip the plate and let holders sit loose on the floor, clipped together. You can also raise the floor plate on legs.

### Gridfinity

In **Box settings**, choose **Gridfinity** under Base plate. PackIT fills the floor with standard 42 mm Gridfinity cells, so any Gridfinity bin fits.

- **Boxes that aren't a whole number of cells.** The leftover space becomes a row of partial cells (shown in a warmer colour) when it's at least 15 mm wide, or a solid filler strip when it's thinner. **Leftover space** chooses where it goes: along the right and front, the left and back, or split between both sides.
- **Irregular boxes.** With a custom footprint, cells that would cross a sloped wall or notch are trimmed to fit, and cells too small to use are left solid.
- **Bins.** The **Gridfinity bins** group has stock 1×1 to 3×2 bins. Set the height in 7 mm units and turn the stacking lip on or off on the right. Drop the **sized-to-fit Gridfinity bin** onto a partial cell, or any free cells, and it takes their size (up to 3×3 cells of the same size).
- **Tool holders.** Every holder from the list gets Gridfinity feet and rounds up to whole cells, so tool holders and bins share one plate. Clips are switched off when you choose Gridfinity, since bins sit in their own pockets.
- **Printing.** The baseplate is an open frame, 4.65 mm tall. Plates bigger than your bed are split into tiles along cell lines.

### Boxes that aren't rectangles

Click **Footprint** (or press **F**). Drag a corner to move it, double-click an edge to add a corner, and select a corner and press **Delete** to remove it. Hold **Shift** to keep an edge square. You can also start from a shape such as a cut corner, a wheel-well notch or a tapered tray, or type each corner's distance from the left and back walls. The plate follows the shape, and holders that no longer fit turn red.

### Trace a tool

Click **Trace a tool…** and choose:

- **A photo.** Lay the tool on plain white paper and take the photo from straight above, without shadows. Type the tool's length so PackIT knows the scale, then adjust the sensitivity until the outline hugs the tool.
- **A DXF drawing.** PackIT uses the largest closed outline. Choose millimetres or inches.
- **A 3D scan** (STL, OBJ, 3MF or PLY, in millimetres). PackIT uses the outline seen from above.

Set the clearance and the pocket depth, and PackIT adds a holder with a pocket shaped like the tool, plus a finger notch, to **My holders**.

## Building from source

Requires Python 3.12.

```
pip install PySide6-Essentials numpy manifold3d pyqtgraph PyOpenGL pytest
python app/main.py
python -m pytest tests
```

The Windows installer is built on Linux by `packaging/build_windows.sh` (needs `mingw-w64` and `nsis`). It writes `dist/PackIT-<version>-setup.exe` and the same installer zipped. GitHub Actions builds it, installs and runs it on a Windows machine, and publishes a release when a `v*` tag is pushed.

## Files

Layouts are saved as `.packit` files, which are plain JSON. Settings, your own holders and your saved boxes live in the Windows registry under `HKEY_CURRENT_USER\Software\PackIT`, and error logs in `%LOCALAPPDATA%\PackIT\packit.log`.
