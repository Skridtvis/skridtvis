"""kit_read.py: an LDraw file read for the kit, with an account of what could not be read. The SDK leaves out every line it does not
know (a part outside its catalogue, a primitive, an unpacked sub-file, a mirrored or stretched part) and only warns; a check on what is
left would read as passed. Its own list of colours is short: the others come from the LDraw library's LDConfig.ldr (LDRAW_DIR), as color() gives them."""
import os, re, shutil, sys, tempfile, warnings
import bricklayer as bl
if os.path.dirname(os.path.abspath(__file__)) not in sys.path: sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import axle_tips, no_area, own_places, figure_joints, grid_cells  # a bevelled axle holds up to its tip; a face without area is no surface; a few connectors stand where the shape has them; a minifigure's joints hold; before the first part is read; a grid cell starts from the part's own studs


def ldconfig():
    """The LDConfig.ldr of the LDraw library, or None."""
    f = os.path.join(os.path.expanduser(os.environ.get("LDRAW_DIR") or "~/ldraw"), "LDConfig.ldr")
    return f if os.path.isfile(f) else None


def _read(path, notes=None, unread=None):
    text = open(path, encoding="utf-8", errors="replace").read()
    if notes is not None:  # a file a person brings: two habits of such files are read as they are meant (known_joints/habits.py)
        from known_joints import habits
        text, said, drawn = habits.tidy(text); notes += said; unread.update(drawn)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, os.path.basename(path)); open(path, "w", encoding="utf-8").write(text); return _read(path)
    if "BENT PART" in text:  # a bent hose the kit wrote: its sub-file is one part (bent.py)
        import bent
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, os.path.basename(path)); open(path, "w", encoding="utf-8").write(bent.absorb(text)); return _library(path)
    return _library(path)


def _library(path):
    if os.environ.get("LDRAW_LIBRARY_PATH") or not ldconfig():
        return bl.read_ldraw(path)
    with tempfile.TemporaryDirectory() as d:  # a library that holds colours and no parts: what counts as a known part does not change
        os.mkdir(os.path.join(d, "parts")); shutil.copyfile(ldconfig(), os.path.join(d, "LDConfig.ldr"))
        return bl.read_ldraw(path, ldraw_library=d)


def read(path, notes=None):
    """(the model, {what was left out: number of lines}). The second is empty when the whole file was read. With a list in `notes` the file is read
    as one that a person brings, and what was taken as it is meant is written there."""
    unread = {}
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        model = _read(os.path.expanduser(path), notes, unread)
    lost = {"a drawing in the file that is no part the kit knows: '%s'" % k: n for k, n in unread.items()}  # the SDK drops these without a word
    for w in said:
        m = re.match(r"(?:skipped|dropped) (\d+) lines?: (.*)", str(w.message), re.S)
        if m and (not m[2].startswith("malformed line") or re.match(r"malformed line ['\"]1(\s|\\t)", m[2])):
            why = m[2].replace("uncatalogued part", "part the kit does not know:")
            lost[why] = lost.get(why, 0) + int(m[1])
        elif not m:  # an unknown colour, a bad colour line: no part is missing
            warnings.warn(w.message)
    return model, lost


def said(lost, where="the file"):
    """One line for the head of a report, or "" when nothing is missing."""
    if not lost:
        return ""
    n = sum(lost.values()); top = sorted(lost.items(), key=lambda kv: (-kv[1], kv[0]))
    return "NOT READ: %d line%s of %s; %s. What follows is about the other parts only" % (
        n, "" if n == 1 else "s", where, "; ".join("%s (x%d)" % kv for kv in top[:8]) + ("; and %d more kinds" % (len(top) - 8) if len(top) > 8 else ""))
