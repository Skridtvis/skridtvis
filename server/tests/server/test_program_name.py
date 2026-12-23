"""The kit's client says its own name, and says it plainly when somebody in front of the building tools turns it away. A stand-in refuses the name
Python gives itself, as Cloudflare does: 403, plain text, before the building tools hear of the call."""
import http.server
import json
import re
import shutil
import subprocess
import sys
import threading

import pytest

from kit_path import KIT
from test_programs import FINE, kits_client


@pytest.fixture
def front():
    """(address, names it was called by, settings); settings["refuse"]: which names are turned away."""
    names, settings = [], {"refuse": "Python-urllib", "code": 403, "body": b"error code: 1010"}

    class Front(http.server.BaseHTTPRequestHandler):
        log_message = lambda *a: None  # noqa: E731

        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            names.append(self.headers.get("user-agent", ""))
            no = names[-1].startswith(settings["refuse"])
            data = settings["body"] if no else json.dumps({"jsonrpc": "2.0", "id": 1, **FINE[1]}).encode()
            self.send_response(settings["code"] if no else 200)
            self.send_header("content-type", "text/plain" if no else "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Front)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_address[1]}/mcp", names, settings
    web.shutdown()
    web.server_close()


def test_the_stand_in_refuses_pythons_own_name(front):
    import urllib.error
    import urllib.request
    with pytest.raises(urllib.error.HTTPError, match="403"):
        urllib.request.urlopen(urllib.request.Request(front[0], b"{}"))


def test_the_client_says_its_name_and_gets_in(front):
    url, names, _ = front
    assert kits_client().Hands(url).look("about", {})[:2] == ("ok", "fine")
    assert len(names) == 1 and re.fullmatch(r"build-with-bricks(/[0-9A-Za-z.-]+)?", names[0])


def test_turned_away_in_front_of_the_tools_is_said_plainly_and_once(front):
    url, names, settings = front
    settings["refuse"] = "build-with-bricks"
    m = kits_client()
    with pytest.raises(m.HandsError, match="turned this call away before it reached the building tools") as e:
        m.Hands(url).look("about", {})
    assert len(names) == 1 and "1010" not in str(e.value)


def test_a_no_of_the_service_itself_keeps_its_own_words(front):
    url, _, settings = front
    settings.update(refuse="build-with-bricks", body=json.dumps({"error": {"code": -32000, "message": "This door is closed."}}).encode())
    assert kits_client().Hands(url).raw("about", {})[:2] == ("said", "This door is closed.")


@pytest.mark.parametrize("version_at", ["", "../.."])
def test_the_version_is_found_in_the_file_for_apps_and_in_the_repository(front, tmp_path, version_at):
    skill = tmp_path / "skills" / "build-with-bricks"
    (skill / "kit").mkdir(parents=True)
    shutil.copytree(KIT / "hands", skill / "kit" / "hands", ignore=shutil.ignore_patterns("__pycache__"))
    (skill / version_at / "VERSION").write_text("9.8.7\n")
    code = f"import hands_client; hands_client.over_http({front[0]!r}, 'about', {{}})"
    subprocess.run([sys.executable, "-c", code], cwd=skill / "kit" / "hands", check=True)
    assert front[1] == ["build-with-bricks/9.8.7"]


def test_without_a_sound_version_the_bare_name_goes_out(front, tmp_path):
    skill = tmp_path / "skills" / "build-with-bricks"
    (skill / "kit").mkdir(parents=True)
    shutil.copytree(KIT / "hands", skill / "kit" / "hands", ignore=shutil.ignore_patterns("__pycache__"))
    (skill / "VERSION").write_text("1.0\r\nX-Other: yes")
    code = f"import hands_client; hands_client.over_http({front[0]!r}, 'about', {{}})"
    subprocess.run([sys.executable, "-c", code], cwd=skill / "kit" / "hands", check=True)
    assert front[1] == ["build-with-bricks"]
