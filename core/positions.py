"""Which positions a hero is played on, guessed from the lanes of public matches."""

from core.hero_notes import support_share

POSITIONS = {1: "Carry", 2: "Mid", 3: "Offlane", 4: "Pos 4", 5: "Pos 5"}
ROLES = {"carry": (1,), "mid": (2,), "offlane": (3,), "support": (4, 5)}
ROLE_NAMES = {"carry": "carry", "1": "carry", "mid": "mid", "2": "mid", "offlane": "offlane", "off": "offlane",
              "3": "offlane", "support": "support", "sup": "support", "4": "support", "5": "support"}
MIN_LANE_GAMES = 100
ROLE_SHARE = 0.2  # a position the hero has in at least 20% of games

def lane_shares(hero):
    """Part of games on safe, mid and off lane. None if there is too little data."""
    lanes = hero.lanes or {}
    total = lanes.get("safe", 0) + lanes.get("mid", 0) + lanes.get("off", 0)
    if total < MIN_LANE_GAMES:
        return None
    return lanes.get("safe", 0) / total, lanes.get("mid", 0) / total, lanes.get("off", 0) / total


def position_shares(hero):
    """{position: part of games}. Safe lane is pos 1 + pos 5, off lane is pos 3 + pos 4,
    mid is pos 2 (sometimes a roaming 4). The support share splits each lane."""
    shares = lane_shares(hero)
    if shares is None:
        return {position: 0.2 for position in POSITIONS}  # no lane data: can be anything
    safe, mid, off = shares
    support = support_share(hero)
    scores = {
        1: safe * (1 - support),
        2: mid * (1 - support / 2),
        3: off * (1 - support),
        4: off * support + mid * support / 2,
        5: safe * support,
    }
    total = sum(scores.values())
    return {position: score / total for position, score in scores.items()}


def positions(hero):
    """Positions the hero is played on, the most common first."""
    shares = position_shares(hero)
    ranked = sorted(POSITIONS, key=lambda position: shares[position], reverse=True)
    return [ranked[0]] + [position for position in ranked[1:] if shares[position] >= ROLE_SHARE]


def roles(hero):
    """Roles of the concept (carry, mid, offlane, support), the most common first."""
    result = []
    for position in positions(hero):
        for role, role_positions in ROLES.items():
            if position in role_positions and role not in result:
                result.append(role)
    return result


def plays_role(hero, role):
    return role in roles(hero)


def parse_role(text):
    """'carry', 'mid', 'off', 'support', '1'..'5' -> role name; empty or 'any' -> None."""
    text = str(text or "").strip().lower().replace("pos", "").replace(" ", "")
    if text in ("", "any"):
        return None
    if text not in ROLE_NAMES:
        raise ValueError("Role is carry, mid, offlane or support.")
    return ROLE_NAMES[text]
