"""The hands from the command line, for a builder. The draft is remembered in NAME.hands.json where you stand.
  python hands.py NAME new                         begin a new model (an earlier NAME.hands.json is kept beside it)
  python hands.py NAME build STEPS.json            send steps: a JSON list, at most 200; prints what was refused and the check
  python hands.py NAME undo N                      take back the last N steps
  python hands.py NAME check                       the check of the whole model
  python hands.py NAME text OUT.ldr                save the model as LDraw text (do it at every stage: a draft lives 24 hours at most)
  python hands.py NAME picture VIEW OUT.png [SIZE] VIEW: iso iso_left iso_back front back left right top; SIZE up to 1024
  python hands.py NAME parts WORDS...              look for parts;   python hands.py NAME about    how every step is written
Busy or broken-off answers are dealt with here: never send steps a second time yourself. If this command was stopped in the
middle, just go on: the next one first takes back what the stopped one left behind.
The connection, one of two: an address in HANDS_URL (the public one stands in the file ADDRESS beside this script; no key), or, when that is
not set, a socket file, hands.sock in the folder you stand in or above it (or HANDS_SOCK), which whoever starts the builder sets up.
Without either: build with the kit. ../../connect.md"""
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from hands_client import Hands, HandsError  # noqa: E402

if len(sys.argv) < 3:
    sys.exit(__doc__)
name, what, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
f = Path(name + ".hands.json"); st = json.loads(f.read_text()) if f.exists() else {}
h = Hands(None, log=name + ".hands.log")
h.draft, h.steps, h.parts = st.get("draft"), st.get("steps", 0), st.get("parts", 0)


def keep(sent):
    f.write_text(json.dumps({"draft": h.draft, "steps": h.steps, "parts": h.parts, "sent": sent}))


try:
    if what in ("build", "undo", "check", "text", "picture") and st.get("sent") and h.draft:
        left = h.steps_now() - h.steps
        if left > 0:
            h.steps += left; h.undo(left)
            print(f"(The command before was stopped in the middle. Its {left} steps were taken back; send them again.)")
        elif left < 0:
            h.steps += left
            print(f"(The command before took {-left} steps back before it was stopped.)")
        keep(False)
    if what == "new":
        if f.exists():
            f.rename(f"{f}.{time.strftime('%Y%m%d-%H%M%S')}")
        print("ready: the first build starts the model")
    elif what == "build":
        steps = json.loads(Path(rest[0]).read_text()); keep(True); print(h.build(steps)); keep(False)
    elif what == "undo":
        keep(True); h.undo(int(rest[0])); keep(False); print(f"the draft has {h.steps} steps")
    elif what == "check":
        print(h.look("check_model", {"draft": h.draft})[1])
    elif what == "text":
        lines = h.text(); Path(rest[0]).write_text(f"0 {name}\n" + "\n".join(lines) + "\n"); print(f"{len(lines)} parts written to {rest[0]}")
    elif what == "picture":
        how, text, pic = h.look("picture", {"draft": h.draft, "view": rest[0], "size": int(rest[2]) if len(rest) > 2 else 1024})
        out = Path(rest[1])
        if pic:
            out = out.with_suffix(".jpg" if pic[:2] == b"\xff\xd8" else ".png")     # a large picture comes as JPEG
            out.write_bytes(pic)
        print(text, f"written to {out}" if pic else "")
    elif what == "parts":
        print(h.look("find_parts", {"query": " ".join(rest)})[1])
    elif what == "about":
        print(h.look("about", {})[1])
    else:
        sys.exit(__doc__)
except HandsError as e:
    sys.exit(f"hands: {e}")
