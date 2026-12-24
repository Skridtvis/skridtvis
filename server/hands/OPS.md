# OPS: the hands, as JSON

A call sends a list of ops. Each op is one call of the kit's Python robot (`kit/robot.py`, `kit/slicekit.py`), with the
same name and the same argument names. There is no plot: no ground plate and no bounds. The first part starts the
model, anywhere.

```json
{ "draft": "d_3f...", "undo": 0,
  "ops": [ { "op": "attach", "part": "3001", "colour": "red", "on": "core", "near": [0, 0, 4.75],
             "aim": { "up": [0, 0, 1] }, "name": "top" } ] }
```

Answer (`hands.build`):

```json
{ "ok": true, "draft": "d_3f...", "ops": 12, "undone": 0, "parts": 14, "ldr": "1 4 0 -24 0 1 0 0 ...\n",
  "results": [ { "i": 0, "ok": true, "names": ["top"] } ],
  "log": [ "top: antistud on core's stud (revolute, angle 0), off target by 0.00" ], "ms": 8.1 }
```

## Drafts, undo, refusals

- Without `draft` a new draft starts; its id comes back. With `draft`, send only the NEW ops: the parts already placed
  stay where they are, and nothing is searched again.
- `undo: n` takes back the last n ops before the new ones run. Only ops that were carried out count. An undone `remove`
  puts its part back.
- A refused op does not stop the run. It gets `"ok": false` and an `error` that says why, places nothing, uses up no
  automatic name, is not kept in the draft, and does not count for `undo`. An op that places several parts is done whole
  or not at all.
- Two calls on one draft at the same time: in one server process the second waits; from two processes one is kept, and
  the other is told that nothing of it was kept.
- A draft is kept for up to 24 hours after its last change (a setting). It goes sooner when the store is full, oldest first,
  or when the store itself goes.
- The searching ops take no place that the check calls an overlap; the whole model is still the check's to judge. `ldr` is
  what it takes. `base`, `put`, `turn` and `pose` check nothing at all.

Limits (settings, `hands.Limits`): 200 ops and 60 seconds of work in a call, 6,000 ops and 3,000 parts in a draft,
400,000 poses in one search. When the seconds are spent, the op at work and those after it are refused; all before it
is kept. One op may search for 10 seconds (`op_seconds`); past that it is refused and the ops after it still run. Such an op
needs a smaller search, not another try.

A picture or a check of a whole model sent as text is one call, so a shape can be tried that way before it is built as a draft.

## Coordinates

- **x and y in studs, h in PLATES** (3 plates = 1 brick, 1 plate = 0.4 stud).
- In LDraw units: LDraw x = 20 x, LDraw z = 20 y, LDraw y = -8 h (LDraw y points down).
- -y is the front of the model, +h is up. Left and right are as seen by someone looking at its front: -x is left, +x is right,
  in every op, for a part's own sides too (at `rot` 0).
- Directions (for `aim`, `must`, `up`, `front`) are vectors [x, y, up], any angle and any length. When you turn a
  direction into an offset for `near`, multiply its up part by 2.5.
- A part's box includes its studs: a stud is about 0.5 plate high.

## Names

Every placed part has a name. Give one with `"name"`, or the robot makes one like `p3_3001` (see `results[i].names`).
Later ops refer to parts by name in `on`. A name must be free, at most 64 characters, and must not begin with `_`.

## Colours

A colour name (`"red"`, `"white"`, `"black"`, `"tan"`, `"dark_tan"`, `"reddish_brown"`, `"light_bluish_gray"`,
`"dark_bluish_gray"`, `"flat_silver"`, `"pearl_gold"` and the other BrickWright names, upper or lower case) or an LDraw
colour number (`4` red, `40` trans black). Default: `light_bluish_gray` (`standoff`: `white`).

## Placing on the grid, unchecked

### `put`: an upright part

```json
{ "op": "put", "part": "3001", "at": [x, y, h], ["colour": "red"], ["rot": 0], ["name": "b"] }
```

`at` is the corner with the smallest x and y of the grid cells its studs stand in, and the underside; a wider part reaches past it. A part whose shape hangs lower than its studs and stud holes, as 32803 does, goes below h, and the answer says how far. `rot` is quarter turns.
Half studs are allowed (over jumpers).

### `turn`: a part on its side or upside down

```json
{ "op": "turn", "part": "3068b", "up": "front", "front": "up", "at": [4, -0.4, 2], ["colour": "white"], ["name": "t"] }
```

`up` and `front` say where the part's own up and its own front point: `"up"`, `"down"`, `"front"` (to the viewer),
`"back"`, `"left"`, `"right"`, or a direction. `at` is the smallest x, y and h of its body box after turning, studs
not counted. A tile with `"up": "front"` at y lies with its back at y + 0.4 and its face at y.

### `pose`: a part at any angle

```json
{ "op": "pose", "part": "3023b", "up": [1, 0, 1], "front": "front", "centre": [3, 3, 9.5], ["colour": 4], ["name": "d"] }
```

`centre` is where the centre of its body box (studs not counted) goes. It must still mate with something: the check says.

### `base`

```json
{ "op": "base", "part": "3001", ["at": [x, y, h]], ["colour": "red"], ["rot": 0], ["name": "b"] }
```

As `put`, on whole studs and plates only, `at` defaults to [0, 0, 0].

## Placing on a connector

### `attach`: THE tool (pose-first placing)

```json
{ "op": "attach", "part": "3001", "colour": "red", "on": "core",
  "near": [x, y, h], "aim": { "up": [0, 0, 1], "front": [0, -1, 0] },
  ["src": ["antistud"]], ["host_types": ["stud"]], ["must": { "up": [0, 0, 1] }], ["must_deg": 20],
  ["step": 90], ["slides": [0, 0.5]], ["flips": [false, true]], ["swings": [-20, 0, 20]],
  ["radius": 3.0], ["w_aim": 2.0], ["tries": 60], ["max_err": 1.0], ["src_pick": 0], ["name": "top"] }
```

Say WHAT part, about WHERE its centre should end up (`near`), and which way its own sides should point (`aim`). The
robot tries every free connector of the host (`on`: a name, a list of names, or leave it out for any placed part)
against every connector of the new part, at every angle, flip and slide the joint allows, and places the best pose that
collides with nothing. A part only ever sits on a real connector.

- `near` is the centre of the part's box, studs included. For a part standing on a surface at height h: `near` h = h +
  half the box height. A 2 x 4 brick (box h 3.5) standing at h 0: h = 1.75.
- `aim` keys are the part's OWN sides: `up`, `down`, `front`, `back`, `left`, `right`. Studs are on a part's `up` side.
  `aim` is a wish; `must` is hard (only poses within `must_deg`).
- `src` / `host_types`: connector kinds on the new part / on the host: `stud`, `open_stud`, `antistud`, `tube`, `clip`,
  `bar`, `post`, `axle`, `axle_hole`, `pin`, `pin_hole`, `towball`, `towball_socket`, hinge kinds. On top of studs:
  `"src": ["antistud"], "host_types": ["stud"]`. A clip on a bar: `"src": ["clip"], "host_types": ["bar"]`.
- `step`: degrees between the angles tried (1 to 360; 90 on studs, 15 on other turning joints, 45 on balls by default).
  `slides`: places along a bar, axle or pin, in studs. `swings`: for a ball, the tilts tried about both axes, in degrees.
- `radius`: only host connectors within this many studs of `near` are tried (default 3; raise it for long parts).
- `tries`: how many of the best poses are tested for collision (at most 900). `w_aim`: studs of distance one wrong
  direction is worth. `max_err`: refuse when nothing is nearer than this.
- `src_pick`: the number (or numbers) of the new part's connector, as `hands.listed(part)` lists them, from 0.
- The hinge first: when the new part and the host both have a hinge, attach puts the part on it, and a pane into its frame,
  unless you name another joint (`src`, `host_types`, `src_pick`, `slides`, `swings`) or another place fits `near` and `aim`
  better by more than 0.35.
- An overlap counts as a joint only when the check allows it too. When the place first in line fails that, attach slides the
  part along the joint in steps of 0.05 stud (1 LDU), unless `slides` is given, looks at up to 900 places whatever `tries`
  says, and takes the first that fits; the log line then ends "moved, because ...". When none fits it refuses and says
  what to try.
- The log line says "off target by E": under 0.5 is a hit, over 1.5 means that host cannot give that pose: pick
  another host, or use `reach`.

### `attach_pair`: left and right, mirrored

```json
{ "op": "attach_pair", "part": "3001", "colour": "red", "on": "core",
  "near": [x, y, h], "aim": { "up": [0, 0, 1] }, ["axis_x": 0.0], ["mirror_part": "id"], ["name": "arm"] }
```

`on` is one host for both, or `["left_host", "right_host"]` in this order, left being the smaller x (for `attach` a list means "any of
these"; not here). `near` is for the left one. Places the left part as `attach` would, then the right one
as the mirror of the pose the left one really got, across the plane x = `axis_x`. Names `<name>_L` and `<name>_R`.
Takes any `attach` option except `swings` and `src_pick`.

### `stack`: upright on top of a part

```json
{ "op": "stack", "part": "3001", "colour": "blue", "on": "core", ["dx": 0], ["dy": 0], ["dh": 0],
  ["rot": 0], ["center": false], ["name": "top"] }
```

Offsets in whole studs (dh in plates) from `on`'s corner (or centre with `"center": true`). Refuses a collision or a
part that touches no connector.

### `standoff`: small round plates on one stud

```json
{ "op": "standoff", "on": "core", "near": [x, y, h], ["n": 1], ["colour": "white"], ["part": "6141"],
  ["radius": 3.0], ["name": "s"] }
```

`n` round 1 x 1 plates (at most 12) stacked on the stud nearest `near`; what goes on top clears the neighbouring studs
and can turn freely. Returns the names from the bottom up; `name` is the last plate's.

### `reach`: through one joint part the robot picks

```json
{ "op": "reach", "part": "3069b", "colour": "tan", "on": "core", "near": [x, y, h], "aim": { "up": [1, 0, 0] },
  "via": ["4081b", ["61252", "black"], "15712"], ["via_colour": "black"], ["n_first": 25], ["radius": 3.5],
  ["src": ["antistud"]], ["host_types": ["stud"]], ["step": 15], ["slides": [0]],
  ["via_src": ["clip"]], ["via_step": 15], ["name": "lamp"] }
```

Like `attach`, through ONE extra joint part chosen from `via` (at most 12). `host_types`, `via_src` and `via_step` are
for the joint part on the host; `src` and `step` for the part on the joint. Returns two names: the joint part and the part.

### `chain`: several parts, each on the one before

```json
{ "op": "chain", "parts": [["4085c", "black"], ["15712", "black"], ["87994", "black"]],
  "on": "core", "near": [x, y, h], "aim": { "up": [0, 0, 1] }, ["must": { "up": [0, 0, 1] }], ["beam": 24], ["per": 60],
  ["radius": 4.0], ["step": 15], ["slides": [0]], ["name": "antenna"] }
```

The LAST part should land at `near` / `aim`; the others are joints the robot turns and slides as it likes. Beam search:
it may miss. `name` names the last part. At most 12 parts; `beam` at most 48, `per` at most 120.

### `remove`

```json
{ "op": "remove", "name": "p3_3001" }
```

Takes a placed part off. What stood on it stays where it is.

## A complete small example

```json
{ "ops": [
  { "op": "put", "part": "3001", "colour": "red", "at": [0, 0, 0], "name": "core" },
  { "op": "stack", "part": "3001", "colour": "white", "on": "core", "rot": 1, "center": true, "name": "cross" },
  { "op": "attach", "part": "3062b", "colour": "yellow", "on": "cross", "near": [1.5, 0.5, 7.75], "name": "lamp" },
  { "op": "turn", "part": "3024", "colour": "green", "up": "down", "front": "front", "at": [3, 0, -1], "name": "foot" }
] }
```

## Good to know

- There is no part called `ground`. `standoff` returns all its plates.
- Arguments are checked by type and range before anything is placed.
- A refused `reach`, `standoff` or `chain` leaves nothing behind, and a place the check calls an overlap is never taken.
- Automatic names do not move when an op is refused.
