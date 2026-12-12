# SPDX-License-Identifier: Apache-2.0
"""Reading an LDraw model (.ldr or .mpd), flattened to world coordinates.

    m = Model(path) # .ldr or .mpd
    parts = m.flat() # [FlatPart], every leaf part, submodels expanded
    m.find(name) # a part file: parts the file embeds first, then the library

An embedded `0 FILE` block whose header declares a part (`0 !LDRAW_ORG Part`, `Unofficial_Part`,
`Shortcut` or `Unofficial_Shortcut`, the MPD convention) is a leaf part in flat(), exactly like
a library part; a block without such a header is a submodel and is expanded.

find() resolves such an embedded part from the file itself, before the library, as MPD readers
do. The part blocks, and every embedded block they reference in turn (a subpart or primitive
shipped in the same file), are unpacked into a content-addressed cache folder, never a per-load
folder. An embedded block wins over a file of the same name in the library.

Coordinates are LDraw: LDU, -Y is up. A FlatPart's R is the row-major 3x3 world rotation.

This module reads LDraw text only. It has one extension point, `EXTENSION`, for a program that
uses it as a library and needs to read another model format or correct placements by a table of
its own; the package sets none, and with none set only LDraw text is read. `EXTENSION` is None or
an object with:

- `extensions`: a tuple of lower-case file extensions it reads (`model_extensions` adds them);
- `read_container(path)`: (LDraw text, [names of the part files the container carries], a handle
  passed back to `container_blobs`);
- `container_blobs(handle, names)`: [(relative path, bytes)] of those part files;
- `find_marker(main_lines)`: a marker the extension finds in the main block's lines, or None;
- `origins_on(path, marker, origins)`: True when its placement table applies to this file;
- `table()`: its placement table, a dict;
- `place(table, ref, R, pos, colour, path, idx)`: a `FlatPart` for a leaf placement, or None to
  place it as written;
- `origin_report(model, parts)`: an `OriginReport`.

## How a file is read

- Text: UTF-8 (a byte order mark is dropped, so it never hides the first line), or UTF-16 when the
  file starts with a UTF-16 byte order mark. A zip container is refused.
- The blocks of an `.mpd`: `0 FILE`, `0 NOFILE` and `0 !DATA` are read as tokens (spaces or tabs,
  leading whitespace allowed). Lines before the first `0 FILE` belong to no block, unless they place
  one of the file's own blocks (a main model written without its own `0 FILE` line, which some
  writers produce); then they are the main model. Lines after a `0 NOFILE` up to the next `0 FILE`,
  and a `0 !DATA` block, belong to no block and are not read as the model. The main
  model is the first block, in file order, that places something (a type 1 line) and does not
  declare itself a part; when no block places anything, the first block. So an empty first
  `0 FILE` block, or a header or a stray placement before it, never hides the model that follows.
- Two `0 FILE` blocks of one name (names are case-insensitive): the first is read, and the name is
  listed in `Model.duplicates` (a caller that judges the model should refuse it or say so).
- `flat()` counts the placements of the whole tree before it expands anything (counts multiplied
  along the references), and refuses a file past `MAX_FLAT` placements, or past `EXPANSION_FREE`
  placements and more than `MAX_EXPANSION` times its own placement lines, a submodel that places
  itself (directly or through others), or a chain of submodels deeper than `MAX_DEPTH`, each with a
  message. A type 1 line whose numbers do not read, or are not finite, is refused with its line.
- Part names are case-insensitive, as LDraw's are: the library lookup reads `3001.DAT` as `3001.dat`.
  A flat part's `part` is the name as written in the file; `_ext_lower` writes its extension `.dat`.

Module state: the library lookup is captured at import (`_LIB_FIND`) and `EXTENSION` is one global, so
a program that changes the library folder or the extension while models are read from several threads
gets no guarantee; read models from one thread, or give each process its own library setting.
"""
import hashlib
import math
import os
import re
import shutil
import tempfile
from dataclasses import dataclass

from . import ldraw

I3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
_LIB_FIND = ldraw._find  # captured before mesh.part_triangles ever patches ldraw._find
MAX_FLAT = 200_000        # placements once submodels are expanded: past this a file is refused, not read (the count
                          # is made on the reference tree before anything is expanded, so a refusal is immediate)
# A file may multiply its own placement lines by its submodels at most MAX_EXPANSION times once it places more than
# EXPANSION_FREE parts: the work of a check follows the placements, so a few lines that expand to a great many parts
# are refused at once. Measured on the 1,836 models of the LDraw Official Model Repository (2026-12): at most 10,759
# placements, at most 2.9 placements per placement line written.
MAX_EXPANSION = 100
EXPANSION_FREE = 10_000
MAX_DEPTH = 20            # submodels nested deeper than this are refused, not read
EXTENSION = None   # the extension point (module docstring); None means plain LDraw text


def io_cache_root():
    """Where embedded part blocks are unpacked. SKRIDTVIS_IO_CACHE overrides it (tests set it); the
    default is the user's own cache folder (skridtvis/embedded-parts under $XDG_CACHE_HOME, or else ~/.cache/skridtvis/embedded-parts), made
    readable by the user only, never a shared temporary folder."""
    got = os.environ.get("SKRIDTVIS_IO_CACHE")
    if got:
        return got
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    root = os.path.join(base, "skridtvis", "embedded-parts")
    os.makedirs(root, mode=0o700, exist_ok=True)
    return root

def _unpack_blobs(blobs):
    """The mechanism behind `_unpack_custom`, for any [(relative path, bytes)] list: one
    folder per distinct content, io_cache_root()/<sha256 of the list>. A later entry with the
    same relative path overwrites an earlier one."""
    h = hashlib.sha256()
    h.update(b"engine\0" + ldraw.code_key("ldr_io").encode() + b"\0")
    for rel, data in blobs:
        h.update(rel.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    root = io_cache_root()
    final = os.path.join(root, h.hexdigest())
    if os.path.isdir(final):
        return final
    os.makedirs(root, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".partial-", dir=root)
    try:
        for rel, data in blobs:
            dest = os.path.join(tmp, rel)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as f:
                    f.write(data)
            except (FileExistsError, NotADirectoryError, IsADirectoryError):
                # a block named "x.dat" and another named "x.dat/y.dat"
                # collide as paths (one wants "x.dat" to be a file, the other
                # a folder of that name). Contrived, but the file must still
                # open: skip the entry that lost the collision rather than
                # crashing the whole load. Its own name then simply resolves
                # nowhere, the same honest report as any other missing part.
                continue
        try:
            os.rename(tmp, final)
        except OSError:
            if not os.path.isdir(final):  # lost a race only if the winner's folder is there
                raise
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
    return final


def _norm_name(name):
    """An LDraw file reference as a relative path: stripped, lower case, forward slashes."""
    return name.strip().replace("\\", "/").lower()


def _safe_rel(rel):
    """A block name usable as a path inside the cache folder on every platform: non-empty, forward
    slashes only, relative, no `..`, no empty or dot-only part, no drive name and no colon at all
    (`C:/x`, `c:x`), no backslash (`\\\\server\\x`, `..\\x`), no control character."""
    if not rel or "\\" in rel or ":" in rel or rel.startswith("/"):
        return False
    if any(ord(ch) < 32 for ch in rel):
        return False
    parts = rel.split("/")
    return all(p and p.strip(".") and p == p.rstrip(" .") for p in parts)


_PART_ORG_TYPES = ("part", "unofficial_part", "shortcut", "unofficial_shortcut")


def declares_part(lines):
    """True when an embedded file's header (its leading run of `0` meta lines, blank lines
    skipped) carries `0 !LDRAW_ORG <type>` with a part type: Part, Unofficial_Part, Shortcut,
    Unofficial_Shortcut (any case, trailing `UPDATE ...` allowed). The header ends at the
    first line that is not a meta line; a declaration after that does not count."""
    for ln in lines:
        t = ln.split()
        if not t:
            continue
        if t[0] != "0":
            return False
        if len(t) >= 3 and t[1] == "!LDRAW_ORG":
            return t[2].lower() in _PART_ORG_TYPES
    return False


def _places(lines):
    """True when one of `lines` is a type 1 line (it places a part or a submodel)."""
    for ln in lines:
        t = ln.split()
        if t and t[0] == "1":
            return True
    return False


# The MPD block commands, read as LDraw reads every line: tokens split by any run of spaces or tabs, leading
# whitespace allowed. `0 FILE <name>` starts a block (the name is the rest of the line, inner spaces kept); `0 NOFILE`
# ends one, and nothing up to the next `0 FILE` belongs to any block; `0 !DATA <name>` starts a data block, which is
# not LDraw text and is read as no block. `0 FILENAME` and the like are comments, not block commands.
_BLOCK_CMD = re.compile(r"^[ \t]*0[ \t]+(FILE|NOFILE|!DATA)(?:[ \t]+(.*?))?[ \t]*$")


def _block_cmd(ln):
    """(command, name) for a `0 FILE`, `0 NOFILE` or `0 !DATA` line, else None."""
    m = _BLOCK_CMD.match(ln)
    return (m.group(1), m.group(2) or "") if m else None


def _places_a_block(lines, cmds):
    """True when the lines before the first `0 FILE` place one of the file's own blocks: they are then a main model
    written without its own `0 FILE` line (as some writers do), not stray lines. A placement there of anything else
    (a library part) belongs to no block."""
    first = next(k for k, c in enumerate(cmds) if c is not None and c[0] == "FILE")
    names = {c[1].lower() for c in cmds if c is not None and c[0] == "FILE"}
    for ln in lines[:first]:
        t = ln.split()
        if len(t) >= 15 and t[0] == "1" and " ".join(t[14:]).lower() in names:
            return True
    return False


def _parse_blocks(text, dups=None):
    """(files, order, owners) of an LDraw text: {block name: its lines} (the `0 FILE` lines
    themselves excluded), the block names in file order, and for each line of `text.splitlines()` the
    name of the block that holds it, None for a line no block holds (a block command line, anything
    before the first `0 FILE` unless it places one of the file's blocks (`_places_a_block`), after a
    `0 NOFILE` or in a `0 !DATA` block, a later block of a name already used). When the text has no
    `0 FILE` at all, or its lines before the first `0 FILE` place one of its blocks, those lines are
    the block "__main__".
    A second block of a name already used is not read; its name is appended to `dups` (a list) when
    given."""
    lines = text.splitlines()
    cmds = [_block_cmd(ln) for ln in lines]
    has_file = any(c is not None and c[0] == "FILE" for c in cmds)
    files, order, owners = {}, [], []
    cur = None
    if not has_file or _places_a_block(lines, cmds):
        cur = "__main__"
        files[cur] = []
        order.append(cur)
    for k, ln in enumerate(lines):
        c = cmds[k] if has_file else None
        if c is not None:
            cur = None              # NOFILE and !DATA end the block; so does FILE, before it starts its own
            if c[0] == "FILE":
                cur = c[1].lower()
                if cur in files:
                    if dups is not None:
                        dups.append(cur)
                    cur = None      # the later block of a used name: read by nothing
                else:
                    files[cur] = []
                    order.append(cur)
            owners.append(None)
            continue
        if cur is None:
            owners.append(None)
            continue
        files[cur].append(ln)
        owners.append(cur)
    if not order:
        files["__main__"] = []
        order.append("__main__")
    return files, order, owners


def _decode(raw):
    """LDraw text from a file's bytes: UTF-16 when it starts with a UTF-16 byte order mark, else
    UTF-8 with any byte order mark dropped (undecodable bytes are replaced, never fatal)."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    return raw.decode("utf-8-sig", "replace")


def _numbers(t, where):
    """The 12 numbers of a type 1 line's tokens `t`, finite, or a ValueError naming the line."""
    try:
        v = [float(x) for x in t[2:14]]
    except ValueError:
        raise ValueError(f"{where}: a type 1 line whose numbers do not read: {' '.join(t)[:120]!r}") from None
    if not all(math.isfinite(x) for x in v):
        raise ValueError(f"{where}: a type 1 line with a number that is not finite: {' '.join(t)[:120]!r}")
    return v


def _ext_lower(ref):
    """A reference with a `.dat` extension in any case written `.dat` (LDraw names are case-insensitive)."""
    return ref[:-4] + ".dat" if ref[-4:].lower() == ".dat" else ref


@dataclass
class FlatPart:
    idx: int          # 1-based, in flattening order (stable for a given file)
    part: str         # as written in the file, e.g. "3023b.dat"
    colour: str       # LDraw colour code as a string (16 resolved to the inherited colour)
    R: tuple          # 9 floats, world rotation
    pos: tuple        # 3 floats, world position in LDU
    path: str         # submodel chain, "/"-joined, "" for the main model
    origin: object = None  # None, or a note an extension (`EXTENSION`) attached to the placement

    @property
    def up(self):
        """Where the part's own up (-Y) points in the world: 'up', 'down', '+X', '-X', '+Z',
        '-Z', or 'angled'."""
        v = (-self.R[1], -self.R[4], -self.R[7])
        k = max(range(3), key=lambda i: abs(v[i]))
        if abs(abs(v[k]) - 1) > 1e-3:
            return "angled"
        if k == 1:
            return "up" if v[k] < 0 else "down"
        return ("+" if v[k] > 0 else "-") + "XYZ"[k]



def model_extensions():
    """The file extensions a model may have: LDraw text, plus whatever an extension (`EXTENSION`) reads."""
    return (".ldr", ".mpd") + (tuple(EXTENSION.extensions) if EXTENSION else ())


class Model:
    def __init__(self, path, origins=None):
        """Read a .ldr or .mpd. `origins` is for an extension (`EXTENSION`) that corrects
        placements: None, "on" or "off" (also True and False); without such an extension it is
        checked and otherwise ignored."""
        if origins is True:
            origins = "on"
        elif origins is False:
            origins = "off"
        if origins not in (None, "on", "off"):
            raise ValueError(f"origins must be 'on' or 'off', not {origins!r}")
        hook = EXTENSION
        self.path = path
        self.zip = None
        self.custom = None
        names = []
        if hook is not None and path.lower().endswith(hook.extensions):
            text, names, self.zip = hook.read_container(path)
        else:
            with open(path, "rb") as f:
                raw = f.read()
            if raw[:4] == b"PK\x03\x04":
                raise ValueError(f"{path}: a zip container, not LDraw text; only LDraw text (.ldr or .mpd) "
                                 "is read here, so export the model from its editor as LDraw text")
            text = _decode(raw)
        self.duplicates = []
        self.files, self.order, self._owners = _parse_blocks(text, self.duplicates)
        self._lines = text.splitlines()
        self._ends_with_newline = text.endswith("\n")
        declared = {nm for nm in self.order if declares_part(self.files[nm])}
        # the main model: the first block that places something and is not a part (module docstring)
        self.main = next((nm for nm in self.order if nm not in declared and _places(self.files[nm])),
                         self.order[0])
        # an extension may mark a file (a comment line before the first placement) as one it wrote
        self.marker = hook.find_marker(self.files[self.main]) if hook else None
        self.origins_on = bool(hook and hook.origins_on(path, self.marker, origins))
        # Embedded blocks that declare themselves parts: leaves in flat(), never expanded.
        self.part_files = {nm for nm in declared if nm != self.main}
        # ... and resolved by find() from this file, before the library.
        # One cache folder for both a container's own part files and the embedded blocks.
        blobs = (hook.container_blobs(self.zip, names) if names else []) + self._embedded_blobs()
        if blobs:
            self.custom = _unpack_blobs(blobs)

    def _embedded_blobs(self):
        """[(relative path, bytes)] for every part block and every embedded block a part block
        reaches through its own type-1 references (a subpart or primitive carried in the same
        file). Paths are the block names, lower case, forward slashes, so find() sees them
        exactly where it looks for a container's part file of that name. Submodels no part block
        references are not included: flat() expands those and nothing resolves them by name."""
        if not self.part_files:
            return []
        by_norm = {_norm_name(nm): nm for nm in self.order if nm != self.main}
        todo = sorted(self.part_files)
        keep = set()
        while todo:
            nm = todo.pop()
            if nm in keep:
                continue
            keep.add(nm)
            for ln in self.files[nm]:
                t = ln.split()
                if len(t) >= 15 and t[0] == "1":
                    ref = by_norm.get(_norm_name(" ".join(t[14:])))
                    if ref is not None and ref not in keep:
                        todo.append(ref)
        return [(_norm_name(nm), ("\n".join(self.files[nm]) + "\n").encode("utf-8"))
                for nm in sorted(keep) if _safe_rel(_norm_name(nm))]

    def is_submodel(self, name):
        """True when a type-1 reference to `name` is expanded by flat(): it names an embedded
        file of this model that does not declare itself a part."""
        n = name.strip().lower()
        return n in self.files and n not in self.part_files

    def _carried(self, ref):
        """True when the file carries this part itself (an embedded part block or a part file of its
        container), which is read from the file and never from the library."""
        n = _norm_name(ref)
        if n in self.part_files:
            return True
        if self.custom:
            for cand in (n, "parts/" + n, "p/" + n, os.path.join("s", n)):
                if os.path.exists(os.path.join(self.custom, cand)):
                    return True
        return False

    def placements(self, root=None):
        """The number of parts flat() gives, counted on the reference tree without expanding it
        (a block's count is multiplied by the number of times it is placed). A ValueError when a
        submodel places itself, directly or through others, or the chain is deeper than MAX_DEPTH."""
        memo = {}

        def count(name, chain):
            if name in memo:
                return memo[name]
            n = 0
            for ln in self.files[name]:
                t = ln.split()
                if len(t) < 15 or t[0] != "1":
                    continue
                ref = " ".join(t[14:]).strip()
                if self.is_submodel(ref):
                    sub = ref.lower()
                    if sub in chain:
                        loop = " -> ".join(chain[chain.index(sub):] + [sub])
                        raise ValueError(f"the submodel {sub!r} places itself ({loop}): refused")
                    if len(chain) > MAX_DEPTH:
                        raise ValueError(f"submodels nested more than {MAX_DEPTH} deep "
                                         f"({' -> '.join(chain[:3])} -> ...): refused")
                    n += count(sub, chain + [sub])
                else:
                    n += 1
            memo[name] = n
            return n
        top = (root or self.main).lower()
        return count(top, [top])

    def flat(self, root=None):
        n = self.placements(root)
        if n > MAX_FLAT:
            raise ValueError(f"{n} placements once submodels are expanded, more than {MAX_FLAT}: refused")
        if n > EXPANSION_FREE:
            written = sum(1 for lines in self.files.values() for ln in lines if ln.split()[:1] == ["1"])
            if n > MAX_EXPANSION * written:
                raise ValueError(f"{n} placements once submodels are expanded, from {written} placement lines: "
                                 f"more than {MAX_EXPANSION} times the lines written (past {EXPANSION_FREE} "
                                 f"placements): refused")
        out = []
        table = EXTENSION.table() if self.origins_on else {}
        # what the walk passes over in the blocks it reads, said rather than dropped: a type 1 line too short to
        # place a part, and a block read as a submodel (no part header) that draws faces of its own, which only a
        # part's geometry would show; each as (block, what), once per block and line
        self.unread = []
        seen = set()

        def walk(name, R, o, colour, path, depth):
            if name not in seen:
                seen.add(name)
                faces = sum(1 for ln in self.files[name] if ln.split()[:1] in (["3"], ["4"]))
                if faces and depth:
                    self.unread.append((name, f"the block {name!r} has no part header, so it is read as a submodel, "
                                              f"and its {faces} face line(s) of its own are not read"))
                elif faces:
                    self.unread.append((name, f"the model draws {faces} face line(s) of its own outside any part, "
                                              f"which are not read"))
                for ln in self.files[name]:
                    t = ln.split()
                    if t[:1] == ["1"] and len(t) < 15:
                        self.unread.append((name, f"a type 1 line of {len(t)} fields (15 are needed: colour, "
                                                  f"position, matrix and the part) in "
                                                  f"{'the main model' if name == '__main__' else f'block {name!r}'} "
                                                  f"places no part: {' '.join(t)[:120]!r}"))
            for ln in self.files[name]:
                t = ln.split()
                if len(t) < 15 or t[0] != "1":
                    continue
                c = t[1] if t[1] != "16" else colour
                v = _numbers(t, f"{os.path.basename(self.path)}, block {name!r}")
                p = ldraw._app(R, v[0:3])
                p = (p[0] + o[0], p[1] + o[1], p[2] + o[2])
                R2 = ldraw._mul(R, tuple(v[3:12]))
                ref = " ".join(t[14:]).strip()
                if self.is_submodel(ref):
                    walk(ref.lower(), R2, p, c, path + [ref], depth + 1)
                else:
                    fp = (EXTENSION.place(table, ref, R2, p, c, path, len(out) + 1)
                          if table and not self._carried(ref) else None)
                    if fp is not None:
                        out.append(fp)
                        continue
                    al = ldraw.alias_pose(ref) if not self._carried(ref) else None
                    if al is not None:
                        # a moved alias with a turn (3464, 3139, 30028): the flat part is its target, posed as
                        # the alias file poses it, so conn rows and the solid (both read the target) sit right
                        tgt, Ra, da = al
                        sh = ldraw._app(R2, da)
                        out.append(FlatPart(len(out) + 1, tgt + ".dat", c, ldraw._mul(R2, Ra),
                                            (p[0] + sh[0], p[1] + sh[1], p[2] + sh[2]), "/".join(path)))
                        continue
                    out.append(FlatPart(len(out) + 1, ref, c, R2, p, "/".join(path)))

        walk((root or self.main).lower(), I3, (0.0, 0.0, 0.0), "16", [], 0)
        return out

    def origin_report(self, parts=None):
        """What an extension's placement table did to this model: an `OriginReport`, empty without one."""
        return EXTENSION.origin_report(self, parts) if (EXTENSION and self.origins_on) else OriginReport()

    def find(self, name):
        """Path of a part or primitive file: a part embedded in this file first, then this
        model's container's own parts, then the library."""
        if self.custom:
            n = name.replace("\\", "/").lower()
            if ldraw._escapes(n):
                return None
            for cand in (n, "parts/" + n, "p/" + n, os.path.join("s", n)):
                p = os.path.join(self.custom, cand)
                if os.path.exists(p):
                    return p
        return _LIB_FIND(name)


class OriginReport(dict):
    """`Model.origin_report()`'s result, one type whether or not an extension is set: a dict of
    {class: {...}} (empty without a placement table) plus `.table_differs`, True only when an extension says
    the model was written under another table than the loaded one. An attribute, never a key, so a reader that
    walks the dict by class reads it as a plain dict."""
    table_differs = False


