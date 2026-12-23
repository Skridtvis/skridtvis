"""install.py [--to FOLDER] [--ldraw FOLDER | --zip FILE] [--no-colours]: everything the kit needs, in one folder, with one command.

    python3 kit/install.py

Puts into FOLDER (default ~/.build-with-bricks): a Python environment with the SDK, the LDraw parts library, the lists of made colours, a cache,
and `python`, a small script that starts Python with all of it set. Takes about 160 MB of download and 850 MB of disk. Nothing outside FOLDER is
changed; to take it all away, delete FOLDER. Run again, it does only what is still missing.
  --ldraw FOLDER  use a parts library you have already     --zip FILE  use a complete.zip you have downloaded already
  --no-colours    leave out the lists of made colours (rebrickable.com)
On Windows follow INSTALL.md by hand; on Linux too, if this stops."""
import argparse, os, shlex, shutil, subprocess, sys, time, urllib.request, zipfile

KIT = os.path.dirname(os.path.abspath(__file__))
ZIP = "https://library.ldraw.org/library/updates/complete.zip"
GOOD = ((3, 14), (3, 13), (3, 12), (3, 11))  # the SDK's install fails on 3.15


def stop(why):
    sys.exit("install: " + why)


def say(what):
    print("[%3d s] %s" % (time.time() - T0, what), flush=True)


def python():
    """A Python this kit runs on: this one, else one found on the path."""
    for p in [sys.executable] + [shutil.which("python%d.%d" % v) for v in GOOD]:
        if p:
            r = subprocess.run([p, "-c", "import sys, venv, ensurepip; print(*sys.version_info[:2])"], capture_output=True, text=True)
            if r.returncode == 0 and tuple(map(int, r.stdout.split())) in GOOD:
                return p
    stop("needs Python 3.11 to 3.14; this is %d.%d, and none of those is on the path. Install Python 3.14 (python.org, or: brew install python@3.14) and run this again" % sys.version_info[:2])


def run(cmd, env=None, quiet=True):
    r = subprocess.run(cmd, env=env, stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None, text=True)
    if r.returncode:
        stop("this went wrong: %s\n%s" % (" ".join(map(shlex.quote, cmd)), (r.stdout or "")[-1500:]))


def library(to, zipped):
    """The parts library from complete.zip, without its sample models and textures, which the kit never reads."""
    file = os.path.expanduser(zipped) if zipped else os.path.join(to, "complete.zip")
    if not zipped:
        say("download the LDraw parts library, 137 MB")
        try:
            with urllib.request.urlopen(urllib.request.Request(ZIP, headers={"User-Agent": "build-with-bricks"}), timeout=60) as r, open(file, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        except OSError as e:
            stop("could not download %s (%s). Download it in a browser and run this again with --zip FILE" % (ZIP, e))
    say("unpack it, 600 MB")
    part = os.path.join(to, "ldraw-unpacking"); shutil.rmtree(part, ignore_errors=True)
    try:
        with zipfile.ZipFile(file) as z:
            z.extractall(part, [n for n in z.namelist() if n.startswith("ldraw/") and not n.startswith(("ldraw/models/", "ldraw/parts/textures/"))])
    except (OSError, zipfile.BadZipFile) as e:
        stop("cannot unpack %s: %s" % (file, e))
    if not os.path.isfile(os.path.join(part, "ldraw", "LDConfig.ldr")):
        stop("%s is not the LDraw library: no LDConfig.ldr in it" % file)
    os.rename(os.path.join(part, "ldraw"), os.path.join(to, "ldraw")); os.rmdir(part)
    if not zipped:
        os.remove(file)
    return os.path.join(to, "ldraw")


ap = argparse.ArgumentParser(usage=__doc__)
ap.add_argument("--to", default="~/.build-with-bricks"); ap.add_argument("--ldraw"); ap.add_argument("--zip"); ap.add_argument("--no-colours", action="store_true")
a = ap.parse_args(); T0 = time.time()
if os.name != "posix":
    stop("not made for this system: follow INSTALL.md by hand")
has = lambda d: d and os.path.isfile(os.path.join(os.path.expanduser(d), "LDConfig.ldr"))
if a.ldraw and not has(a.ldraw):
    stop("no LDConfig.ldr in %s: give the folder called ldraw" % a.ldraw)
to = os.path.abspath(os.path.expanduser(a.to)); py = python(); os.makedirs(to, exist_ok=True)
vpy = os.path.join(to, "venv", "bin", "python")
if subprocess.run([vpy, "-c", "import bricklayer, PIL"], capture_output=True).returncode if os.path.exists(vpy) else True:
    say("Python environment with the SDK (%s)" % py)
    run([py, "-m", "venv", "--clear", os.path.join(to, "venv")])
    run([vpy, "-m", "pip", "install", "-q", "--disable-pip-version-check", "bricklayer-sdk==0.1.0", "pillow==13.0.0"])
start = os.path.join(to, "python"); before = None
if os.path.exists(start):  # an earlier run: the library it used
    before = next((shlex.split(l)[1].split("=", 1)[1] for l in open(start) if l.startswith("export LDRAW_DIR=")), None)
ld = next((os.path.abspath(os.path.expanduser(d)) for d in (a.ldraw, before, os.path.join(to, "ldraw"), os.environ.get("LDRAW_DIR"), "~/ldraw") if has(d)), None)
if not ld:
    if shutil.disk_usage(to).free < 1.5e9:
        stop("less than 1.5 GB free on the disk of %s" % to)
    ld = library(to, a.zip)
vals = {"LDRAW_DIR": ld, "KIT_CACHE": os.path.join(to, "cache"), "MODEL_SKILLS_CACHE": os.path.join(to, "colours")}
with open(start, "w") as f:
    f.write("#!/bin/sh\n# made by kit/install.py: Python with everything the kit needs\n" + "".join("export %s=%s\n" % (k, shlex.quote(v)) for k, v in vals.items())
            + "exec %s \"$@\"\n" % shlex.quote(vpy))
os.chmod(start, 0o755)
if not a.no_colours and not os.path.exists(os.path.join(to, "colours", "produced-index.json.gz")):
    say("lists of made colours from rebrickable.com, 20 MB")
    run([start, os.path.join(KIT, "modes", "produced.py"), "build"])
say("look at everything once (kit/tools/doctor.py)")
r = subprocess.run([start, os.path.join(KIT, "tools", "doctor.py"), "--quick"]).returncode
say("done. Wherever the texts say python, write: %s" % shlex.quote(start) if r == 0 else "not ready: see the lines with MISSING above")
sys.exit(r)
