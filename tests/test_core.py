import pytest

from core import (CounterPicker, CounterSession, HeroPool, Lineup, Matchups, kda, parse_role, parse_steam_id,
                  rank_name, roles)
from core.lineup import SaveStore
from tests.conftest import FakeSource, make_player


class MemoryStore(SaveStore):
    def __init__(self):
        self.data = {}

    def save(self, name, data):
        self.data[name] = data

    def load(self, name):
        return self.data.get(name)

    def names(self):
        return sorted(self.data)


@pytest.fixture
def pool():
    return HeroPool(FakeSource())


@pytest.fixture
def picker(pool):
    return CounterPicker(pool, Matchups(pool.source, pool))


def test_steam_id_in_every_form():
    assert parse_steam_id("105248644") == 105248644
    assert parse_steam_id(" 76561198065514372 ") == 105248644
    assert parse_steam_id("https://steamcommunity.com/profiles/76561198065514372/") == 105248644
    assert parse_steam_id("https://www.opendota.com/players/105248644") == 105248644


@pytest.mark.parametrize("text", ["", "   ", "abc", "12ab", "0", "99999999999", "-5"])
def test_wrong_steam_id(text):
    with pytest.raises(ValueError):
        parse_steam_id(text)


def test_custom_steam_link_is_explained():
    with pytest.raises(ValueError, match="custom link"):
        parse_steam_id("https://steamcommunity.com/id/somebody")


def test_rank_names():
    assert rank_name(None) == "Unranked"
    assert rank_name(54) == "Legend 4"
    assert rank_name(80) == "Immortal"
    assert rank_name(11) == "Herald 1"
    assert rank_name(99) == "Unranked"


def test_kda_counts_a_deathless_game_as_one_death():
    assert kda(10, 2, 6) == 8
    assert kda(3, 0, 4) == 7


def test_player_stats():
    player = make_player()
    assert player.games == 1000 and player.winrate == 0.6
    assert player.rank == "Legend 4"
    assert player.recent_wins == sum(1 for i in range(20) if i % 3 != 0)
    kills = sum(i % 7 for i in range(20))
    deaths = sum(i % 4 for i in range(20))
    assists = sum(i % 9 for i in range(20))
    assert player.average_kda == pytest.approx((kills + assists) / deaths)
    assert player.averages() == pytest.approx((kills / 20, deaths / 20, assists / 20))
    # most games first, the same games: higher winrate first
    assert [stats.hero_id for stats in player.top_heroes()] == [3, 1, 2, 5, 4]
    assert player.best_hero().hero_id == 4  # 9 of 10 games won
    assert player.best_hero(min_games=20).hero_id == 1


def test_player_without_matches():
    player = make_player()
    player.matches, player.heroes, player.wins, player.losses = [], [], 0, 0
    assert player.average_kda == 0 and player.winrate == 0
    assert player.top_heroes() == [] and player.best_hero() is None


def test_player_survives_saving_to_a_dict():
    player = make_player()
    copy = type(player).from_dict(player.to_dict())
    assert copy.to_dict() == player.to_dict()
    assert copy.matches[0].duration_text == "30:00" and copy.matches[0].score == "0/0/0"


def test_roles_and_role_names(pool):
    assert roles(pool.find("am")) == ["carry"]
    assert "support" in roles(pool.find("cm"))
    assert roles(pool.find("tidehunter")) == ["offlane"]
    assert parse_role("pos 5") == "support" and parse_role("off") == "offlane"
    assert parse_role("") is None and parse_role("any") is None
    with pytest.raises(ValueError):
        parse_role("tank")


def test_find_and_complete_hero_names(pool):
    assert pool.find("sf").name == "Shadow Fiend"
    assert pool.complete("sha") == ["Shadow Fiend", "Shadow Shaman", "Earthshaker"]  # starts first, then inside
    assert pool.complete("ma")[0] == "Mars"  # names that start with it go first
    assert "Templar Assassin" in pool.complete("ass")
    assert pool.complete("") == []
    with pytest.raises(ValueError):
        pool.find("shadow")
    with pytest.raises(LookupError):
        pool.find("nobody")


def test_find_heroes_by_nicknames(pool):
    assert pool.find("necro").name == "Necrophos"  # written by hand, OpenDota has no such alias
    assert pool.find("jugg").name == "Juggernaut"
    assert pool.complete("sf") == ["Shadow Fiend"]
    assert pool.complete("ph")[0] == "Phantom Assassin"  # 'phantom' is a nickname
    assert pool.complete("necr") == ["Necrophos"]


def test_counter_picks_add_up_the_advantage(picker, pool):
    enemies = [pool.find("pudge"), pool.find("lina")]
    picks = picker.suggest(enemies)
    assert len(picks) == 10
    assert all(pick.hero not in enemies for pick in picks)
    assert [pick.total for pick in picks] == sorted((pick.total for pick in picks), reverse=True)
    best = picks[0]
    matchups = picker.matchups
    assert best.total == pytest.approx(sum(matchups.advantage(best.hero.id, enemy.id) for enemy in enemies))
    # nobody left out is better than the last of the list
    others = [hero for hero in pool.all() if hero not in enemies and hero not in [p.hero for p in picks]]
    worst = picks[-1].total
    assert all(sum(matchups.advantage(hero.id, enemy.id) for enemy in enemies) <= worst + 1e-12 for hero in others)


def test_counter_pick_explanation_names_the_enemies(picker, pool):
    pick = picker.suggest([pool.find("pudge"), pool.find("lina")], count=1)[0]
    text = pick.explanation()
    for enemy, value in pick.strong_against():
        assert enemy.name in text and value >= 0.005
    assert text.startswith("strong against") or text.startswith("no big counter")


def test_role_filter_and_excluded_heroes(picker, pool):
    enemies = [pool.find("pudge")]
    allies = [pool.find("lion")]
    picks = picker.suggest(enemies, "carry", allies, count=20)
    assert picks and all("carry" in roles(pick.hero) for pick in picks)
    assert all(pick.hero.name not in ("Pudge", "Lion") for pick in picks)
    assert all(len(pick.allies) == 1 for pick in picks)
    assert picks[0].total == pytest.approx(picks[0].advantage + picks[0].synergy)


def test_wrong_counter_requests(picker, pool):
    with pytest.raises(ValueError, match="at least one"):
        picker.suggest([])
    with pytest.raises(ValueError):
        picker.suggest([pool.get(hero_id) for hero_id in range(1, 7)])
    with pytest.raises(ValueError, match="both teams"):
        picker.suggest([pool.find("axe")], allies=[pool.find("axe")])
    with pytest.raises(ValueError, match="twice"):
        picker.heroes(["axe", "Axe"], 5, "enemies")
    with pytest.raises(LookupError):
        picker.heroes(["axe", "nobody"], 5, "enemies")
    assert picker.heroes(["axe", " ", "sf"], 5, "enemies")[1].name == "Shadow Fiend"


def test_only_enemy_tables_are_read(picker, pool):
    picker.suggest([pool.find("pudge"), pool.find("lina")])
    assert sorted(set(pool.source.requested)) == [6, 18]


def test_session_lineup_and_saves(picker, pool):
    store = MemoryStore()
    session = CounterSession(pool, picker, store)
    session.add("enemies", pool.find("pudge"))
    session.add("allies", pool.find("lion"))
    session.set_role("support")
    with pytest.raises(ValueError, match="already"):
        session.add("enemies", pool.find("lion"))
    with pytest.raises(ValueError):
        session.add("bans", pool.find("sven"))  # there are no bans any more
    assert [pick.hero.name for pick in session.suggestions(3)]
    assert all("support" in roles(pick.hero) for pick in session.suggestions())

    session.save("game 1")
    session.clear()
    assert session.lineup.is_empty() and session.lineup.role == "support"
    session.load("game 1")
    assert session.lineup == Lineup([6], [5], "support")
    assert session.remove(pool.find("lion")) == "allies"
    with pytest.raises(ValueError):
        session.remove(pool.find("lion"))
    with pytest.raises(LookupError):
        session.load("nothing")
    with pytest.raises(ValueError):
        session.save("a/b")


def test_session_limits(picker, pool):
    session = CounterSession(pool, picker, MemoryStore())
    for hero_id in range(1, 6):
        session.add("enemies", pool.get(hero_id))
    with pytest.raises(ValueError, match="5 enemies"):
        session.add("enemies", pool.get(6))


def test_autosave_skips_an_empty_lineup(picker, pool):
    store = MemoryStore()
    session = CounterSession(pool, picker, store)
    session.autosave()
    assert store.names() == [] and not session.restore()
    session.add("enemies", pool.find("sven"))
    session.autosave()
    other = CounterSession(pool, picker, store)
    assert other.restore() and other.lineup.enemies == [9]
