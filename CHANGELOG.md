# Changelog

## 2.10.0

- **Stiffer stacking rims.** A rim that reaches well above the tools could bow outward in the middle with something stacked on it. In a shaped holder with **Rim tall enough to stack on top** (in the holder's panel, or **Outer walls** in **Arrange tools and pockets…**):
  - **Ribs inside the rim** adds small triangular ribs along each wall, near its middle, on rims 20 mm and taller. They move, shorten or are left out to stay clear of the pockets, finger room, cord space, holes and cut-down areas, and of the cuts in a holder that prints in pieces. The panel says how many there are and which walls have no room, and **Arrange tools and pockets…** draws them. They print without supports. Untick it for a plain rim.
  - **Rim thickness** sets how thick the rim is, 2.4 to 10 mm. Leave it blank and PackIT makes a tall rim thicker, from 3.2 mm up to 4.8 mm, without taking room from a pocket or a cord. **Size the bin to the tools** leaves room for it, unless the plate rounds the holder up to whole cells.
  On a Gridfinity plate the stacking lip keeps its shape. A stacking holder in a layout you saved before gets the ribs, and a thicker rim where there's room, the next time you export it.

## 2.9.0

- **Cut down an area of the top.** In the tool tray editor, and in **Arrange tools and pockets…** for a shaped holder in a tool box, **Cut down an area** lets you choose which part of the top to cut down:
  - **Round the selected tool**: an area that follows the tool's outline, 12 mm out from its pocket;
  - **Draw a rectangle**: drag one out on the bin;
  - **Draw an outline**: click round the area, then double-click or press Enter to finish (Backspace takes the last point away, Esc cancels).
  Click an area to select it, then type how far to cut it down under **Cut down by** (10 mm to start). Any tool whose middle is inside the area sits lower by the same amount, so a shallow tool such as a soldering iron no longer sits on a block of plastic. Drag an area to move it, or press Delete to remove it. The holder gets deeper if an area needs it, and an area that reaches the outer wall just stops there.
- **Holes for spare tips, bits and small parts.** **Add a hole** and click where it goes. Select a hole to set its **Diameter** (or switch it to a rectangle) and **How deep** it goes. A hole inside a cut-down area starts from that area's floor. **Add 3 more →** (or **↑**) copies it into a row, 4 mm apart. The checks flag a hole that runs into a tool or the outer wall. The holes and areas show on the tool box plan too.

## 2.8.1

- **Fixed: Lower it by was greyed out for a tool whose cord wraps round it.** It now works for those tools too, on top of the wrap: the tool and the space its cord winds into both go down by that much, and the top is cut down round it as for any lowered tool. **Pocket lowered by** under Cord still sets how deep the wrap space is.

## 2.8.0

- **Choose where a big holder is cut.** A holder bigger than your print bed is still cut into pieces that clip together, and PackIT still picks cuts that miss the pockets, which can leave pieces of very different sizes. Now you can move them: select the holder and press **Choose where it's cut…** (under the note that says how many pieces it prints in). The window shows the holder from above with its pockets and every piece with its size:
  - drag a cut to move it (hold Alt for tenths of a millimetre), right-click a cut to take it away, or press **Add cut ↕** or **Add cut ↔** for another;
  - **Pieces the same size** splits it into equal pieces, as few as fit your printer;
  - **Work the cuts out for me** goes back to PackIT's own cuts.
  A piece too big for your printer shows red and the cuts can't be used until it fits. A cut that goes through a pocket is dashed: it still works, the seam just runs across the pocket. Your cuts are kept with the holder; turning or resizing it goes back to PackIT's own cuts.
- **Set a tool lower, with the top cut down round it.** In a holder with a deep tool and a shallow one (a soldering station's power supply beside the iron, say), the holder is as tall as the deep tool needs, so the shallow tool sits on a big block of plastic. Select the shallow tool in **Arrange tools and pockets…** (or in a tool tray) and type **Lower it by**: its pocket sits that much lower, and the top is cut down round it to the same depth, 12 mm all round unless you type another **Cut down round it** (0 gives just a deeper pocket). The outer walls stay the same height, so it uses less plastic and prints faster. The checks flag a cut-down area that runs into another tool; one that reaches the outer wall just stops there.

## 2.7.1

- **PackIT now asks about the cord where you'd expect it.** In 2.7.0 the cord questions were only in the tool tray editor and **Arrange tools and pockets…**, after picking a tool and changing **Cord**, so making a holder for a corded tool looked the same as before. Now they come up in three more places:
  - **Adding a tool** (from a 3D scan, photos or measurements): tick **This tool has a power cord** above **Save to my tools**. After saving, one window asks all three things: where the cord comes out (click the spot on the tool's edge), where it should go (**Wrap it round the tool**, **Own cord well** or **Shared cord bay**), and how big (the cord's size, and the space's size, which you can leave blank to fit the cord). The answers are saved with the tool, so every holder or tray you make with it gets them.
  - **A shaped holder in a tool box**: the holder's panel has a **Power cord…** button under **Arrange tools and pockets…** that asks the same questions for the tool in it. The holder gets deeper, and wider if it needs to, to fit, and the answers are saved with the tool in My tools too.
  - **The tool tray editor**: choosing a **Cord** storage for a tool, or pressing **Set up the cord…**, opens the same window.

## 2.7.0

- **Say where the cord comes out.** When you give a tool a cord (under **Cord** in the tool tray editor, or in **Arrange tools and pockets…** for a shaped holder in a tool box), PackIT now asks where the cord leaves the tool: click the spot on the tool's outline, such as the strain relief on the back of a soldering station's power supply. The channel to the cord's storage starts right there and runs straight out from that edge, whichever side it's on, so a cord out of the back no longer has to come out of an end. **Cord leaves the …** under Cord opens the same window to move it, and an orange dot on the plan shows it. **Use these cord settings whenever I add this tool** remembers the spot too. Tools set up before still use the middle of the end you chose.
- **Wrap the cord round the tool.** A new choice under **Cord**, **Wrap it round the tool**, sets the tool's pocket lower and cuts a wider, shallower space all round it, so the cord winds round the tool's sides. The outer walls stay the same height. Type how far the space reaches out from the pocket (**Space round it**) and how much lower the pocket sits (**Pocket lowered by**), or leave them blank and PackIT sizes the space to the cord. A notch where the cord leaves lets it come out of the pocket, and the checks flag a space that runs into a wall or another tool.
- **Cord wells go where the cord comes out.** **Straight out from where the cord leaves** and **Beside the tool** now follow the spot you picked.
- **Stack on top of a shaped holder in a tool box.** Under **Outer walls** in **Arrange tools and pockets…**, or with **Rim tall enough to stack on top** in the holder's panel, a shaped holder gets a rim that reaches just past its tallest tool, so another holder or bin can sit on top. On a Gridfinity plate the rim has a Gridfinity stacking lip. Tool trays in a drawer of bins already had this (**Outer walls: Tall enough to stack another bin on top**), and it now leaves room for a cord wrapped round the tool too.

## 2.6.3

- **Fixed: Arrange tools and pockets showed a holder smaller than it prints.** On a Gridfinity plate (or a peg grid that rounds holders to the grid) the layout rounds a shaped holder up to whole cells, so a holder sized to 172 × 132 mm in the editor became 5 × 4 cells (209.5 × 167.5 mm) on the plate and in the exported model, with a thick rim of extra plastic all round. The editor now opens the holder at the size it prints, draws the cell lines, and shows its width and depth in cells. **Size the bin to the tools** rounds to whole cells without the extra 3 mm fitting margin (the rounding already leaves room), so it often comes out a cell smaller than before, and the checks tell you when the tools are only a few millimetres too wide or deep for one cell fewer. Open **Arrange tools and pockets…** on an existing holder and press **Size the bin to the tools** to shrink it.

## 2.6.2

- **Fixed: spikes and ledges on the walls of pockets cut from a scan.** Round the edge of a scan the scanner sees the tool's sides, and noise there (a face tilted a little downward, a ragged bottom edge, a bump) was read as the tool's underside, so thin pillars and ledges of material stood up against the pocket wall, some nearly as tall as the pocket. Now, where the pocket goes straight down because the scan has no bottom, the floor near the wall goes straight down too, and any bit of floor narrower than 3 mm that stands up is taken off. Both only ever make a pocket roomier, never tighter, and a tool whose underside was scanned (a round handle, say) still gets a pocket that cups it. Tools you saved before are fixed as soon as their pocket is cut, with no rescanning, and **Edit cutout** shows the cleaned floor.

## 2.6.1

- **Delete saved holders and tools for good.** Each delete asks first and can't be undone. Holders and pockets already in a box or tray keep their shape.
  - **Tool box, My holders** (holders traced from a scan, photo or drawing, and saved holders): the ✕ or right-click **Delete…** now removes the holder everywhere. Before, it came back when you opened a layout saved earlier, switched to another box, or pressed Ctrl+Z.
  - **Tool box, My tools: shaped pockets**: right-click a tool and choose **Delete from My tools…**.
  - **Tool tray editor and Arrange tools and pockets…**: right-click a tool in the **My tools** list and choose **Delete from My tools…**. A deleted tool no longer lingers in that list unless a pocket in the layout still uses it (it's then marked as only in this layout).
  - Drawer of bins: right-click a tool under **My tools** and choose **Delete**, as before.

## 2.6.0

- **Room for power cords.** Select a corded tool in a tool tray (or in **Arrange tools and pockets…** for a shaped holder in a tool box) and choose where its cord goes under **Cord**:
  - **Own cord well**: a round, deep pocket beside the tool, joined to the tool's pocket by a channel where the cord leaves it, so the cord isn't kinked and tool and cord lift out together. It has a rounded floor and a finger scoop on its rim. Put it past the end the cord leaves, or beside the tool on either side.
  - **Shared cord bay**: one long well along an edge of the bin (back, front, left or right; choose it under **The bin**) for the cords of several tools. Each tool's cord runs to it in a channel.
  - Pick a cord size (light 6 ft × 5 mm, medium 6 ft × 7 mm, heavy-duty 10 ft × 9 mm) or type the length and thickness. Length fields take feet and metres too: `6 ft`, `1.8m`. The well or bay is sized from the cord (a loose coil takes about 2.5 times the cord's own volume), and you can type its size instead.
  - The bin or holder gets deeper if a well needs it. **Arrange** and **Size the bin to the tools** leave room for wells and the bay, and the checks flag a well or channel that runs into a wall, the bay or another tool.
  - **Use these cord settings whenever I add this tool** saves them with the tool in My tools.

## 2.5.0

- **Fixed: scans that are open at the bottom left an island in the pocket.** A scanner rarely sees the side a tool rests on, so the scan has no bottom. PackIT made the pocket floor follow the lowest surface it found, which under an open scan is the tool's top, so the pocket was cut round the outline but not inside it. Now PackIT checks which way each part of the scan faces: where it caught the underside, the pocket still cups it; where it didn't, the pocket goes straight down to its floor. Tools you saved before are fixed too, as soon as their pocket is cut, with no rescanning. **Add a tool from a 3D scan** shows the spots with no underside in orange.
- **Edit cutout.** Select a tool in a tool tray (or a shaped holder in a tool box) and press **Edit cutout…**, or right-click a tool in My tools. Without touching the scan you can:
  - choose the **pocket floor**: follow the underside, or flat;
  - **fill gaps** in the outline, **smooth** a ragged edge, and **straighten** sides so they print as long straight runs;
  - **keep only the largest piece**, which drops stray specks of turntable;
  - **erase** or **add** with a brush, to take out a bit of scan or put back what it missed;
  - set the pocket's starting **depth**, **clearance** and **finger room**.
  Every edit is made again from the scan as it came in, so you can change or undo it later (**Back to the scan as it came in**). Pockets for the tool stay where you put them. **Add a tool from a 3D scan** has the same button, so you can tidy a scan before saving it.

## 2.4.1

- **Fixed: PackIT could close when you changed a bin's size after adding tools.** Typing a new width or depth rebuilt the side panel while the field you typed in was still being used, which can crash on Windows. Panels are now swapped out safely. This also covers every other field and list in the bin panel, the tool tray editor, the bin editor and the holder panel.
- **Fixed:** in a tool box, **Arrange tools and pockets…** hit a hidden error while it opened, so the holder heights didn't show at first.
- **Resize a tool bin after placing tools.** Changing a tool bin's width or depth keeps the pockets where they are relative to the middle, so a smaller bin trims both sides evenly, not just the back. When the tools, as you've placed them, would fit a smaller bin (say after turning one nail set end for end so it nests beside another), the tool tray editor and the bin panel say so, and **Shrink the bin to fit the tools** does it in one click.
- A Gridfinity bin's width and depth are in 42 mm units. Typing a millimetre size there (such as 125) now explains that instead of making a bin metres long.

## 2.4.0

- **Orient a scan.** A scan comes out of the scanner pointing any old way. **Tools > Orient a scan for Fusion 360…** (Edit menu in a tool box) opens it in 3D: click a face you recognise, such as the end of a nail set that the hammer strikes, and say which way it points (right end, left end, front, back, up or down). PackIT fits a flat plane to the area you clicked and turns the scan so that face points that way. The first face you set stays put; the second only spins the tool about it, so two clicks fix any scan. **Lay flat** and the 90° turns are there too.
- **Round tools.** For tools that are round all along (nail sets, punches, screwdrivers), **Round tool: axis along X** finds the centre line from circles fitted along the scan, lays it left to right, and measures the radius all along it. Half a scan is enough, so the underside the scanner never saw is filled in. In **Add a tool from a 3D scan**, tick **Round tool: rebuild it from its axis** to make the pocket from that clean round shape.
- **Flat bases are hidden.** Pika closes an open scan with a flat sheet where the tool sat on the table. PackIT finds it and leaves it out.
- **Save for Fusion 360**: the turned scan as STL (X along the tool, Z up, resting on Z = 0), a clean closed round solid for round tools, the top outline as SVG for a sketch on the XY plane, and the side profile as SVG for the XZ plane (for a round tool, the half-section to revolve).
- **Add a tool from a 3D scan** has an **Orient by clicking faces…** button that opens the same window.

## 2.3.0

- **Base pieces screen.** When you export parts and the export includes a base, a **Base pieces** window shows the whole base of the container cut into the pieces it will print as. Each piece shows the size it prints at, joints included: green when it fits your printer, red when it doesn't. Click any line between cells (or peg squares) to add a cut right across the base, or click an orange cut to take it away. **Work the cuts out for me** goes back to PackIT's own cuts. Export waits until every piece fits. It's also under **Box > Base pieces…**.
- PackIT's own cuts are evened out, so a base is split into pieces of about the same size, not full pieces with a thin strip at one end.
- **Join a split Gridfinity base.** Gridfinity frames are too thin to dovetail, so **Tile joints** in Box settings now offers **Dovetails in a 2.4 mm floor under the grid** for Gridfinity bases. The base gets a thin solid floor, the pieces lock together with dovetails in it, and every bin sits 2.4 mm higher. **Plain butt joint** keeps the open frame, as before.

## 2.2.1

- **Unprintable edge.** Many printers can't print right up to the edge of the bed. Box settings (and a drawer's Printer section) now have **Unprintable edge** next to the bed size: the strip around the outside, on each side, that parts must stay off. A 256 × 256 mm bed that prints parts up to 245 mm has about 5.5 mm. Plate tiles, split holders, drawer trays and the export size check all use the printable area, and Box settings shows it ("Parts fit in 245 × 245 mm").

## 2.2.0

- **Plate tiles always fit your printer.** The printer bed is now one setting for the whole project and is remembered between projects: set it in **Box settings** (or a drawer's **Printer** section) and every container uses it. Before, each container kept its own bed size and new drawers started at 256 × 256 mm, so a project could be split for the wrong printer. When you open a project, PackIT uses your saved printer bed; the first time, it picks the smallest bed in the project.
- Fixed: peg-plate tiles with dovetail joints could be up to 6 mm bigger than the bed allowed, because the dovetail tabs reach past the seam. The seams now leave room for them.
- Every exported part is measured once it's built, and the export tells you by name if any would not fit the bed. The Box panel shows the size of the largest tile, and the export window says which bed the parts are cut for.
- Fixed: when an edge tile was empty, later tiles could get the wrong file name and part number.
- **Stretch a Gridfinity bin over the odd cells.** Select a Gridfinity bin in the box and drag the white bar in the middle of any wall. The wall snaps to the next cell line, so a bin can reach over the smaller cells along the box walls and into a trimmed corner. Where a corner cell is cut short by a rounded or sloped wall, the bin is cut to match: its feet, walls, compartments, label tab and scoop all follow the cells underneath. Each stretch is one undo step, and a wall that would run into another bin or off the plate springs back.

## 2.1.0

- **Design a Gridfinity bin.** A new button under Gridfinity bins in the holder list opens a designer on the right with a live preview. Set the size in cells, the height in 7 mm units and the stacking lip, the outer wall thickness, the compartments (columns and rows), the divider thickness, height and shape (straight, a finger notch in the middle, or sloped down to the front), a label tab at the back with its depth, and a scoop at the front with its radius. **Add to box** drops it in the first free spot; **Save to my holders** keeps it to drag in again.
- Every Gridfinity bin in the box has the same settings on the right when you select it.
- Fixed: reopening a project whose last-shown container was a drawer of bins, while you had holders saved under My holders, could stop the drawer's bin list from opening.

## 2.0.0

PackIT is now the full app: everything that was in BinMaker is part of it.

- **Drawers of bins.** A project's containers can be tool box inserts or drawers of bins. A drawer of bins has BinMaker's bins, sub-bins, dividers, lids, magnets, scoops and labels, **Fill leftovers**, and **levels** stacked on top of each other. Its menus and toolbar take over while its tab is showing. Saving, opening and exporting cover both kinds, and PackIT opens BinMaker's `.binlayout` files.
- **The bin editor.** Place built-in walls and removable dividers exactly, each with its own height, thickness and notch, and save the result as a custom bin size.
- **The tool library.** Save a tool once, from a 3D scan, photos on the printed marker sheet, or a few measurements, and use it anywhere. Tools you saved in BinMaker are copied into PackIT's library the first time it opens.
- **Pockets shaped to the tool's underside**, in tool trays in a drawer and now in tool box inserts too. Drag a saved tool into the box, or put several in one holder with **Arrange tools and pockets…**.
- **Fusion 360 compatible bins.** Bins use the same shapes as the Drawer Bin Generator add-in, so bins from either one stack and fit together, and pocket outlines export as SVG.
- Hover tips on every new control.

## 1.2.0

- **Graduated sizes.** Drill bit indexes, socket sets, hex key stands and wrench racks get one hole or slot per size, each engraved with its size. Pick a set (metric or inch drill bits, hex keys, 1/4 and 3/8 in drive sockets, combination wrenches) or type your own list, such as `10=17.8, 13=19`.
- **Bigger than the print bed.** PackIT warns when a holder won't fit your bed, and splits it into pieces that clip together. The plan shows where the seams go.
- **Lift-out trays for deep tubs.** Add trays above the floor, each standing on legs that keep clear of the holders below. Set the inside size at the rim as well as at the floor, and each tray is made bigger to match sloped tub walls at its height. Holders themselves stay straight. Trays have a rim and finger handles, and the 3D preview can show every layer stacked.
- **Trace several tools from one photo.** Lay tools on a sheet of Letter, A4 or other paper and take one photo. PackIT finds the paper, corrects the angle and scale, and outlines each tool, including shiny and light-coloured ones. Make one tray with the tools where they lay, one packed in rows, or a holder for each tool. You can drag the paper's corners if it picks the wrong edges.
- **Lay-flat holders** for shallow drawers: wrenches, screwdrivers, pliers and ratchets lying down, with a pocket depth per tool and finger notches.
- **More holders:** tape measure, utility knife, chisels and files, spring clamps, speed square, torpedo level, socket rail, carpenter pencils, compact drill, and 12 V and 18/20 V battery sizes.
- **Filament and time estimates** in the 3D preview, the print list and the layout sheet, using your infill and filament price.
- **Hollow holders.** Tall holders can have a stepped cavity underneath that prints without supports and keeps a solid wall round every pocket.
- **Fit test.** Export just the top 6 mm of each holder to check your tools fit before printing the whole thing, and set a hole size adjustment for your printer.
- **Label styles:** engraved, raised, or a two-colour inlay written into the same 3MF.
- **Several containers in one project.** Add a tab for each drawer, tub or case. Each keeps its own layout and undo history, and Export can write them all, each into its own folder, with one print list for the project. A file with one container is still a plain layout that older versions open.
- **Arrange holders tightly** packs the holders on a layer from the back-left corner, biggest first.
- **Gridfinity extras:** magnet and M3 screw holes under the feet, and a label tab and finger scoop for cups and Gridfinity bins.
- **Part IDs.** Plate tiles and split pieces get a short ID engraved underneath (F1, F2 on the floor, L1 on the lid, T1-1 on tray 1, A1, A2 for pieces), shown on the plan and the layout sheet.
- **Layout and inventory sheet.** Export can also write a PDF with a page per layer: a map of where every holder, tile and piece goes, a numbered table of names, labels and sizes, and a list of every part to print.
- **Keep-clear areas and floor bumps.** Mark a space holders must keep off, or reserve the footprint of something you already have from its STL. Mark a bump or rib in the box floor, and holders above get a recess to clear it.
- **Tip-over warning** for tall tools standing in shallow holes.
- **Hover tips** on every control, in every window.

## 1.1.0

- Gridfinity baseplates. Choose **Gridfinity** under Box settings, Base plate, and PackIT fills the box floor with standard 42 mm Gridfinity cells, so any Gridfinity bin drops in.
- Boxes that aren't a whole number of cells get partial cells along the leftover edge (from 15 mm wide), or a solid filler strip when the gap is thinner. Choose whether the leftover goes along the right and front, the left and back, or is split between both.
- Irregular footprints work too: cells that cross a sloped wall or notch are trimmed to fit, and the rounded corners of the box are taken into account.
- Gridfinity bins in the holder list (1×1 to 3×2) with heights in 7 mm units and an optional stacking lip, plus a sized-to-fit Gridfinity bin for partial cells and odd gaps.
- Tool holders get Gridfinity feet and round up to whole cells, so they sit in the same plate as your bins.
- Large Gridfinity plates are split into print-bed tiles along cell lines.

## 1.0.0

- First release.
- Set up any tool box, tool bag or tool chest drawer: inside size, corner radius, lid depth, or start from a common box. Save your own boxes to reuse.
- Reshape the floor for boxes that aren't rectangles: drag corners, double-click an edge to add one, or start from a preset such as a cut corner or a wheel-well notch.
- A base plate with a peg grid. Holders have sockets underneath, drop onto the pegs and can't slide. Plates bigger than the print bed split into tiles with dovetail joints. Optional legs raise the floor plate.
- Small dog-bone clips sit flush in slots across the seam wherever two holders touch, so the whole insert locks together.
- Holders for screwdrivers, pens, pliers, wrenches, hex bits, sockets, batteries and power tools, plus open cups, a sized-to-fit cup and filler blocks. Change any holder's layout, height and label on the right.
- Trace a tool outline from a photo on plain paper, a DXF drawing or a 3D scan, and get a holder with a pocket shaped like the tool.
- A separate organiser for the lid, and a height check that flags tools that would stop the lid closing.
- 3D preview of every printable part, and export to 3MF, STL, OBJ, PLY or GLB with a print list.
