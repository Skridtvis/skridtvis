"""kit/hands/hands.py against a real server, every command of it, in a Python that has nothing but itself: no numpy, no SDK, no Pillow."""
import json
import os
import subprocess
import sys

from kit_path import KIT


def test_every_command_of_hands_py_runs_without_the_install(server, tmp_path):
    def hands(*args):
        r = subprocess.run([sys.executable, "-B", "-I", "-S", str(KIT / "hands/hands.py"), "m", *args], capture_output=True, text=True, cwd=tmp_path,
                           env={**os.environ, "HANDS_URL": server.url})
        assert r.returncode == 0 and "Traceback" not in r.stderr, (args, r.stdout[-300:], r.stderr[-300:])
        return r.stdout
    (tmp_path / "steps.json").write_text(json.dumps([{"op": "put", "part": "3001", "at": [0, 0, 0], "name": "a"}, {"op": "stack", "part": "3001", "on": "a"}]))
    assert "op" in hands("about") and "3633" in hands("parts", "railing")
    assert "ready" in hands("new") and "2 parts from 2 steps" in hands("build", "steps.json")
    assert "passed" in hands("check")
    assert "2 parts written" in hands("text", "m.ldr") and (tmp_path / "m.ldr").read_text().count("3001.dat") == 2
    assert "1 step" in hands("undo", "1")
    for name in ("p.png", "q"):
        hands("picture", "iso", name, "256")
    assert (tmp_path / "p.png").read_bytes()[:4] == (tmp_path / "q.png").read_bytes()[:4] == b"\x89PNG"
