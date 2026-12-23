"""own_places.py: a few parts whose connectors lie a little off the part's own shape.

Each was found the same way: in 1,646 recorded sets its connectors missed their partner nearly always by the same small amount, and the LDraw shape shows
the hole, peg or handle exactly there, where the partner lies. Most were copied in the data from a newer mould of another height or origin. PLACES says where
the shape has it, in the LDraw file's own frame (LDU, y down). Parts where shape and sets disagree are left as they are.
A place is set, not added to: data that is right already stays the same, and nothing is moved by more than FAR.

LACKS names parts that miss a connector altogether. LDraw makes many a left part as the pure mirror of the right one, so their connectors must be mirrors
too; in these one half has a stud hole, a hip hole or a hand that the other lacks, and the shape, the same in both, has room for it (a stud fits in, walls
grip it). Such a part takes over what the named one has and it lacks itself. Every pair that the LDraw library mirrors was looked at.

FIGURE gives the larger figures (torsos 92241, 92242, 92243 and what goes with them) the joints the data leaves out: shoulder, grip of the hand, neck, hips in
the torso, hips in the legs, soles. The boy's torso 11391 has the same shape file as 92241 and has neck and hips in the data already: a round neck, that is
a bar, and two round holes side by side under the waist. Each place lies on the middle line of a round peg or hole in the LDraw shape, and recorded sets put the other part
just there; the man (92240, 92242, 92246, 92247) is in one set only, which LDraw's own sample figure 92240c01 confirms.
NECKS: what hangs round a neck joins by its loop. In 27 parts (beards 6132, 10052, 15501, the bandana 30133, hoods, shoulder armour) the loop's side is a quarter
turn off: upright, as 26 places in recorded sets have them, none of them held, while 249 places of those with the right side did. It is turned as in the air tanks 3838.
Not done: numbers that are several parts in one (they end in c01, or 92456, 92818 and the like): they have another zero point.
HOLES gives stud holes to parts whose underside the data leaves out, wholly or in part. A place is in the table when studs of two recorded sets or more stand there, or it lies at
the same height as one where they do, AND the shape has a stud hole there: a stud goes in without touching, walls grip it from both sides along one line at least, or at a corner from one side on each of two lines (31 places: 4181, 4182, 6070, 21, 2620, 4238, 2426c01, c02,
u8002a, two of 45677 and of 61068), and its base meets an edge.
SEATS joins what sits in what: glass in its frame, a tyre on its rim, the limbs of the Fabuland figures, a steering wheel on its column. Where the data has a joint of that kind its name is
used; else a pair of our own (OWN), which fits nothing but each other. No own name begins with "hinge": the checks read such a name as a hinge and let its rub pass. Every seat is where recorded sets have it, and there the shape holds the part on the sides the joint does not leave free.
The train window 4033 has two seats for its glass, .5 apart: files use both, and the glass has that much play.
HINGES are the pairs of our own a door or a gate turns on; attach() tries them, and the data's own hinges, before any other joint. Measured on the shapes, 2026-12-23: each is clear
from shut to open, hits something past its stop and beside its place. 7930 has 2 of play in its frame's depth and sets place it at both ends of it, so there are two places. The lift door 6155 has three
dimples in its frame; the one given is where it is clear all the way. The roof window 60806 leans by 41.424 degrees, and its hinges with it. What LDraw's note calls its lower place is the same hinge
with the door upside down.
WRONG: a connector of the data that stands where the shape has nothing; it is taken away. (61345: a slot in front of the frame's middle; its two panes sit left and right.)
COPIED: the data took these connectors from another mould with another zero point.
A joint hides no collision: the check reports an overlap whether or not the two are joined. But it lets pass a pin up to 2.1 LDU into the wall of a pin hole: so the two seats that
are pins in the data (train coupling, tail rotor) have a pair of our own, not a pin_hole, or a part 1.5 beside its place would no longer collide.
robot.py and kit_read.py import this before they read a part; nothing else has to call it."""
import math, re
from functools import cached_property
from bricklayer.geometry.connections import Connector, ConnectorType, JointKind, mark_compatible
from bricklayer.geometry.linalg import Vec3
from bricklayer.geometry.spatial import Position
from bricklayer.ldraw import partdata
from bricklayer.ldraw.partdata import PartRecord

FAR = 3.2  # LDU
X, Y, Z, LONG = 0, 1, 2, "long"  # LONG: half the length of a hole or a bar
MIRROR, SAME = -1, 1
HELMET = {"visor_socket": {Y: 6.5, Z: 0}, "tube": {X: 0, Y: 0, Z: 0}}  # the two dimples for the visor; the head's stud at the zero point
PLACES = {  # part: {connector type: {coordinate: where, or {where the data has it: where it is}}}
    "61409": {"antistud": {Y: 0}},                                        # its flat underside; was 0.73 below it
    "2446": HELMET, "2446p01": HELMET, "2446p50": HELMET, "2446p51": HELMET,
    "30124": HELMET, "88415": HELMET, "4298609": HELMET,                  # their files are 2446 itself
    **{p: {"bar": {X: 13, Y: -9, Z: 0}} for p in ("2528", "2528p30")},    # the hole for the plume; the data has it as in the newer 2528a, 2.25 further out
    "2447": {"visor_peg": {Y: 6.5, Z: 0}},                                # the middle of the visor's round ears
    "4522": {"bar": {Z: 0}, "post": {Z: 0}},                              # the middle of the mallet's handle; was 0.5 beside it
    "6190": {"tube": {Y: 8}},                                             # the end of its tubes; was 2 inside
    "25893": {"bar": {Y: 10}},                                            # the middle of the handle; was 2 above it
    "795": {"hinge_13_in": {Z: 10}},                                      # the middle of the fingers' round ends; was 2 outside
    "79393": {"antistud": {X: {51: 50}, Z: {-51: -50}}},                  # tile 3 x 3, round corner: the stud holes at both ends, 1 beside the grid of its own middle hole and edges
    "4019": {"axle_hole": {X: 0, Y: 0}},                                  # the middle of the gear; was 0.28 beside it
    "4084": {"fixed_4_on": {Z: 0}}, "56904": {"fixed_21_in": {Z: 0}},     # the middle between the two beads of tyre and rim; was 3 and 2 beside it
    "3815c01": {"antistud": {Z: {8.75: 9, -1.25: -1}}},                   # hips with legs in one: the legs' own back and soles, as in 3816
    "3815c02": {"antistud": {Y: {10.75: 11, 20.75: 21}}},
    "10124": {"axle_hole": {X: -10.9, LONG: 10.9}},                       # the hole ends 21.8 deep, as in its mirror 10154; was 1 too deep
    "2851": {"towball_socket": {Y: 0}},                                   # the piston turns round its own zero point; was 0.5 above it
    "60596": {"frame_slot": {Z: 5}},                                      # the slot for the pane; was 1 in front of it
    "4479": {"bar": {X: {1: 0}, Y: {9: 8}}, "post": {X: {1: 0}}, "clip": {Y: {9: 8}}, "open_stud": {Y: {9: 8}}},  # handle and studs, not the dish
}
LACKS = {  # part: (the part that has it, MIRROR or SAME)
    "3504": ("3505", MIRROR), "3505": ("3504", MIRROR),                   # wedge 2 x 5: a stud hole under the wide end, one under the point
    "20460": ("20461", MIRROR), "20460b": ("20461b", MIRROR),             # left leg in two colours: the upper stud hole in the back
    "20460bp00": ("20461bp00", MIRROR), "20460p00": ("20461p00", MIRROR),
    "37365": ("37366", MIRROR),                                           # medium leg, right: the stud hole in the sole
    "3816cpde2": ("3816c", SAME), "3817cpde2": ("3817c", SAME),           # prints of the plain leg, same shape: hip hole, holes in the back, sole
    **{"92244" + p: ("92245", MIRROR) for p in ("", *("p%02d" % n for n in range(1, 16)), "p0a")},  # left arm with its hand: the hand's end is a hollow stud
}

_ARM = lambda s, *hand: [("clip", "11408", hand, (0, 0, 1), 5.5), ("shoulder_peg", "3818", (0, 0, 0), (-s, 0, 0))]  # s: 1 left, -1 right; the hand: the middle of its tube
_TORSO = lambda out, neck, slot: [*(("shoulder_socket", "973", (out * s, 0, 0), (-s, 0, 0)) for s in (-1, 1)), ("bar", "11391", (0, neck, 0), (0, 1, 0)),
                                  *(("clip", "11391", (x, slot, -1), (0, 1, 0)) for x in (-4, 4))]
_HIPS = lambda kind, like, y, z: [(kind, like, (4 * s, y, z), (s, 0, 0)) for s in (-1, 1)]  # the round joint between hips and legs, at both its ends
_HEAD = lambda y: [("clip", "11391", (0, y, 0), (0, 1, 0), 2.8), ("open_stud", "92198", (0, 0, -3), (0, -1, 0))]  # the hole for the neck, from its mouth inward; here and at the hips the middles meet when the parts sit home (slide 0)
FIGURE = {  # parts, prints too: [(connector type, the part whose connector it is like, place, way it points, half its length if other)], in the LDraw file's frame
    "92244": _ARM(1, 15, 27.5, 1.8), "92245": _ARM(-1, -15, 27.5, 1.8), "92246": _ARM(1, 13.5, 30.3, 6.8), "92247": _ARM(-1, -13.5, 30.3, 6.8),
    "92241": _TORSO(11, -11.55, 11.5), "92243": _TORSO(11, -11.55, 11.5), "11391": _TORSO(11, -11.55, 11.5), "92242": _TORSO(12.5, -13, 10),
    "92198": _HEAD(21.65), "92240": _HEAD(23.2),
    "92248": [*(("bar", "11391", (x, -17.9, .2), (0, 1, 0), 2.5) for x in (-4, 4)), *_HIPS("narrow_pin", "3815", 0, 0)],
    **{p: [*_HIPS("narrow_hole", "3817c", -47.4, 2.7), *(("antistud", "11202", (x, 0, 0), (0, -1, 0)) for x in (-10, 10))]
       for p in ("92249", "92250", "92251", "92252", "92253", "11202")},
}

WRONG = {"61345": {("frame_slot", (0, 21.5, -12))}}  # part: {(connector type, where the data has it)}

COPIED = {  # part: {its one connector of a type: where it is}
    "4592c01": {"tube": (0, 8, 0)},                                       # the lever's base, hollow below; copied from a tap
    "3741c01": {"tube": (0, 0, 0), "pin_hole": (0, -5, 0)},               # the foot of the flower stem; copied from 3741ac01, which has another zero point
}

_UP = (0, -1, 0)  # the way a stud points that goes in from below
_AT = lambda y, xs, zs, way=_UP: [((x, y, z), way) for x in xs for z in zs]
HOLES = {  # parts, prints and stickered ones too: [(place, way)], in the LDraw file's frame
    "3479": _AT(48, (-10, 10), (-30, -10)), "4746": _AT(48, (-10, 10), (-30, -10, 10)),                           # tails
    "3829a|3829(c01)?": _AT(8, (-10, 10), (0,)),                                                                  # stand of the steering wheel
    "45677": _AT(16, (-30, 30), (-60,)) + _AT(8, (-10, 10), (-40, -20)), "52031": _AT(16, (-50, 50), (-60,)),     # curved wedges, their front corners
    "47753": _AT(24, (-30, 30), (10, 30)), "61484": _AT(48, (-50, 50), (-80,)), "87615": _AT(24, (-50, 50), (10, 30)), "93591": _AT(24, (-30, -10, 10, 30), (60,)),
    "61068": _AT(0, (-30, -10, 10, 30), (-10,)) + _AT(0, (-30, 30), (10,)), "13547": _AT(24, (0,), (-20,)),       # curved slopes
    "41749": [((-40, 48, -110), _UP), ((-20, 48, -130), _UP)], "41750": [((40, 48, -110), _UP), ((20, 48, -130), _UP)],
    "6564": _AT(24, (-10,), (0,)), "6565": _AT(24, (10,), (0,)), "4509": _AT(24, (-10, 10), (-30, 30)),
    "41769a?": _AT(8, (-10,), (-10, 10)), "41770a?": _AT(8, (10,), (-10, 10)), "43722a?": _AT(8, (-10,), (0,)), "43723a?": _AT(8, (10,), (0,)),  # wings: the slanted side
    "24307": _AT(8, (-10,), (10,)), "24299": _AT(8, (10,), (10,)), "2419": _AT(8, (-30, 30), (-20,)) + _AT(8, (-50, 50), (0,)), "2450": [((0, 8, -20), _UP), ((20, 8, 0), _UP)],
    "26601": _AT(8, (10,), (-10,)), "27263": _AT(8, (0,), (0,)), "27507": [((30, 8, -50), _UP), ((50, 8, -30), _UP)], "48092": [((30, 24, -70), _UP), ((70, 24, -30), _UP)],
    "27261": _AT(16, (-10, 10), (-20,)), "30586": _AT(8, range(-70, 71, 20), (-20,)), "30106": _AT(8, (-10, 10), (-10, 10)),
    "42446": [((0, 0, 0), _UP), ((0, -3, 0), (0, 1, 0))], "15535": [((0, 0, 0), (0, 1, 0))],                      # bracket with a hole right through; the hole in the round tile, from above
    "6070": _AT(40, (-10, 10), (-80,)), "21": _AT(40, (-30, 30), (-20, 0)), "2620": _AT(68, (-30, 30), (-66,)),   # windscreens
    "2418[ab]?": _AT(48, (-50, 50), (-30, 30)) + _AT(48, (-30, 30), (-50,)),
    "3659": _AT(8, (0,), (0,)), "6182": _AT(8, (0,), (0,)), "2582": _AT(8, range(-30, 31, 20), (0,)), "2345": [((0, 144, -20), _UP), ((20, 144, 0), _UP)],  # arches, panels
    "4181(c01)?|4182(c01)?": _AT(120, (0,), (60,)), "4344": _AT(120, (0,), (0,)),                                 # doors: the far end of the lower edge
    "185c0[12]": _AT(8, (-50, 50), (-90,)), "736(c0[12])?": _AT(8, (-50, 50), (-150, -130, 130, 150)), "3228[abc]?": _AT(16, (-150, 150), (0,)), "2671": _AT(24, (-310, 310), (-10, 10)),
    "4761": _AT(8, (-30, 30), (70,)), "4238": _AT(40, (-30, 30), (-50, 50)), "6157": _AT(16, (-10, 10), (-10, 10)), "46413": _AT(48, range(-30, 31, 20), (-130,)),
    "2426c0[12]": _AT(48, range(-30, 31, 20), (-10, 10)), "792(c0[123])?": _AT(24, (-10, 10), (-10, 10)), "2904": _AT(24, (-10, 10), (-50, -30)), "6574": _AT(8, (-10, 10), (0,)),
    "32474": _AT(9, (0,), (0,)), "15301": _AT(0, (0,), (-10, 10)), "20310": _AT(24, (0,), (0,)), "572a": _AT(8, (0,), (0,)),
    "3838": _AT(0, (0,), (0,)), "2524": _AT(0, (0,), (0,)), "30103": _AT(0, (0,), (0,)), "u8002[a-d]": _AT(24, (-10, 10), (-10, 10)),
    "u9100": _AT(37, (0,), (-14, 6)), r"787(c0\d)?|4320(c0\d)?": _AT(0, (-10, 10), range(-50, 51, 20)), r"3890(c0\d)?": _AT(168, range(-50, 51, 20), (-10, 10)),  # Fabuland: leg, roof, wall
    "4223": _AT(48, (-10, 10), (-10, 10)), "4875": _AT(8, range(-30, 31, 20), range(-30, 31, 20)), "2040": _AT(48, (-50, 50), (0,)), "4610(c01)?": _AT(0, (-10, 10), (-20, 0, 20)),
    "4876": _AT(0, range(-30, 31, 20), (0,)) + _AT(-176, range(-30, 31, 20), (360,)),
}

TURN, FAST = JointKind.REVOLUTE, JointKind.FIXED
OWN = {"window_glass": FAST, "door_glass": FAST, "tall_glass": FAST, "plume": FAST, "arm_holder": FAST, "column": TURN, "rivet": TURN, "hose_end": TURN, "reel": TURN, "coupling": TURN, "tail_rotor": TURN, "turntable_ring": TURN,
       "fabuland_hips": TURN, "fabuland_leg": TURN, "fabuland_arm": TURN,
       "door_post": TURN, "gate_post": TURN, "lift_door": TURN}  # our own pairs: NAME_in goes into NAME_on
HINGES = ("door_post", "gate_post", "lift_door")  # those a door or a gate turns on
_X, _XX, _Z, _ZZ = ((1, 0, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, -1)), ((0, 0, 1), (1, 0, 0)), ((0, 0, -1), (-1, 0, 0))  # (way, side)
_Y = ((0, 1, 0), (1, 0, 0)); _YY = ((0, 1, 0), (-1, 0, 0)); _LEAN = (0, math.cos(math.radians(41.424)), -math.sin(math.radians(41.424))); _O = (0, 0, 0)
SEATS = {  # parts, prints and stickered ones too: [(connector type, place, (way, side), half its length)], in the LDraw file's frame
    "4862": [("window_glass_in", _O, _Z, 0)], "2377|60032": [("window_glass_on", _O, _Z, 0)], "4863": [("window_glass_on", (x, 0, 0), _Z, 0) for x in (-20, 20)],
    "4183": [("door_glass_in", _O, _Z, 0)], "4181": [("door_glass_on", _O, _Z, 0)], "4182": [("door_glass_on", (0, 0, 60), _ZZ, 0)],
    "2494": [("tall_glass_in", _O, _Z, 0)], "2493[ab]?": [("tall_glass_on", _O, _Z, 0)], "4033": [("hinge_22_on", (0, 34, -4), _X, 0)], "60594": [("hinge_17_on", (x, 34, 4), _Y, 0) for x in (-32, 32)],
    "3139b?": [("fixed_4_on", _O, w, 0) for w in (_X, _XX)], "3464b?": [("fixed_4_in", _O, w, 0) for w in (_X, _XX)], "4482": [("hinge_8_on", (0, .2, .1), _X, 0)],  # tyres, rim, fork
    "3828": [("column_on", _O, _Y, 0)], "3829a": [("column_in", (0, -26.15, -.12), ((0, .6, -.8), (1, 0, 0)), 0)],
    "755": [("hose_end_on", _O, ((0, -1, 0), (1, 0, 0)), 0)], "752|750": [("hose_end_in", _O, _Y, 0)], "2585": [("reel_in", _O, _X, 0)], "2584": [("reel_on", (0, -6, 0), _X, 0)],
    "313": [("rivet_in", _O, _X, 0)], "(3149[b-e]?|314[de]?|3324[de]?|3148)(?!dc)": [("rivet_on", _O, _X, 0)],  # not 3149a (313 itself), not 3149dc01, 3324dc01 (they hold theirs)
    "4022": [("coupling_on", (0, 29, -30), _Y, 0)], "2920|4023(c0[12])?": [("coupling_in", (0, 13, 0), _Y, 0)], "3480": [("tail_rotor_on", (44, -8, 0), _X, 0)], "3481": [("tail_rotor_in", (44, -8, 0), _X, 0)],
    "60474": [("turntable_ring_in", (0, 4, 0), _Y, 0)], "61485": [("turntable_ring_on", (0, -4, 0), _Y, 0)],  # turntable 4 x 4: the ring on the base clicks into the hole of the round plate, at any turn. Its middle, not the zero point, so that a plate upside down does not hold
    "4592|298": [("hinge_38_on", _O, ((1, 0, 0), (0, 1, 0)), 0)],  # the control stick stands with its zero point on that of its base, as LDraw's own 4592c01 and the recorded sets have it; the data has only the place 2 higher, which stays
    r"7930(c01)?|12": [("door_post_in", (0, 42, 0), _Y, 0)], "3579|11": [("door_post_on", (x, 46, z), w, 0) for x, w in ((-24, _Y), (24, _YY)) for z in (-6, -4, 4, 6)],  # its sides so that the door is shut at angle 0
    "3358|65|3186|370": [("gate_post_in", (0, 22, 0), _Y, 0)], "3359|64|3187|369": [("gate_post_on", (0, 22, 0), _Y, 0)],
    "6155": [("lift_door_in", _O, ((1, 0, 0), (0, 1, 0)), 0)], "6154": [("lift_door_on", (0, 12.25, 7.25), ((-1, 0, 0), (0, 1, 0)), 0)],
    "60598": [("hinge_17_on", (x, 34, -15), _Y, 0) for x in (-32, 32)], "60806": [("hinge_17_on", (x, 31, -30.85), (_LEAN, (1, 0, 0)), 0) for x in (-32, 32)],
    "40241": [("hinge_15_in", (0, 24.01, 0), _Y, 0)],  # not 64390: it is drawn without the slots for the frame's pegs
    "60596": [("frame_slot", (0, 69.74, 5), ((0, 0, 1), (0, -1, 0)), 0)], "61345": [("frame_slot", (x, 21.5, -5), ((0, 0, 1), (0, -1, 0)), 0) for x in (-20, 20)],
    "792": [("arm_holder_in", _O, _Y, 0)], "793": [("arm_holder_on", _O, _Y, 0)],
    "2610": [("neck_loop", _O, (w, (0, 0, w[0])), 0) for w in ((1, 0, 0), (-1, 0, 0))], "522": [("neck_loop", (0, 2, 0), (w, (0, 0, w[0])), 0) for w in ((1, 0, 0), (-1, 0, 0))],
    "87692": [("plume_in", _O, _Y, 0)], "4503": [("plume_on", (.1, -12, 7.05), _Y, 0)],
    "u9102": [("fabuland_hips_on", _O, _X, 0), *(("fabuland_arm_on", (x, -26, 0), _X, 0) for x in (-23, 23))], "u9101": [("fabuland_arm_in", _O, _X, 0)],
    "u9103": [("fabuland_hips_in", _O, _X, 0), *(("fabuland_leg_on", (x, 0, 0), _X, 0) for x in (-10, 10))], "u9100": [("fabuland_leg_in", _O, _X, 0)],
}
_any = lambda table: [(re.compile(r"(%s)([pd]\w+)?" % p), v) for p, v in table.items()]
HOLES_, SEATS_ = _any(HOLES), _any(SEATS)


def _ours():
    """Our own connector types, in the library's list as any other."""
    kinds = partdata.all_connector_types()
    for name, joint in OWN.items():
        if name + "_in" not in kinds:
            a, b = (kinds.setdefault(name + e, ConnectorType(name + e)) for e in ("_in", "_on")); mark_compatible(a, b, joint=joint)


def _new(kind, at, way, side, half=0.):
    f = lambda v: Vec3(*(float(x) + 0. for x in (v[0], v[2], -v[1])))  # LDraw's y points down
    return Connector(partdata.get_connector_type(kind), Position.from_stud_units([v / 20 + 0. for v in (at[0], at[2], -at[1])]), f(way), f(side), half / 20)


def _more(cs, pid):
    """cs, put right where COPIED says so, and what HOLES and SEATS give the part where it has nothing of that type within .4 LDU."""
    if m := next((v for p, v in WRONG.items() if re.fullmatch(p + r"([pd]\w+)?", pid)), None):
        cs = tuple(c for c in cs if not any(c.type.name == k and math.dist([20 * float(getattr(c.position.to_stud_units(), a)) for a in "xyz"], (x, z, -y)) < .1 for k, (x, y, z) in m))
    at = COPIED.get(pid, {}); one = [c.type.name for c in cs]; given = []
    cs = tuple(_new(c.type.name, at[c.type.name], (0, -1, 0) if c.type.name == "tube" else (0, 1, 0), (1, 0, 0), 20 * float(c.length)) if c.type.name in at and one.count(c.type.name) == 1 else c for c in cs)
    for r, holes in HOLES_:
        if r.fullmatch(pid): given += [_new("antistud", p, w, (1, 0, 0) if w[1] else (0, -1, 0)) for p, w in holes]
    for r, seats in SEATS_:
        if r.fullmatch(pid): given += [_new(kind, p, *w, half) for kind, p, w, half in seats]
    same = lambda a, b: a.type is b.type and _apart(a, b) < .4 and sum(float(getattr(a.axis, k)) * float(getattr(b.axis, k)) for k in "xyz") > .9
    return (*cs, *(d for d in given if not any(same(c, d) for c in cs)))


def _given(cs, pid, read):
    """cs, and what FIGURE gives the part, where it has nothing of that type."""
    m = re.fullmatch(r"(%s)(p\w+)?" % "|".join(FIGURE), pid); out = list(cs); f = lambda v: (v[0], v[2], -v[1])
    for kind, like, at, way, *half in FIGURE[m[1]] if m and not re.search(r"c\d\d$", pid) else ():
        if any(c.type.name == kind for c in cs): continue
        c = next(c for c in read(partdata.record(like)) if c.type.name == kind)
        side = (1, 0, 0) if way[1] else (0, 0, 1) if way[2] else (0, 1, 0)    # square to the way it points
        out.append(Connector(c.type, Position.from_stud_units([v / 20 + 0. for v in f(at)]), type(c.axis)(*(float(v) + 0. for v in f(way))), type(c.side)(*map(float, side)), half[0] / 20 if half else c.length))
    return tuple(out)


def _necks(cs):
    """The side of each neck loop square to the neck, as a torso's bracket has it."""
    return tuple(Connector(c.type, c.position, c.axis, type(c.side)(0.0, float(c.axis.x), 0.0), c.length) if c.type.name == "neck_loop" and abs(float(c.axis.x)) > .999 and abs(float(c.side.z)) > .999 else c for c in cs)


def _seen(c, way):
    """The connector as it stands in the other half. A side has no left and right of its own: it keeps its way along x, as the data has it."""
    p, a, s = c.position.to_stud_units(), c.axis, c.side; v = lambda q, m: [float(q.x) * m, float(q.y), float(q.z)]
    return c if way == SAME else Connector(c.type, Position.from_stud_units(v(p, -1)), type(a)(*v(a, -1)), type(s)(float(s.x), -float(s.y), -float(s.z)), c.length)


def _apart(a, b):
    return 20 * math.dist(*(tuple(float(getattr(c.position.to_stud_units(), k)) for k in "xyz") for c in (a, b)))


def _filled(cs, others, way):
    """cs, and what the other part has at a place where cs has nothing of that type within 1 LDU."""
    return (*cs, *(d for d in (_seen(c, way) for c in others) if not any(c.type.name == d.type.name and _apart(c, d) < 1 for c in cs)))


def _placed(c, where):
    p = c.position.to_stud_units(); old = [20 * float(p.x), -20 * float(p.z), 20 * float(p.y)]; new = list(old)  # LDraw's y points down
    long = where.get(LONG, 20 * float(c.length))
    for k, v in where.items():
        if k == LONG: continue
        new[k] = next((b for a, b in v.items() if abs(a - old[k]) < .01), old[k]) if isinstance(v, dict) else v
    if not .001 < math.dist(old, new) + abs(long - 20 * float(c.length)) <= FAR:
        return c
    return Connector(c.type, Position.from_stud_units([new[0] / 20, new[2] / 20, -new[1] / 20]), c.axis, c.side, long / 20)


def _mend():
    old = PartRecord.__dict__["_connectors_raw_frame"]
    if getattr(old, "own_places", False):
        return

    def connectors(self):
        cs, at = old.func(self), PLACES.get(self.part_id)
        if self.part_id in LACKS:
            other, way = LACKS[self.part_id]; cs = _filled(cs, old.func(partdata.record(other)), way)
        cs = _more(_necks(_given(cs, self.part_id, old.func)), self.part_id)
        return tuple(_placed(c, at[c.type.name]) if c.type.name in at else c for c in cs) if at else cs
    new = cached_property(connectors); new.own_places = new.to_the_tip = True
    new.__set_name__(PartRecord, "_connectors_raw_frame"); PartRecord._connectors_raw_frame = new


import axle_tips  # first: it looks at the connectors as the data has them
_ours(); _mend()
