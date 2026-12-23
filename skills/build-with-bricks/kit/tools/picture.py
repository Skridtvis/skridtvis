"""picture.py OUT.png : assembles and renders the state, front and three-quarter, one picture. Prints the facts as JSON.
It has no help option: every call is a real run and rewrites state/assembly.ldr and state/picture.ldr."""
import sys, os, subprocess, json
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import assemble
from kit_pictures import join
W = assemble.W
R = os.path.join(os.path.dirname(HERE), "render", "render.py")
out = sys.argv[1]; info = assemble.run(); P = os.path.join(W, "state", "picture.ldr")
for k, a in (("f", ["--az", "0", "--el", "6", "--pps", "9"]), ("q", ["--az", "32", "--el", "12", "--pps", "9"])):
    subprocess.run([sys.executable, R, P, out + f".{k}.png", "--ss", "2", *a], check=True, capture_output=True)
join([out + ".f.png", out + ".q.png"], out, "#cedbe8", "foot")
print(json.dumps(info))
