# PackIT

Design 3D-printable organisers on Windows: holders that pack out a tool box, and bins that fill a drawer. Measure the inside of any tool box, tool bag, tub or drawer, drag holders or bins into a to-scale plan, and export every part ready to print.

Since version 2.0 PackIT includes everything that was in [BinMaker](https://github.com/dbarton52/binmaker): drawers of bins with levels, the bin editor, tool trays with pockets shaped to each tool, and bins that match the Drawer Bin Generator add-in for Fusion 360. It isn't tied to any brand of box: you set the size and shape.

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
4. Switch to **Lid organiser** to lay out the inside of the lid, or click **+ Tray** to add a lift-out tray above the floor.
5. **Export…** writes 3MF, STL, OBJ, PLY or GLB files, a print list, and a layout and inventory sheet to print.

Press **F1** for keyboard shortcuts. Rest the pointer on any control to see what it does.

### Several containers

Click **+ Container** above the plan to lay out another drawer, tub or case in the same project, and choose what it is:

- **Tool box insert**: holders on a base plate, as above.
- **Drawer of bins**: bins on a drawer floor, in levels, as in BinMaker.

Each has a tab of its own with its own size, layout and undo history. A drawer of bins brings its own menus and toolbar while its tab is showing. Double-click a tab to rename it, or right-click it to copy or remove it. On export, tick **Every container in this project** to write each one into its own folder, with one print list for the whole project.

PackIT opens BinMaker's `.binlayout` files too, as a drawer of bins. A project with just one drawer of bins saves as a plain layout BinMaker can still open.

### Drawers of bins

1. Type the drawer's inside width, depth and height in the toolbar. Fractions work: `11 3/4`, `11.75in` or `298mm`.
2. Drag bins from the left onto the drawer. Press **R** while dragging to turn one 90°. Red means it won't fit there.
3. Click a bin to set it up on the right: sub-bins or dividers, stacking rim and lid, handle, magnets, scoops, labels, wall and floor thickness.
4. **Fill leftovers** fills every gap with sized-to-fit bins and filler blocks.
5. **Add level** puts a tray (or stacked bins) on top of the bins below.

The bins use the same shapes as the Drawer Bin Generator add-in for Fusion 360, so bins from either one stack and fit together.

### Walls and dividers exactly where you want them

Double-click a bin (or select it and press **E**) to open the bin editor. Choose **Built-in walls** (printed with the bin) or **Removable dividers** (separate plates that slide into slots), then:

- Drag any wall or divider, or type the clear space on either side. Walls snap to halves, thirds, quarters and other walls; hold **Alt** to place freely.
- **Add wall ↕ / ↔** or **Add divider** and click where it goes. Walls can stop at another wall, so compartments can be any size.
- Give each one its own height, thickness and a notch or finger hole.
- Heights stop at the lid line, so lids and stacked bins still sit flat, and anything that would hit the centre post or handle is flagged before you apply.

**Design a custom bin…** in the bin list does the same for a new size and saves it under Custom sizes.

### Tool trays: pockets shaped to your tools

Save each tool once in **My tools**, then drop any number of them into a Gridfinity or flat bin. PackIT fills the bin and cuts a pocket for each tool that follows its underside, so a screwdriver's handle sits lower than its shaft.

New to this? Press **Custom tool bin…** under Tool trays (or **Tools > Custom tool bin guide…**) for an animated, step-by-step guide for a Pika scan or for phone photos.

Add a tool from the **Tools** menu (or **Add a tool…** in the bin list) in one of three ways:

- **From a 3D scan.** Load an STL, OBJ, 3MF or PLY in millimetres. The scan doesn't need to be closed. Where it caught the tool's underside the pocket follows it, so you can even scan just that side; where it's open at the bottom (most turntable and phone scans), the pocket goes straight down to its floor. Those spots show orange. **Lay flat** sets it down the way it rests on a table, and **Check a size** rescales it to a caliper reading.
  If the scan comes in pointing the wrong way, press **Orient by clicking faces…**: click a face you know, such as the striking end of a nail set, and say which way it points. For a tool that is round all along, tick **Round tool: rebuild it from its axis**; PackIT finds its centre line, measures it all along, and fills in the side the scanner couldn't see.
- **From photos.** Print the marker sheet (**Tools > Print the marker sheet…**) at 100% and check its line measures 100 mm. Lay the tool between the dashed lines (long tools can lie across two pages taped end to end) and photograph it straight down. The markers set the true size. Add a second photo with the tool rolled onto its side, underside toward the sheet's bottom edge, and the pocket follows its side profile; or just type a thickness. One photo can hold a whole set of wrenches.
- **From measurements.** Pick a screwdriver, nut driver, socket, bit, pen, chisel, hex key, wrench or flat tool and type a few caliper numbers. Fill in a row per tool to add a whole set at once.

Drag a tool from **My tools** onto the drawer for a tray sized to it, or onto an existing tray to add it. Double-click a tray to place, turn and mirror tools, set how deep each sinks and its clearance, and add finger notches, a finger dip at one end, or a finger channel across the bin. **Arrange** packs the tools; **Size the bin to the tools** grows the bin (in whole Gridfinity units). Walls between pockets thinner than 1.6 mm are flagged.

**Cords.** For a tool with a power cord, tick **This tool has a power cord** when you add it (or press **Power cord…** on a shaped holder in a tool box, or pick **Cord** in the tool's settings in a tool tray). PackIT asks where the cord comes out: click that spot on the tool's outline (**Cord leaves the …** moves it later). Then choose where the cord goes: **Own cord well** puts a round, deep well beside the tool with a channel from where the cord leaves it and a finger scoop, so you lift tool and cord out together; **Shared cord bay** runs the cord in a channel to one long well along an edge of the bin (choose the edge under **The bin**) that holds the cords of several tools; **Wrap it round the tool** sets the tool's pocket lower in a wider, shallower space so the cord winds round the tool, with the outer walls kept full height. Pick a cord size or type its length (`6 ft` works) and thickness, and the well, bay or wrap space is sized to hold it, or type its size yourself. **Use these cord settings whenever I add this tool** remembers them in My tools. Shaped holders in a tool box have the same settings in **Arrange tools and pockets…**, and can have a rim tall enough to stack another holder or bin on top (**Outer walls**, or **Rim tall enough to stack on top** in the holder's panel).

**Edit cutout…** (select a tool in the tray, or right-click it in My tools) tidies a tool's cutout without touching the scan: choose a flat floor or one that follows the underside, fill gaps in the outline, smooth or straighten it, keep only the largest piece, erase or add with a brush, and set the pocket's starting depth, clearance and finger room. Edits can be changed or undone later.

**Deleting a saved tool or holder.** Right-click a tool in **My tools** (in the library of a drawer of bins or a tool box, or in the tool list of the tray editor) and choose **Delete**. In a tool box, delete a holder under **My holders** with its ✕ or by right-clicking it. PackIT asks first; holders and pockets already in a layout keep their shape.

Tools stick up above the insert. Choose **Outer walls: tall enough to stack** and the walls rise so another bin can sit on top without touching them, or **Low** to leave them open. Pocket outlines export as SVG (from the tray or a single tool) for Fusion 360.

Saved tools live in `%APPDATA%\PackIT\Tools` as `.bintool` files. The first time PackIT 2.0 opens it copies in any tools you saved in BinMaker; layouts keep their own copy, so they open the same on any PC. Older single-scan **Tool cutout bins** still open and print as before.

### Orient a scan for Fusion 360

A scan doesn't know which way is up. **Tools > Orient a scan for Fusion 360…** (in a tool box it's under **Edit**) opens it in 3D:

1. **Start from a guess.** **Lay flat** rests it as it would lie on a table. **Round tool: axis along X** is for tools that are round all along, like a nail set or a punch: PackIT finds the centre line and lays it left to right. If the scanner closed the scan with a flat sheet where the tool sat (Pika does), it's hidden.
2. **Click a face, then say which way it points.** Drag to turn the view and click (without dragging) on a face you know, such as the flat end the hammer strikes. It turns orange. Choose **Right end (+X)**, **Up (+Z)** or another direction and press **Set**. The first face you set stays put; the second only spins the tool about it. Red is +X, green +Y, blue +Z.
3. **Save for Fusion 360.** The turned scan as STL, a clean closed round solid (round tools), the top outline as SVG for a sketch on the XY plane, and the side profile as SVG for the XZ plane. For a round tool the side profile is the half-section: revolve it about its bottom edge. Everything is in millimetres, Z up.

### Shaped pockets in a tool box insert

The same saved tools work in a tool box insert. They're listed under **My tools: shaped pockets** in the holder list; drag one into the box and its pocket follows the tool's underside, just like in a tool tray. **Add a tool…** under that list makes a new one from a 3D scan, photos on the marker sheet, or measurements, and drops it in.

Select the holder and press **Arrange tools and pockets…** to put several tools in one holder, turn and mirror them, and set how deep each sinks, its clearance and its finger room. The holder's height follows the deepest pocket. When a shallow tool shares a holder with a deep one, select it and type **Lower it by**: its pocket sits that much lower and the top is cut down round it (**Cut down round it**, 12 mm unless you change it), so there's less solid plastic under it to print. The same setting is in tool trays.

**Cut down an area** (in the same editor, and in tool trays) cuts down part of the top that you choose: round the selected tool, a rectangle you drag out, or an outline you click round. Set how far under **Cut down by**; a tool whose middle is inside sinks with it. **Add a hole** cuts round (or rectangular) holes for spare tips, bits or small parts: click where one goes, set its diameter and depth, and **Add 3 more →** copies it into a row. A hole inside a cut-down area starts from the area's floor. On a Gridfinity or peg-grid plate the holder is shown at its printed size, in whole cells of the plate, and **Size the bin to the tools** keeps to whole cells; the checks say when moving the tools a few millimetres closer would save a cell.

### Base pieces

When you export parts, a **Base pieces** window shows the whole base cut into the pieces it prints as, each with its printed size: green fits your printer, red doesn't. Click a line between cells to add a cut across the base, or click a cut to take it away. **Work the cuts out for me** goes back to PackIT's own cuts. Set your printer in **Box settings**: **Bed width**, **Bed depth** and **Unprintable edge** (the strip round the outside your printer can't use; about 5.5 mm on a 256 mm bed that prints up to 245 mm). For a Gridfinity base, **Tile joints > Dovetails in a 2.4 mm floor under the grid** locks the pieces together.

### Design a Gridfinity bin

Under **Gridfinity bins** in the holder list, click **Design a Gridfinity bin…**. The right-hand panel turns into a designer with a preview from above and cut through from the front. Set:

- **Size and height:** width and depth in 42 mm cells, height in 7 mm units, and a stacking lip.
- **Walls and dividers:** outer wall thickness, columns and rows of compartments, divider thickness, divider height (blank for full height), and divider shape: straight, a finger notch in the middle, or sloped down to the front.
- **Label and scoops:** a label tab at the back of each compartment and how deep it reaches, and a scoop at the front with its radius.

Click **Add to box** to drop it into the first free spot, or **Save to my holders** to keep the design. Select any Gridfinity bin in the box to change the same settings later.

To cover the smaller cells along the box walls, or an odd corner, select a bin in the box and drag the white bar in the middle of a wall. The wall snaps to the next cell line. When a corner cell is trimmed by a rounded wall, the bin is cut to match, and its feet, walls and compartments follow the cells under it.

### Deep tubs and lift-out trays

Plastic tubs are often wider at the rim than at the floor. In **Box settings**, set **Width at the rim** and **Depth at the rim** as well as the floor size. Holders stay straight, but each lift-out tray is made bigger to follow the walls at its height.

Click **+ Tray** to add a tray. It stands on legs that rest on the layer below; PackIT puts them where there's no holder, and **Move legs to free spots** moves them again after you rearrange. Set the tray's height above the floor, its rim, handles and legs on the right. Tick **All layers** in the 3D view to see the stack.

### Sizes, splitting and printing

- **Graduated sizes.** Drill bit indexes, socket sets, hex key stands and wrench racks have a **Sizes from** list on the right. Pick a set or type your own sizes, such as `1, 1.5, 2` or `10=17.8, 13=19` when the mark isn't the size. Each hole or slot gets its size engraved beside it.
- **Too big for the bed.** A holder bigger than your print bed is outlined, and with **Split holders bigger than the bed into pieces** on (Box settings), it's cut into pieces that clip together. The dashed lines show the seams. PackIT places them to miss the pockets; to put them somewhere else, select the holder and press **Choose where it's cut…**. Drag a cut to move it, right-click one to take it away, **Add cut ↕ / ↔** for another, or **Pieces the same size** to split it evenly. Each piece shows its size, red if it's too big for your printer, and a cut through a pocket is dashed.
- **Part IDs.** Plate tiles and pieces get a short ID engraved underneath, such as F1, L2, T1-3 or A1, so you know where each goes. The layout sheet shows the same IDs.
- **Printing options** in Box settings: hole size adjust (for printers that print holes tight), infill and filament price for the estimate, label style (engraved, raised or two-colour inlay), hollow holders, Gridfinity magnet and screw holes.
- **Fit test.** Choose **Fit test** in Export to print just the top 6 mm of each holder and check your tools drop in.
- **Keep-clear areas and floor bumps** are in the **More tools** group. **Box > Reserve space for an STL…** marks the footprint of something you already have.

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

### Trace several tools from one photo

Click **From a photo…**. Lay the tools on a sheet of paper (Letter, A4, Legal, Tabloid, A3, or type its size) on a darker surface, with a little space between them, and take one photo from roughly above. The whole sheet must be in the picture.

PackIT finds the paper, straightens it, uses its size for the scale, and outlines each tool. If it picked the wrong edges, switch to **Paper corners** and drag them into place. Move **Sensitivity** right if a shiny or light tool is missed, left if shadows are picked up. Name each tool, untick any you don't want, and set each one's thickness. Then choose:

- **One tray, tools where they lay**: a pocket for each tool where it lay on the paper.
- **One tray, packed in neat rows**: tools turned lengthwise and packed in rows no wider than the tray width.
- **A separate holder for each tool.**

## Building from source

Requires Python 3.12.

```
pip install PySide6-Essentials numpy manifold3d pyqtgraph PyOpenGL opencv-python-headless pytest
python app/main.py
python -m pytest tests
```

The Windows installer is built on Linux by `packaging/build_windows.sh` (needs `mingw-w64` and `nsis`). It writes `dist/PackIT-<version>-setup.exe` and the same installer zipped. GitHub Actions builds it, installs and runs it on a Windows machine, and publishes a release when a `v*` tag is pushed.

## Files

Layouts are saved as `.packit` files, which are plain JSON. PackIT also opens BinMaker's `.binlayout` files. A project with several containers keeps them all in one `.packit` file. Settings, your own holders and your saved boxes live in the Windows registry under `HKEY_CURRENT_USER\Software\PackIT`, saved tools in `%APPDATA%\PackIT\Tools`, and error logs in `%LOCALAPPDATA%\PackIT\packit.log`.
