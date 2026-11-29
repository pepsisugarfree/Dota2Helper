import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from core.rendering import Renderable

STEAM64_BASE = 76561197960265728  # Steam ID 64 = this + the account id of Dota 2
MEDALS = {1: "Herald", 2: "Guardian", 3: "Crusader", 4: "Archon", 5: "Legend", 6: "Ancient", 7: "Divine",
          8: "Immortal"}
LANE_ROLES = {1: "safe", 2: "mid", 3: "off", 4: "jungle"}


def parse_steam_id(text):
    """Friend ID (105248644), Steam ID 64 (76561198065514372) or a link with one
    of them (steamcommunity.com/profiles/..., opendota.com/players/...) -> account id."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("Write a Steam ID.")
    if "/id/" in text:
        raise ValueError("A custom link (/id/name) has no number in it. Use the Friend ID from Dota 2 "
                         "or a steamcommunity.com/profiles/... link.")
    found = re.search(r"(?:profiles|players|player)/(\d+)", text)
    digits = found.group(1) if found else text
    if not digits.isdigit():
        raise ValueError(f"'{text}' is not a Steam ID: it is a number like 105248644.")
    number = int(digits)
    if number >= STEAM64_BASE:
        number -= STEAM64_BASE
    if not 0 < number < 2 ** 32:
        raise ValueError(f"'{text}' is not a Steam ID: the number is too big or zero.")
    return number


def looks_like_id(text):
    """A number or a Steam / OpenDota link is an ID, anything else is a nickname."""
    text = str(text or "").strip()
    return text.isdigit() or "/" in text


def rank_name(rank_tier):
    """OpenDota's rank tier: 54 is Legend 4, 80 is Immortal, None is no rank."""
    if not rank_tier or rank_tier // 10 not in MEDALS:
        return "Unranked"
    medal, stars = divmod(rank_tier, 10)
    if medal == 8 or not stars:
        return MEDALS[medal]
    return f"{MEDALS[medal]} {stars}"


def kda(kills, deaths, assists):
    """(kills + assists) / deaths, a death-free game counts as one death."""
    return (kills + assists) / max(deaths, 1)


@dataclass
class Match:
    match_id: int
    hero_id: int
    kills: int
    deaths: int
    assists: int
    duration: int  # seconds
    won: bool
    start_time: int = 0
    lane_role: int = 0
    gold_per_min: int = 0
    last_hits: int = 0

    @property
    def kda(self):
        return kda(self.kills, self.deaths, self.assists)

    @property
    def duration_text(self):
        minutes, seconds = divmod(self.duration, 60)
        return f"{minutes}:{seconds:02}"

    @property
    def score(self):
        return f"{self.kills}/{self.deaths}/{self.assists}"


@dataclass
class HeroStats:
    hero_id: int
    games: int
    wins: int

    @property
    def winrate(self):
        return self.wins / self.games if self.games else 0.0


@dataclass
class PlayerHit:
    """One player found by nickname."""
    account_id: int
    name: str
    avatar_url: str = ""
    last_match: str = ""  # "29.11.2026" or "" if OpenDota doesn't know


@dataclass(eq=False)
class Player(Renderable):
    account_id: int
    name: str
    avatar_url: str = ""
    rank_tier: int = None
    wins: int = 0
    losses: int = 0
    matches: list = field(default_factory=list)  # the last 20 matches, newest first
    heroes: list = field(default_factory=list)  # HeroStats of every hero the player played

    @property
    def games(self):
        return self.wins + self.losses

    @property
    def winrate(self):
        return self.wins / self.games if self.games else 0.0

    @property
    def rank(self):
        return rank_name(self.rank_tier)

    @property
    def recent_wins(self):
        return sum(match.won for match in self.matches)

    @property
    def average_kda(self):
        """KDA of the recent matches together: all kills and assists over all deaths."""
        if not self.matches:
            return 0.0
        return kda(sum(m.kills for m in self.matches), sum(m.deaths for m in self.matches),
                   sum(m.assists for m in self.matches))

    def averages(self):
        """Average kills, deaths and assists of the recent matches."""
        count = max(len(self.matches), 1)
        return (sum(m.kills for m in self.matches) / count, sum(m.deaths for m in self.matches) / count,
                sum(m.assists for m in self.matches) / count)

    def top_heroes(self, count=5):
        """The most played heroes; with the same number of games the higher winrate is first."""
        played = [stats for stats in self.heroes if stats.games > 0]
        return sorted(played, key=lambda stats: (stats.games, stats.winrate), reverse=True)[:count]

    def best_hero(self, min_games=10):
        """The hero with the best winrate among the ones played at least min_games times."""
        played = [stats for stats in self.heroes if stats.games >= min_games]
        return max(played, key=lambda stats: stats.winrate, default=None)

    def to_dict(self):
        return {"account_id": self.account_id, "name": self.name, "avatar_url": self.avatar_url,
                "rank_tier": self.rank_tier, "wins": self.wins, "losses": self.losses,
                "matches": [match.__dict__ for match in self.matches],
                "heroes": [stats.__dict__ for stats in self.heroes]}

    @classmethod
    def from_dict(cls, data):
        return cls(data["account_id"], data["name"], data.get("avatar_url", ""), data.get("rank_tier"),
                   data.get("wins", 0), data.get("losses", 0),
                   [Match(**match) for match in data.get("matches", [])],
                   [HeroStats(**stats) for stats in data.get("heroes", [])])


class PlayerSource(ABC):
    """Where players come from. The data layer implements it."""

    @abstractmethod
    def player(self, account_id, refresh=False):
        """Player with the recent matches and hero stats; LookupError if there is none."""

    @abstractmethod
    def recent(self):
        """[(account_id, name)] of the players looked up before, the last one first."""

    @abstractmethod
    def search(self, nickname):
        """PlayerHit list of players with a nickname like this one, the most alike first."""
