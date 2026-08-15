# What the pet earns as it levels up.
#
# A level was only ever a number and a firework. Each one now unlocks
# something the pet wears from then on, so the thing on your desk visibly
# changes as it feeds — which is the point of a level.
#
# Rewards go in slots. The highest one unlocked in a slot is the one worn,
# so the pet accumulates a look rather than a pile: a crown replaces the
# beanie, but the bow tie and the glasses stay.
#
# No hardware imports — the level page on the Mac reads the same ladder.

BACK, HEAD, FACE, NECK, COAT, BADGE = (
    "back", "head", "face", "neck", "coat", "badge")
# The companion has its own slots: which stage it's at, what it wears, its
# colour, and whether it has learned to hop.
PET, PETKIT, PETCOAT, PETTRICK = "pet", "petkit", "petcoat", "pettrick"

# (level, key, slot, name, one line about it)
LADDER = (
    (1, "sprout", HEAD, "SPROUT", "A shoot, for a growing thing"),
    (2, "bowtie", NECK, "BOW TIE", "Formal wear for formal approvals"),
    (3, "glasses", FACE, "GLASSES", "For reading the small print"),
    (4, "beanie", HEAD, "BEANIE", "It gets cold on the desk"),
    (5, "mint", COAT, "MINT COAT", "A whole new colourway"),
    (6, "scarf", NECK, "SCARF", "Long sessions, warm neck"),
    (7, "shades", FACE, "SHADES", "Nothing fazes it now"),
    (8, "cans", HEAD, "HEADPHONES", "Deep work only"),
    (9, "party", HEAD, "PARTY HAT", "Nine levels is worth a party"),
    (10, "violet", COAT, "VIOLET COAT", "Rare plumage"),
    (11, "cape", BACK, "CAPE", "Approvals answered heroically"),
    (12, "crown", HEAD, "CROWN", "Monarch of the desk"),
    # From here the pet stops collecting hats and starts raising something.
    (13, "egg", PET, "AN EGG", "Something turned up beside it"),
    (14, "badge", BADGE, "STAR BADGE", "For services to the terminal"),
    (15, "hatch", PET, "IT HATCHED", "You have a mini pet"),
    (16, "goggles", FACE, "GOGGLES", "Strapped on, for serious work"),
    (17, "petbobble", PETKIT, "MINI BOBBLE", "A hat for the little one"),
    (18, "gold", COAT, "GOLD COAT", "Absurd. Wonderful"),
    (19, "grown", PET, "MINI GREW UP", "Eyes open, antenna out"),
    (20, "wings", BACK, "WINGS", "Better than a cape"),
    (21, "petmint", PETCOAT, "MINI IN MINT", "It picked its own colour"),
    (22, "halo", HEAD, "HALO", "Possibly unearned"),
    (23, "pethop", PETTRICK, "MINI HOPS", "It will not sit still now"),
    (24, "petcrown", PETKIT, "MINI CROWN", "A dynasty, then"),
)

MAX_LEVEL = LADDER[-1][0]


def unlocked(level):
    """Every reward earned at or below this level, lowest first."""
    return tuple(r for r in LADDER if r[0] <= level)


def worn(level):
    """slot -> key for what the pet is actually wearing: the highest
    unlocked reward in each slot."""
    out = {}
    for lvl, key, slot, _name, _blurb in LADDER:
        if lvl <= level:
            out[slot] = key
    return out


def next_reward(level):
    """The next thing to earn, or None once the ladder is finished."""
    for reward in LADDER:
        if reward[0] > level:
            return reward
    return None


def at(level):
    """The reward granted by reaching exactly this level, if any."""
    for reward in LADDER:
        if reward[0] == level:
            return reward
    return None
