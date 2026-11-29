import pytest

from app import App
from cli import MemoryConsole
from core import Hero, HeroSource, HeroStats, Match, Player, PlayerHit, PlayerSource

HERO_LIST = [
    (1, "Anti-Mage", "agi", "Melee", "am"),
    (2, "Axe", "str", "Melee", ""),
    (3, "Crystal Maiden", "int", "Ranged", ""),
    (4, "Invoker", "all", "Ranged", ""),
    (5, "Lion", "int", "Ranged", ""),
    (6, "Pudge", "str", "Melee", ""),
    (7, "Shadow Fiend", "agi", "Ranged", "sf"),
    (8, "Shadow Shaman", "int", "Ranged", ""),
    (9, "Sven", "str", "Melee", ""),
    (10, "Tidehunter", "str", "Melee", ""),
    (11, "Witch Doctor", "int", "Ranged", "wd"),
    (12, "Juggernaut", "agi", "Melee", ""),
    (13, "Dazzle", "all", "Ranged", ""),
    (14, "Mars", "str", "Melee", ""),
    (15, "Phantom Assassin", "agi", "Melee", "pa"),
    (16, "Earthshaker", "str", "Melee", ""),
    (17, "Bane", "all", "Ranged", ""),
    (18, "Lina", "int", "Ranged", ""),
    (19, "Viper", "agi", "Ranged", ""),
    (20, "Slardar", "str", "Melee", ""),
    (21, "Rubick", "int", "Ranged", ""),
    (22, "Ursa", "agi", "Melee", ""),
    (23, "Zeus", "int", "Ranged", ""),
    (24, "Omniknight", "str", "Melee", ""),
    (25, "Templar Assassin", "agi", "Ranged", ""),
    (26, "Necrophos", "int", "Ranged", ""),
]


# games on safe, mid and off lane, like OpenDota gives them; Zeus has none on purpose
LANES = {
    1: (940, 40, 20), 2: (30, 30, 940), 3: (790, 50, 160), 4: (100, 850, 50), 5: (450, 130, 420),
    6: (280, 190, 530), 7: (380, 590, 30), 8: (500, 60, 440), 9: (970, 20, 10), 10: (40, 30, 930),
    11: (520, 40, 440), 12: (970, 20, 10), 13: (600, 50, 350), 14: (20, 70, 910), 15: (940, 40, 20),
    16: (100, 100, 800), 17: (480, 60, 460), 18: (300, 600, 100), 19: (200, 600, 200),
    20: (30, 40, 930), 21: (400, 150, 450), 22: (900, 50, 50), 24: (500, 50, 450),
    25: (100, 880, 20), 26: (200, 500, 300),
}


def make_heroes():
    heroes = []
    for hero_id, name, attribute, attack, alias in HERO_LIST:
        safe, mid, off = LANES.get(hero_id, (0, 0, 0))
        heroes.append(Hero(hero_id, name, name.lower().replace(" ", "_"), attribute, attack,
                           (alias,) if alias else (), f"https://img/{hero_id}.png",
                           1000, 500 + (hero_id * 13) % 61 - 30,
                           lanes={"safe": safe, "mid": mid, "off": off, "jungle": 0}))
    return heroes


def wins_against(hero_id, enemy_id):
    """Made-up but consistent: wins of a against b + wins of b against a = 100."""
    if hero_id < enemy_id:
        return 50 + (hero_id * enemy_id) % 31 - 15
    return 100 - wins_against(enemy_id, hero_id)


class FakeSource(HeroSource):
    """Works without internet and remembers which matchups were asked."""

    def __init__(self):
        self.requested = []

    def heroes(self, refresh=False):
        return make_heroes()

    def matchups(self, hero_id):
        self.requested.append(hero_id)
        return {enemy: (100, wins_against(hero_id, enemy))
                for enemy, *_ in HERO_LIST if enemy != hero_id}

    def allies(self, hero_id):
        # the same for both heroes of a pair, like real games together
        return {ally: (80, 40 + (hero_id + ally) % 11 - 5)
                for ally, *_ in HERO_LIST if ally != hero_id}


def make_player(account_id=105248644):
    matches = [Match(9000 + i, 1 + i % 5, kills=i % 7, deaths=i % 4, assists=i % 9, duration=1800 + i * 60,
                     won=i % 3 != 0, start_time=1737389532 - i * 3600, lane_role=1 + i % 3) for i in range(20)]
    heroes = [HeroStats(1, 50, 30), HeroStats(2, 50, 20), HeroStats(3, 80, 40), HeroStats(4, 10, 9),
              HeroStats(5, 30, 15), HeroStats(6, 5, 5), HeroStats(99, 3, 1)]
    return Player(account_id, "Tester", "", 54, 600, 400, matches, heroes)


class FakePlayers(PlayerSource):
    def __init__(self):
        self.asked = []

    def player(self, account_id, refresh=False):
        if account_id == 404:
            raise LookupError("No player with ID 404.")
        self.asked.append((account_id, refresh))
        return make_player(account_id)

    def recent(self):
        return [(account_id, "Tester") for account_id, _ in self.asked[::-1]]

    def search(self, nickname):
        if len(nickname.strip()) < 2:
            raise ValueError("Write at least 2 letters of the nickname.")
        if nickname == "nobody":
            raise LookupError("No players with a nickname like 'nobody'.")
        if nickname == "solo":
            return [PlayerHit(7, "Solo", "", "01.11.2026")]
        return [PlayerHit(7, "Tester", "", "29.11.2026"), PlayerHit(8, "Tester2", "https://avatars/8.jpg", ""),
                PlayerHit(9, "Tester 3")]


PICTURE = b"\x89PNG fake picture"
AVATAR = b"\xff\xd8 fake avatar"


class FakeImageClient:
    """Gives a picture for every link and counts the downloads."""

    def __init__(self, broken=()):
        self.downloads = []
        self.broken = broken

    def download(self, url):
        self.downloads.append(url)
        if url in self.broken:
            return b"<html>not found</html>"
        if url.endswith(".jpg"):
            return AVATAR
        return PICTURE


def make_app(console, path):
    return App(console, path, colors=False, source=FakeSource(), players=FakePlayers())


@pytest.fixture
def run_app(tmp_path):
    """Runs the app on the given input lines and returns the console."""

    def run(*lines):
        console = MemoryConsole(lines)
        make_app(console, tmp_path).run()
        return console

    return run
