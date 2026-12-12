# SPDX-License-Identifier: Apache-2.0
"""What code produced an output: the package version, a hash of the package's own files, and the git commit only
when the package sits at the top of its own git checkout (installed inside someone else's repository, that
repository's commit is not ours and is never reported)."""
import hashlib
import os
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))


def version():
    import sys
    return sys.modules[__package__].__version__


def source_hash(pkg_dir=_HERE):
    """sha256 (first 16 hex digits) of every file of the package that decides an output: its Python modules, the
    rule text, the override tables and the data files, by relative path and content. Needs no git."""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(pkg_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for fn in sorted(files):
            if not fn.endswith((".py", ".md", ".json")):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, pkg_dir).replace(os.sep, "/")
            with open(p, "rb") as f:
                h.update(rel.encode() + b"\0" + f.read() + b"\0")
    return h.hexdigest()[:16]


def git_top_commit(folder):
    """(sha, dirty) of the git checkout whose top level is `folder` itself; (None, False) when `folder` is not the
    top of a checkout (a plain copy, an unpacked download, a folder inside someone else's repository) or git is
    absent. `dirty` is True when the checkout has uncommitted changes."""
    folder = os.path.abspath(folder)
    try:
        top = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
        if not top or os.path.realpath(top) != os.path.realpath(folder):
            return None, False
        sha = subprocess.run(["git", "-C", folder, "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
        if len(sha) != 40:
            return None, False
        dirty = subprocess.run(["git", "-C", folder, "status", "--porcelain"], capture_output=True, text=True,
                               timeout=10).stdout.strip()
        return sha, bool(dirty)
    except (OSError, subprocess.SubprocessError):
        return None, False


def tree_hash(root):
    """sha256 of a folder's content: every file's '/'-separated relative path and its bytes, in sorted order,
    hidden files and folders (a name starting with '.', such as .git) left out. File times and the order a disk
    lists files in play no part, so two unpackings of one archive give the same hash. Returns (hex, file count)."""
    h = hashlib.sha256()
    n = 0
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fn in sorted(files):
            if fn.startswith("."):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            fh = hashlib.sha256()
            with open(p, "rb") as f:
                for block in iter(lambda: f.read(1 << 16), b""):
                    fh.update(block)
            h.update(rel.encode("utf-8") + b"\0" + fh.hexdigest().encode() + b"\n")
            n += 1
    return h.hexdigest(), n


def package_commit(repo_dir=None, short=False):
    """The git commit of the checkout this package belongs to, '+dirty' when the package's files differ from it;
    None when the package's parent folder is not the top of a git checkout (an installed copy, an export)."""
    repo_dir = os.path.abspath(repo_dir or os.path.dirname(_HERE))
    sha, _dirty = git_top_commit(repo_dir)
    if not sha:
        return None
    try:
        if short:
            sha = subprocess.run(["git", "-C", repo_dir, "rev-parse", "--short", "HEAD"], capture_output=True,
                                 text=True, timeout=10).stdout.strip() or sha
        dirty = subprocess.run(["git", "-C", repo_dir, "status", "--porcelain", "--", "skridtvis"], capture_output=True,
                               text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return sha + ("+dirty" if dirty else "")
