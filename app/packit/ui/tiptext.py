"""The wording of every hover tip. Keys are the control's row label or its own text; see tips.py for how a
control finds its tip. "Window|key" or "Section|key" narrows a key to one window or one panel section.
A widget's own setToolTip() wins over anything here."""

from . import tips

_LEN = " Type a number, a fraction such as 4 3/4, or add mm or in."

TABLE = {
    # ------------------------------------------------------------ the tool library: shaped pockets
    "Add a tool": "Save a tool to your library, then drop a holder whose pocket follows the tool's underside. "
                  "The same tools go in drawers of bins too.",
    "From a 3D scan": "Make the tool from a scan file (STL, OBJ, 3MF or PLY), such as one from a Pika or Creality "
                      "scanner. The pocket follows its exact underside.",
    "From photos on the marker sheet": "Photograph the tool on the printed marker sheet, from the top and "
                                       "optionally the side, for its outline and thickness",
    "From measurements": "Pick a kind of tool (screwdriver, wrench, socket…) and type in a few sizes",
    # ------------------------------------------------------------ main window: plan bar, 3D bar, menus
    "Plan": "Show the box from above, where you place and move holders (1)",
    "3D": "Show a 3D preview of the parts as they will print (2)",
    "Box": "Show the box walls in the 3D preview",
    "Plate": "Show the base plate (or tray floor) in the 3D preview",
    "Reset view": "Turn the 3D preview back to its starting angle and zoom",
    "Box settings": "Box size, base plate, pegs, printer bed and print options",
    "Edit footprint": "Reshape the box floor for boxes that aren't rectangles (F)",
    "Save as": "Save this project under a new name (Ctrl+Shift+S)",
    "Export selected holder": "Export only the selected holder as print files",
    "Open the sample layout": "Open a finished example: a large tool box with a lid organiser",
    "Exit": "Close PackIT. You are asked to save first if there are changes.",
    "Duplicate holder": "Make a copy of the selected holder next to it (Ctrl+D)",
    "Duplicate": "Make a copy of this holder next to it (Ctrl+D)",
    "Rotate holder 90°": "Turn the selected holder a quarter turn (R)",
    "Rotate": "Turn this holder a quarter turn (R)",
    "Delete": "Remove the selected holder (Delete)",
    "Save holder to my holders": "Keep the selected holder's settings in My holders, to drag in again in any layout",
    "Save to my holders": "Keep this holder's settings in My holders, to drag in again in any layout",
    "Plan view": "Show the box from above (1)",
    "3D preview": "Show the parts in 3D (2)",
    "Next layer (floor, trays, lid)": "Step through the box floor, each lift-out tray and the lid organiser (L)",
    "Layer above": "Go to the layer above: the next tray up, or the lid (Page Up)",
    "Layer below": "Go to the layer below: the next tray down, or the floor (Page Down)",
    "Zoom in": "Zoom in on the plan (Ctrl++)",
    "Zoom out": "Zoom out on the plan (Ctrl+-)",
    "Fit box to window": "Zoom so the whole box fits the window (Ctrl+0)",
    "Basic 3D rendering (for older graphics drivers)":
        "Use simpler 3D drawing. Turn this on if the 3D preview is blank or flickers.",
    "Add a lift-out tray": "Add a tray above the floor, standing on legs. In a tub with sloped sides it is made "
                           "bigger to match the walls at its height (Ctrl+Shift+T).",
    "Remove this tray": "Delete the tray you are on and every holder on it",
    "Remove tray": "Delete this tray and every holder on it",
    "Move legs to free spots": "Move the tray's legs to the nearest places on the layer below where no holder is",
    "Clear this organiser": "Remove every holder from the layer you are on",
    "Duplicate this container": "Add a copy of this container, with everything laid out in it, to the project",
    "Rename this container": "Give this drawer, tub or case a new name",
    "Remove this container": "Delete this container and its layout from the project",
    "Keyboard shortcuts": "List every keyboard shortcut (F1)",
    "About PackIT": "Version and credits",
    "New custom holder": "Make a holder of your own from a slot, round hole or pocket, sized to your tool",
    "Name, e.g. Torque wrench": "A name for your new holder, as it will show in My holders",
    "Slot": "The kind of cutout your new holder has: slots, round holes or pockets",
    "Slot width (mm)": "How wide each slot is, side to side." + _LEN,
    "Slot length (mm)": "How long each slot is, front to back." + _LEN,
    "Hole diameter (mm)": "How wide each hole is across." + _LEN,
    "Pocket width (mm)": "How wide each pocket is." + _LEN,
    "Pocket length (mm)": "How long each pocket is." + _LEN,
    "Spacing (mm)": "Distance from the middle of one cutout to the next." + _LEN,
    "How many": "How many cutouts in a row",
    "Holder height (mm)": "How tall the holder is, from the plate to its top." + _LEN,
    "Add to my holders": "Save it to My holders, ready to drag into the box",

    # ------------------------------------------------------------ inspector: a holder
    "Position|From left": "Distance from the left wall to the holder's left edge." + _LEN,
    "Position|From back": "Distance from the back wall to the holder's back edge." + _LEN,
    "Height|Holder height": "How tall the holder is, from the plate to its top. Deeper holds tools steadier." + _LEN,
    "Height|Tool sticks up": "How far the tool stands above the holder. Used to warn you if the lid or the tray "
                             "above would hit it." + _LEN,
    "Holes across": "How many holes in each row",
    "Tubes across": "How many tubes in each row",
    "Bits across": "How many bits in each row",
    "Rows": "How many rows, front to back",
    "Columns": "How many compartments side to side",
    "Hole diameter": "How wide each hole is. Add a little more than the tool for an easy fit." + _LEN,
    "Tube inside diameter": "How wide the inside of each tube is." + _LEN,
    "Tube wall": "How thick each tube's wall is." + _LEN,
    "Hex across flats": "The bit's size across two flat sides: 6.35 mm for 1/4 in bits." + _LEN,
    "Spacing": "Distance from the middle of one cutout to the next. More room makes tools easier to grab." + _LEN,
    "Slots": "How many slots",
    "Slot width": "How wide each slot is, side to side." + _LEN,
    "Slot length": "How long each slot is, front to back." + _LEN,
    "Tilt": "Lean the slots this many degrees, so wrench heads fit closer together",
    "Width": "Outside width, left to right." + _LEN,
    "Depth": "Outside depth, back to front." + _LEN,
    "Pocket width": "How wide each pocket is, side to side." + _LEN,
    "Pocket length": "How long each pocket is, front to back." + _LEN,
    "Pockets": "How many pockets side by side",
    "Pocket depth": "How deep the pocket is cut into the holder." + _LEN,
    "Wall between": "How thick the wall is between pockets." + _LEN,
    "Bump height": "How high the bump stands off the floor. Holders above get a recess this deep "
                   "underneath, or are kept off it." + _LEN,
    "Tool length": "The tool's overall length, end to end." + _LEN,
    "Tool body diameter": "How wide the tool's body is at its thickest." + _LEN,
    "Shape|Finger notch to lift the tool out": "Cut a round notch at the side of the pocket so you can get a "
                                               "finger under the tool",

    # ------------------------------------------------------------ box settings
    "BoxDialog|Start from": "Fill in the size from a common box or one you saved",
    "BoxDialog|Name": "A name for this box, shown in the box list when you save it",
    "Peg grid": "Holders have sockets underneath that drop onto pegs on a printed base plate, so you can move "
                "them around later",
    "Gridfinity": "Use the Gridfinity standard: a 42 mm baseplate grid, with holders and bins that stand in it",
    "Printed on the plate": "Print the holders as one piece with the base plate. Strongest, but you can't move "
                            "them later.",
    "Loose, no plate": "Print the holders on their own to sit loose in the box, with no base plate",
    "Round holder sizes up to whole peg squares": "Make every holder a whole number of peg squares, so holders "
                                                  "line up neatly side by side",
    "Bed width": "Your printer's bed width, as the printer's specs give it. Plates and holders bigger than the "
                 "printable part are split." + _LEN,
    "Bed depth": "Your printer's bed depth, as the printer's specs give it. Plates and holders bigger than the "
                 "printable part are split." + _LEN,
    "Unprintable edge": "How much of the bed's outside edge the printer can't print on, each side. A 256 mm bed "
                        "that prints parts up to 245 mm has about 5.5 mm. Leave 0 if the printer can use the "
                        "whole bed." + _LEN,
    "Tile joints": "How plate tiles join: dovetails lock them together, or butt joints sit side by side",
    "Apply": "Use these settings",
    "Cancel": "Close without changing anything",

    # ------------------------------------------------------------ export
    "What to export": "Choose which parts to write",
    "The whole insert as one file, everything in place": "One file per layer with every part where it sits, "
                                                          "to check the fit or print in one go",
    "Only the selected holder": "Write only the holder that is selected now",
    "Fit test: the top 6 mm of each holder, to check your tools fit first":
        "Print just the top slice of each holder, fast and cheap, to check your tools drop in before you print "
        "the whole thing",
    "Box floor": "Export the parts for the box floor",
    "Lid organiser": "Export the parts for the organiser in the lid",
    "3MF": "3MF keeps every part as a named object. Most slicers open it.",
    "STL": "STL is the most common print file. Every slicer opens it.",
    "OBJ": "OBJ is a plain mesh that many 3D programs open",
    "PLY": "PLY is a plain mesh that many 3D programs open",
    "GLB": "GLB is a 3D model for viewing and sharing, in a browser or phone",
    "ExportDialog|Folder": "The folder the print files go in",
    "Browse": "Pick the folder the print files go in",
    "Export": "Write the print files",

    # ------------------------------------------------------------ trace one tool
    "Choose a photo, drawing or scan": "Open a photo of the tool on plain paper, a drawing (SVG or DXF), or a "
                                       "scan of its outline",
    "TraceDialog|Name": "A name for the traced holder, as it will show in My holders",
    "Smoothing": "Smooth the traced outline: left keeps every detail, right gives rounder, simpler curves",
    "Light tool on a dark background": "Tick this when the tool is lighter than what it lies on",
    "Finger notch to lift the tool out": "Cut a round notch at the side of the pocket so you can get a finger under "
                                         "the tool",
}

PATTERNS = [
    (r"\d+ .*", "Open this recent layout"),
    (r"each unique part once, ready to print.*", "One file per different part, laid flat and ready to slice. "
                                                 "Repeated parts are written once with a count."),
    (r"holders here.*", "Select this holder to change it"),
]

tips.add(TABLE, PATTERNS)
