"""Words people use for a part that the parts library calls something else. Only those that builders were seen to miss.

Each line: (all these words are in the search, these are left out, these are put in). The search runs both ways and the answer says so."""

EQUAL_WORDS = [
    ({"slope", "30"}, {"30"}, ["31"]),                      # the 30 degree slopes 54200 and 85984 are "Slope Brick 31" in the library
    ({"slope", "31"}, {"31"}, ["30"]),
    ({"wedge", "plate"}, {"wedge", "plate"}, ["wing"]),     # 41769, 43722a, 50304 ...: "Wing 2 x 4 Right"
    ({"railing"}, {"railing"}, ["fence"]),                  # 3633, 3185, 30055 ...: "Fence Lattice 1 x 4 x 1"
    ({"railing"}, {"railing"}, ["4", "vertical", "bars"]),  # 98284, 65738: "Plate 2 x 2 Round with Hole and 4 Vertical Bars"
    ({"macaroni"}, {"macaroni"}, ["corner", "round"]),      # 27925, 85080 ...: "Tile 2 x 2 Corner Round"
]


def _one(word):
    word = word.lower().rstrip("°")
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _in_a_size(words, k):
    """Whether the number at k belongs to a size: 1 x 30."""
    return any(0 <= n < len(words) and words[n].lower() == "x" for n in (k - 1, k + 1))


def equals(words: list[str]) -> list[list[str]]:
    """The same search in the library's own words; nothing when there is no other way to say it."""
    plain = [None if w.isdigit() and _in_a_size(words, k) else _one(w) for k, w in enumerate(words)]
    out = []
    for want, gone, new in EQUAL_WORDS:
        if want <= set(plain):
            at = next(k for k, p in enumerate(plain) if p in gone)
            out.append([*words[:at], *new, *(w for w, p in zip(words[at:], plain[at:]) if p not in gone)])
    return out
