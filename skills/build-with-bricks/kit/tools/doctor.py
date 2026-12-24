"""doctor.py [--quick]: is this machine ready to build? Run it first, in the Python you will build with.
Checks Python, the virtual environment, the bricklayer SDK, numpy, the LDraw library (LDRAW_DIR) and its studs,
Pillow, a C compiler or a compiled renderer, the kit's cache folder, then runs the tests of the colour check (some seconds;
--quick leaves them out). Prints one fixed line per item:
    ok       <item>: <what was found>
    MISSING  <item>: <what is wrong>. Fix: <how>
    WARN     <item>: <what is odd>. <what it costs>
The last line is READY or NOT READY. Exit code 0 when ready. Changes nothing but the renderer's cache."""
import os, shutil, subprocess, sys, tempfile
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, "render"))
from rast_name import rast_name
args = sys.argv[1:]
if any(a not in ("--quick",) for a in args):
    sys.exit(__doc__)
bad = []


def ok(item, what):
    print("ok       %s: %s" % (item, what))


def missing(item, what, fix):
    bad.append(item); print("MISSING  %s: %s. Fix: %s" % (item, what, fix))


def warn(item, what, cost):
    print("WARN     %s: %s. %s" % (item, what, cost))


v = sys.version_info
if v < (3, 11):
    missing("python", "%d.%d is too old" % v[:2], "install Python 3.14 and make the venv with it")
elif v >= (3, 15):
    warn("python", "%d.%d: the SDK's install is known to fail here" % v[:2], "If the import below fails, make the venv with Python 3.14")
else:
    ok("python", "%d.%d.%d at %s" % (v[0], v[1], v[2], sys.executable))
if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
    ok("venv", sys.prefix)
else:
    warn("venv", "not running inside a virtual environment", "Packages go into the system Python; a venv keeps the kit's SDK version apart")
try:
    import bricklayer
    from importlib.metadata import version
    try:
        bv = version("bricklayer-sdk")
    except Exception:
        bv = getattr(bricklayer, "__version__", "?")
    ok("bricklayer", "SDK %s" % bv)
except Exception as e:
    missing("bricklayer", "cannot import it (%s)" % str(e)[:80], "pip install bricklayer-sdk inside the venv")
try:
    import numpy
    ok("numpy", numpy.__version__)
except Exception:
    missing("numpy", "cannot import it", "pip install numpy inside the venv")
try:
    import PIL
    from PIL import ImageFont
    ImageFont.load_default(16)
    ok("pillow", "%s; joins the views into sheets" % PIL.__version__)
except Exception as e:
    missing("pillow", "cannot import it, or it has no font of its own (%s)" % str(e)[:60], "pip install --upgrade pillow inside the venv (10.1 or later)")
ld = os.environ.get("LDRAW_DIR", os.path.expanduser("~/ldraw"))
if os.path.isfile(os.path.join(ld, "LDConfig.ldr")):
    ok("ldraw", ld)
    if os.path.isfile(os.path.join(ld, "p", "stud.dat")):
        ok("studs", "found; every picture draws them plain")
    else:
        warn("studs", "no stud.dat in %s/p" % ld, "Pictures show no studs; install the complete LDraw library")
else:
    missing("ldraw", "no LDraw library at %s" % ld, "download complete.zip from https://library.ldraw.org/updates, unpack it, set LDRAW_DIR to its 'ldraw' folder")
cache = os.path.expanduser(os.environ.get("KIT_CACHE", os.path.join(KIT, "render")))
try:
    os.makedirs(cache, exist_ok=True)
    t = os.path.join(cache, ".doctor-write-test"); open(t, "w").write("x"); os.remove(t)
    ok("cache", "%s is writable%s" % (cache, "" if os.environ.get("KIT_CACHE") else " (set KIT_CACHE to keep it outside the kit)"))
except Exception as e:
    missing("cache", "%s is not writable (%s)" % (cache, str(e)[:60]), "set KIT_CACHE to a folder you can write")
rast = os.path.isfile(os.path.join(cache, rast_name()))  # one compiled on another system does not count
cc = os.environ.get("CC", "cc")


def compiles():
    """"" when the compiler makes a tiny program that uses the maths library, as the renderer does, and the program runs; else what went wrong."""
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, "t.c"), os.path.join(d, "t.exe")
        with open(src, "w") as f:
            f.write("#include <stdio.h>\n#include <math.h>\nint main(int n, char **v){ printf(\"%d\", (int)floor(sqrt(48.0 + n))); return 0; }\n")
        try:
            r = subprocess.run([cc, "-O2", "-o", out, src, "-lm"], capture_output=True, text=True, errors="replace", timeout=120)
            if r.returncode:
                return (r.stderr.strip().splitlines() or ["exit code %d and no message" % r.returncode])[0][:160]
            r = subprocess.run([out], capture_output=True, text=True, errors="replace", timeout=60)
            return "" if r.stdout == "7" else "the program it made does not run"
        except (OSError, subprocess.SubprocessError) as e:
            return str(e)[:160]


wrong = compiles() if shutil.which(cc) else ""
if wrong and rast:
    warn("compiler", "%s is there but does not work (%s)" % (cc, wrong), "Pictures work from the renderer in the cache; with another KIT_CACHE or a changed rast.c they will not")
elif wrong:
    missing("compiler", "%s is there but does not work: %s" % (cc, wrong), "repair or install one (macOS: xcode-select --install; Linux: gcc and the C library's headers) or set CC to one that works")
elif shutil.which(cc):
    ok("compiler", "%s works (a small program was compiled and run); the renderer compiles on first use%s" % (cc, " (compiled already)" if rast else ""))
elif rast:
    ok("compiler", "none, but a compiled renderer is in the cache")
else:
    missing("compiler", "no C compiler (%s) and no compiled renderer" % cc, "install one (macOS: xcode-select --install; Linux: gcc) or set CC")
if "--quick" in args:
    print("skipped  selftest: --quick")
elif bad:
    print("skipped  selftest: fix the missing items first")
else:
    print("running  selftest: the tests of the colour check", flush=True)
    r = subprocess.run([sys.executable, os.path.join(KIT, "modes", "test_modes.py")], capture_output=True, text=True)
    last = (r.stderr.strip().splitlines() or ["(no output)"])[-1]
    if r.returncode == 0:
        ok("selftest", last)
    else:
        fails = [l for l in r.stderr.splitlines() if l.startswith(("FAIL:", "ERROR:"))]
        missing("selftest", "%s; %s" % (last, "; ".join(fails)[:300] or (r.stderr.strip()[-200:])), "run ~/.build-with-bricks/python kit/modes/test_modes.py and read the FAIL lines")
print("READY" if not bad else "NOT READY: " + ", ".join(bad))
sys.exit(0 if not bad else 1)
