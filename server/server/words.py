"""The words the server says about itself. They describe what it does; they do not tell the assistant how to behave."""

NAME = "building-and-check"
TITLE = "Building and checking with bricks"
VERSION = "0.1.0"

INSTRUCTIONS = """Builds models from LEGO parts step by step, checks whether the parts fit and hold together, and draws pictures of them.

`build` places parts and keeps the model as a draft, so each call sends only what is new. Send a known run of parts together in one call; split only where the next step needs an answer. `check_model` checks any model written as LDraw text. `picture` draws a model. `find_parts` searches the parts. `about` explains the coordinates and every building step with examples.

The check looks at overlaps and connections only. Strength and tipping are not checked."""

DRAFT_UNKNOWN = ("This draft is unknown, ran out, or is no longer kept. Send the whole list of ops again without a draft, "
                 "or check the id.")
NOT_READ = ("The place where drafts are kept does not answer at the moment. Nothing was done, and the draft was not changed. "
            "Try again in a minute.")
NOT_STARTED = ("The place where drafts are kept does not answer at the moment, so this model could not be kept and has no draft. "
               "Send the same call again in a minute.")
NO_ROOM = ("There is no room for new drafts at the moment, so no new model can be started. Drafts that exist can be gone on with, and a "
           "model can be checked or drawn as LDraw text. Try again in an hour.")
PERHAPS_KEPT = ("The place where drafts are kept broke off while this call's steps were being saved, so it is not certain whether "
                "they were kept. Before sending them again, look at the draft: build with the draft's id and no ops says how many "
                "parts and steps it has.")

ABOUT = """# Building and checking with bricks

A model is a list of parts. `build` places them one after the other (each step is an "op"), keeps the model as a draft and says whether it fits. The draft's id, d_ and 32 characters, stands for the model in later calls; whoever has the id can read and change the draft. It can be opened for up to %(hours)g hours after its last change, but when the server needs the room, drafts not changed for %(safe)g hours may go sooner. Keep the model text of anything you want to have for longer ("text": true in `build`).

## What the check says
- Overlaps: two parts in the same place. Parts may meet at studs, pins, clips and other joints.
- Possible overlaps: two parts run into each other by 0.4 mm at most. That may be real or only rounding in the file, so it is a warning, not a failure. A model with nothing worse is called doubtful.
- Groups: parts that are joined. A finished model is one group; while a model is being built, several are normal. Plain bricks that only touch do not hold each other, and a group that touches nothing is loose: not passed.
- No joint known: the part data does not know every joint. When groups touch through parts with no known joint between them (the halves of a rock, rails laid end to end, a lid on its box), the model is called doubtful: they may still hold.
- Parts it does not know are left out and named.
- A model that a person brings: `check_model` with "brought": true. Small overlaps are then places to look at, and only bad ones fail: deeper than 1 mm, more than a fifth of the smaller part, or the same part twice in one place. Loose parts are listed and do not fail it. Where the answer asks "Nothing holds this. Is it meant to lie loose?", ask the person. Never for a model you built.
Strength and tipping are not checked, and colours are not either: a model that passes can still be weak or fall over. It also does not say whether a model looks right; a picture does.

## Coordinates
- x and y in STUDS, h in PLATES upwards. 1 brick is 3 plates high. 1 stud is as long as 2.5 plates are high.
- -y is the front of the model. Left and right are always as seen by someone looking at its front: -x is left, +x is right. The same holds for a part's own sides, as it lies at rot 0.
- A direction is [x, y, up], for example [0, 0, 1] up, [0, -1, 0] to the front.
- There is no ground plate and no edge. The first part starts the model, anywhere.
- A part stands at h = the top of what is under it: on a brick at h 0 the next one is at h 3, on a plate at h 1.

## Ops that place a part on the grid
They place the part exactly there and look at nothing; the check that follows reports overlaps and loose parts.

put: upright. `at` is the corner with the smallest x and y of the grid cells its studs stand in, and the underside; a wider part reaches past it. A part whose shape hangs lower than its studs and stud holes, as 32803 does, goes below h, and the answer says how far. `rot` is quarter turns.
{"op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0], "rot": 0, "name": "core"}

turn: on its side or upside down. `up` and `front` say where the part's own top and front point: up, down, front, back, left, right, or a direction. `at` is the smallest x, y and h of its body, studs not counted.
{"op": "put", "part": "87087", "colour": "blue", "at": [3, 0, 3], "name": "cube"}
{"op": "turn", "part": "3024", "colour": "green", "up": "front", "front": "up", "at": [3, -0.4, 3.5], "name": "badge"}
(87087 is a 1 x 1 brick with a stud on its front; the plate sits on that stud, its top to the front.)

pose: at any angle. `centre` is the middle of its body, studs not counted.
{"op": "pose", "part": "3005", "colour": "blue", "up": [0, 0, 1], "front": [0, -1, 0], "centre": [0.5, 0.5, 4.5], "name": "post"}

## Ops that find a real connection
They place the part only where it connects and hits nothing, by the same rule as the check, and are refused otherwise. When the place first in line would be an overlap, the next one that fits is taken, and the answer says so.

stack: upright on top of the part `on`. dx and dy are studs from its corner, or from its centre with "center": true. dh is extra plates.
{"op": "stack", "part": "3005", "colour": "white", "on": "cube", "dx": 0, "dy": 0, "name": "block"}

attach: the general one. `near` is where the middle of the part's box should be, studs included: a brick standing at h 3 has its middle near h 4.75. `aim` says where the part's own sides should point. `on` is a part's name, a list of names, or left out for any part.
{"op": "attach", "part": "3062b", "colour": "yellow", "on": "block", "near": [3.5, 0.5, 10.75], "aim": {"up": [0, 0, 1]}, "name": "lamp"}
More options: "must" like aim, but binding, within "must_deg" degrees; "src" and "host_types", the kinds of joint on the new part and on the host (stud, open_stud, antistud, tube, clip, bar, pin, pin_hole, axle, axle_hole, towball, towball_socket and others, as find_parts lists them); "radius", how far from `near` to look, in studs (3); "step", degrees between the angles tried; "slides", places along a bar, pin or axle, in studs; "max_err", refuse when nothing is nearer than this. "Off target" in the answer is the distance in studs from what was asked: up to 0.5 is a hit and is not mentioned, over 1.5 usually means that this host cannot give that place.
A door, gate or shutter goes on its hinge, and a pane into its frame, unless you name another joint or `near` and `aim` clearly fit another place better.

attach_pair: the same part left and right, mirrored across x = `axis_x`. The names get _L (left, the smaller x) and _R. `near` is for the left one. `on` is one host for both, or [left host, right host]; here a list does not mean "any of these".
{"op": "attach_pair", "part": "3024", "colour": "black", "on": "core", "near": [1.5, 1.5, 3.75], "axis_x": 2, "aim": {"up": [0, 0, 1]}, "name": "eye"}

standoff: `n` small round plates on the stud nearest to `near`, so that what goes on top can turn freely.
{"op": "standoff", "on": "core", "near": [1.5, 0.5, 3.5], "n": 2, "colour": "white", "name": "spacer"}

reach: one part, joined through one small part that the server picks from `via`.
{"op": "reach", "part": "3069b", "colour": "tan", "on": "spacer", "near": [2.5, -0.1, 7], "aim": {"up": [0, -1, 0]}, "via": ["4081b", "61252", "15712"], "name": "sign"}

chain: several parts, each on the one before; the last one should end up at `near`. It may miss.
{"op": "chain", "parts": [["3062b", "red"], ["3062b", "white"]], "on": "lamp", "near": [3.5, 0.5, 16.75], "aim": {"up": [0, 0, 1]}, "name": "tip"}

remove: takes a part off. What stood on it stays where it is.
{"op": "remove", "name": "tip"}

## How many ops to send at once
When the next parts are already known, send them together in one `build` call, up to the limit below. Each call checks the whole model again. Split only where the next step depends on an answer: a refused op, the check's result, or a picture. A picture or a check of a whole model sent as text is one call, so a shape can be tried that way before it is built as a draft.

## Names, colours, limits
- A part gets the `name` given, or one like p3_3001. Later ops use it in `on`.
- Colours are names (red, white, black, tan, dark_tan, reddish_brown, light_bluish_gray, dark_bluish_gray, yellow, orange, green, blue, dark_red, dark_green, dark_blue, lime, trans_clear and more) or LDraw colour numbers. Without one a part is light_bluish_gray.
- A refused op places nothing, is not kept, and the ops after it still run. One op may search for %(op_seconds)g seconds; a longer one is refused and has to be made smaller. `undo` takes back the last ops that were carried out.
- At most %(ops_per_call)d ops in a call, %(draft_parts)d parts and %(draft_ops)d ops in a draft, %(model_parts)d parts in a model sent as text, %(picture_parts)d parts of %(picture_kinds)d different kinds in a picture. A picture with many parts that were never drawn before may have to be asked for twice.

## Model text (LDraw)
One line per part: 1 colour x y z a b c d e f g h i part.dat. In its units a stud is 20 long and a plate 8 high, and y points DOWN: LDraw x = 20 x, LDraw z = 20 y, LDraw y = -8 h. The nine numbers are the turn (1 0 0 0 1 0 0 0 1 is none). Saved as a file ending in .ldr, it opens in LDraw programs and in BrickLink Studio.

## What is kept
A draft: its parts, their places and colours, and the names given to them. It can be opened for the time said above, and is deleted after that, at our public address at the latest some days later. A model sent as text is not kept. The log has the tool, the time, the size and the outcome of each call, not who called or what was built; after a fault an error message may repeat a few words of the call. At our public address these lines are kept for 30 days, and Cloudflare, which carries the calls, sees the internet address they come from; it is not passed on to the server. No tool takes a photograph. Put nothing private into a name or a model.

## Sources
Parts and their shapes: LDraw.org Parts Library, CC BY 4.0 (older parts also CC BY 2.0), library.ldraw.org. Joints and placing: BrickWright, MIT, with part data under CC BY 2.0 and CC BY 4.0, github.com/AvaLovelace1/brickwright; the joints come from BrickNet, MIT, github.com/kulits/BrickNet. In how many sets a part appears: Rebrickable, rebrickable.com. All used with changes. LEGO is a trademark of the LEGO Group, which does not sponsor, authorize or endorse this service."""
