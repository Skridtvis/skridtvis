"""rast_name.py: the file name of the compiled renderer."""
import hashlib, os, platform, re


def rast_name():
    """rast-<sum of rast.c>-<system>-<processor>, for example rast-585cb886-darwin-arm64. A changed rast.c gets a fresh program,
    and a program compiled on another system, carried along in a copied cache, is never run: it has another name."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rast.c"), "rb") as fh:
        tag = hashlib.sha1(fh.read()).hexdigest()[:8]
    here = re.sub(r"[^a-z0-9_]+", "_", platform.system().lower()) + "-" + re.sub(r"[^a-z0-9_]+", "_", platform.machine().lower())
    return "rast-%s-%s%s" % (tag, here, ".exe" if os.name == "nt" else "")
