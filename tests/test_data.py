import io
import urllib.error

import pytest

from data import (CachedHeroSource, CachedPlayerSource, JsonFiles, JsonSaveStore, OpenDotaClient, PortraitCache,
                  parse_heroes, parse_lanes, parse_player)
from data.opendota import WINDOW, add_matchup_rows, latest_patch
from tests.conftest import AVATAR, PICTURE, FakeImageClient, make_heroes

PATCH_START = 1_700_000_000
NEWEST_ID = 3 * WINDOW + 500

RAW_HEROES = [
    {"id": 1, "name": "npc_dota_hero_antimage", "localized_name": "Anti-Mage", "primary_attr": "agi",
     "attack_type": "Melee", "roles": ["Carry", "Escape", "Nuker"], "aliases": ["am"],
     "img": "/apps/dota2/images/dota_react/heroes/antimage.png?", "base_str": 21},
    {"id": 2, "name": "npc_dota_hero_axe", "localized_name": "Axe", "primary_attr": "str",
     "attack_type": "Melee", "roles": ["Initiator", "Durable"], "aliases": [], "img": ""},
]
RAW_LANES = {
    1: [{"hero_id": 1, "lane_role": 1, "time": 900, "games": "47", "wins": "29"},
        {"hero_id": 1, "lane_role": 1, "time": 1800, "games": "420", "wins": "203"}],
    2: [{"hero_id": 1, "lane_role": 2, "time": 1800, "games": "20", "wins": "9"}],
    3: [],
    4: [],
}
RAW_PATCHES = [{"name": "7.41", "date": "2026-03-24T00:50:59.580Z"},
               {"name": "7.42", "date": "2023-11-14T22:13:20Z"}]


class FakeClient:
    """Answers like OpenDota. Matches older than the patch start below id WINDOW."""

    def __init__(self):
        self.calls = []

    def get(self, path):
        self.calls.append(path)
        if path == "heroStats":
            return RAW_HEROES
        if path.startswith("scenarios/laneRoles"):
            return RAW_LANES[int(path[-1])]
        if path == "constants/patch":
            return RAW_PATCHES
        raise AssertionError(path)

    def query(self, sql):
        self.calls.append(sql[:30])
        if "max(match_id)" in sql:
            return [{"id": NEWEST_ID}]
        if sql.startswith("SELECT start_time"):
            low = int(sql.split("match_id > ")[1].split()[0])
            return [{"start_time": PATCH_START + 1 if low > WINDOW else PATCH_START - 1}]
        assert "avg_rank_tier >= 70" in sql and "'vs' kind" in sql and "'with' kind" in sql
        # every window: Anti-Mage (radiant) beat Axe 6 times of 10, together 4 times with 3 wins
        return [{"kind": "vs", "a": 1, "b": 2, "games": 10, "wins": 6},
                {"kind": "vs", "a": 0, "b": 2, "games": 5, "wins": 5},
                {"kind": "with", "a": 1, "b": 2, "games": 4, "wins": 3}]


def test_parse_heroes():
    hero = parse_heroes(RAW_HEROES)[0]
    assert hero.key == "antimage"
    assert hero.aliases == ("am",) and not hasattr(hero, "roles")
    assert hero.image_url == "https://cdn.cloudflare.steamstatic.com/apps/dota2/images/dota_react/heroes/antimage.png"


def test_parse_lanes_adds_up_game_lengths():
    assert parse_lanes(RAW_LANES) == {1: {"safe": 467, "mid": 20, "off": 0, "jungle": 0}}


def test_latest_patch():
    assert latest_patch(RAW_PATCHES) == ("7.42", PATCH_START)


def test_matchup_rows_are_added_both_ways():
    table = {}
    add_matchup_rows(table, [{"a": 1, "b": 2, "games": 10, "wins": 6}])
    add_matchup_rows(table, [{"a": 2, "b": 1, "games": 4, "wins": 1}, {"a": 0, "b": 1, "games": 9, "wins": 9}])
    assert table == {(1, 2): [14, 9], (2, 1): [14, 5]}


def test_download_patch_stats(tmp_path):
    client = FakeClient()
    source = CachedHeroSource(client, JsonFiles(tmp_path))
    assert not source.has_patch_stats()
    with pytest.raises(LookupError, match="refresh"):
        source.matchups(1)

    progress = []
    patch, matches = source.download_patch_stats(lambda done, total: progress.append((done, total)))
    windows = len(progress)
    assert patch == "7.42"
    assert windows == 3  # ids from WINDOW up to the newest one
    assert progress == [(1, 3), (2, 3), (3, 3)]
    assert matches == windows * 10 // 25

    later = CachedHeroSource(client, JsonFiles(tmp_path))
    assert later.patch_info() == ("7.42", matches)
    assert later.matchups(1) == {2: (30, 18)}
    assert later.matchups(2) == {1: (30, 12)}
    assert later.allies(1) == {2: (12, 9)} and later.allies(2) == {1: (12, 9)}
    anti_mage = later.heroes()[0]
    assert (anti_mage.games, anti_mage.wins) == (6, 3)  # 30 // 5 and 18 // 5


def test_patch_start_is_found_with_few_queries(tmp_path):
    client = FakeClient()
    source = CachedHeroSource(client, JsonFiles(tmp_path))
    assert source._windows_since(NEWEST_ID, PATCH_START) == 3
    probes = [call for call in client.calls if call.startswith("SELECT start_time")]
    assert len(probes) == 4  # 1, 2, 4, then 3


def test_failed_window_stops_the_download(tmp_path):
    client = FakeClient()
    asked = client.query

    def query(sql):
        if "'vs' kind" in sql:
            raise ConnectionError("OpenDota answered with error 500.")
        return asked(sql)

    client.query = query
    source = CachedHeroSource(client, JsonFiles(tmp_path))
    with pytest.raises(ConnectionError):
        source.download_patch_stats(lambda done, total: None)
    assert not source.has_patch_stats()


def test_heroes_are_cached(tmp_path):
    client = FakeClient()
    CachedHeroSource(client, JsonFiles(tmp_path)).heroes()
    heroes = CachedHeroSource(client, JsonFiles(tmp_path)).heroes()
    assert heroes[0].lanes["safe"] == 467
    assert client.calls == ["heroStats"] + [f"scenarios/laneRoles?lane_role={n}" for n in (1, 2, 3, 4)]


def test_save_store(tmp_path):
    store = JsonSaveStore(JsonFiles(tmp_path))
    assert store.load("a") is None and store.names() == []
    store.save("a", {"x": 1})
    assert JsonSaveStore(JsonFiles(tmp_path)).load("a") == {"x": 1}
    assert store.names() == ["a"]


def test_api_errors(monkeypatch):
    def too_many(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many", {}, io.BytesIO())

    monkeypatch.setattr("urllib.request.urlopen", too_many)
    with pytest.raises(ConnectionError, match="wait a minute"):
        OpenDotaClient(sleep=lambda seconds: None).get("heroStats")

    def offline(request, timeout):
        raise urllib.error.URLError("no network")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    with pytest.raises(ConnectionError, match="internet"):
        OpenDotaClient().get("heroStats")


def test_explorer_error_is_reported(monkeypatch):
    monkeypatch.setattr(OpenDotaClient, "get", lambda self, path: {"err": "Query read timeout"})
    with pytest.raises(ConnectionError, match="timeout"):
        OpenDotaClient().query("SELECT 1")


def test_old_cache_files_are_downloaded_again(tmp_path):
    files = JsonFiles(tmp_path)
    # what the first version of the app wrote: a plain list with pro stats, no version
    files.write("heroes", [{"id": 1, "name": "Anti-Mage", "key": "antimage", "attribute": "agi",
                            "attack_type": "Melee", "roles": [], "aliases": [], "pro_picks": 5}])
    files.write("patch", {"patch": "7.41", "matches": 1, "pairs": [[0, 1, 5, 5]]})
    client = FakeClient()
    source = CachedHeroSource(client, files)
    assert not source.has_patch_stats()
    assert source.heroes()[1].name == "Axe"
    assert "heroStats" in client.calls


def test_hero_ignores_unknown_fields():
    from core import Hero
    hero = Hero.from_dict({"id": 1, "name": "Axe", "key": "axe", "attribute": "str",
                           "attack_type": "Melee", "roles": ["Durable"], "pro_bans": 3})
    assert hero.aliases == () and not hasattr(hero, "roles")


def test_portrait_is_downloaded_once(tmp_path):
    client = FakeImageClient()
    hero = make_heroes()[0]
    path = PortraitCache(client, tmp_path).portrait(hero)
    assert path == tmp_path / "anti-mage.png" and path.read_bytes() == PICTURE
    assert PortraitCache(client, tmp_path).portrait(hero) == path
    assert client.downloads == ["https://img/1.png"]


def test_hero_without_image_has_no_portrait(tmp_path):
    hero = make_heroes()[0]
    hero.image_url = ""
    assert PortraitCache(FakeImageClient(), tmp_path).portrait(hero) is None


def test_broken_portrait_is_not_saved(tmp_path):
    hero = make_heroes()[0]
    cache = PortraitCache(FakeImageClient(broken=[hero.image_url]), tmp_path)
    with pytest.raises(ConnectionError, match="broken"):
        cache.portrait(hero)
    assert list(tmp_path.iterdir()) == []


def test_download_all_portraits(tmp_path):
    client = FakeImageClient()
    heroes = make_heroes()
    cache = PortraitCache(client, tmp_path)
    cache.portrait(heroes[0])
    progress = []
    assert cache.download_all(heroes, lambda done, total: progress.append((done, total))) == len(heroes) - 1
    assert progress[-1] == (len(heroes) + 3, len(heroes) + 3)  # and the 4 attribute icons
    assert cache.missing(heroes) == [] and cache.missing_icons() == []
    assert cache.cached_icon("agi") == tmp_path / "icons" / "agility.png"
    assert "hero_agility.png" in " ".join(client.downloads)
    cache.clear()
    assert cache.missing(heroes) == heroes and len(cache.missing_icons()) == 4
    assert cache.cached_icon("agi") is None


def test_client_downloads_bytes(monkeypatch):
    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Answer(b'{"a": 1}'))
    client = OpenDotaClient()
    assert client.download("https://img/1.png") == b'{"a": 1}'
    assert client.get("heroStats") == {"a": 1}



RAW_PROFILE = {"profile": {"account_id": 7, "personaname": "Tester", "avatarfull": "https://avatars/7_full.jpg"},
               "rank_tier": 54}
RAW_MATCHES = [
    {"match_id": 11, "player_slot": 2, "radiant_win": True, "hero_id": 1, "start_time": 1700000000,
     "duration": 2976, "kills": 13, "deaths": 4, "assists": 12, "lane_role": 1, "gold_per_min": 600,
     "last_hits": 300},
    {"match_id": 10, "player_slot": 130, "radiant_win": True, "hero_id": 2, "start_time": 1699990000,
     "duration": 1800, "kills": 2, "deaths": 0, "assists": 5, "lane_role": None},
]
RAW_PLAYER_HEROES = [{"hero_id": "1", "games": 10, "win": 7}, {"hero_id": 2, "games": 0, "win": 0}]


class FakePlayerClient:
    def __init__(self, known=True):
        self.calls = []
        self.known = known

    def get(self, path):
        self.calls.append(path)
        if path == "players/7":
            if not self.known:
                raise LookupError("OpenDota doesn't know this ID.")
            return RAW_PROFILE
        if path == "players/8":
            return {"profile": None}
        return {"players/7/wl": {"win": 30, "lose": 20}, "players/7/recentMatches": RAW_MATCHES,
                "players/7/heroes": RAW_PLAYER_HEROES}[path]


def test_parse_player():
    player = parse_player(7, RAW_PROFILE, {"win": 30, "lose": 20}, RAW_MATCHES, RAW_PLAYER_HEROES)
    assert player.name == "Tester" and player.rank == "Legend 4" and player.games == 50
    assert player.avatar_url.endswith("_full.jpg")
    first, second = player.matches
    assert first.won and first.score == "13/4/12" and first.duration_text == "49:36"
    assert not second.won  # Dire player, Radiant won
    assert second.lane_role == 0 and second.kda == 7
    assert [(stats.hero_id, stats.games) for stats in player.heroes] == [(1, 10)]  # heroes with no games are skipped


def test_unknown_or_hidden_player():
    with pytest.raises(LookupError, match="Expose Public Match Data"):
        parse_player(8, {"profile": None}, None, None, None)
    with pytest.raises(LookupError):
        parse_player(8, None, None, None, None)


def test_players_are_cached_for_a_while(tmp_path):
    client = FakePlayerClient()
    now = [1000.0]
    source = CachedPlayerSource(client, JsonFiles(tmp_path), clock=lambda: now[0])
    assert source.player(7).name == "Tester"
    assert len(client.calls) == 4
    assert source.player(7).matches[0].kills == 13
    assert len(client.calls) == 4  # from the file
    now[0] += CachedPlayerSource.MAX_AGE + 1
    source.player(7)
    assert len(client.calls) == 8  # too old, asked again
    source.player(7, refresh=True)
    assert len(client.calls) == 12
    assert source.recent() == [(7, "Tester")]


def test_old_player_data_when_the_server_fails(tmp_path):
    client = FakePlayerClient()
    now = [1000.0]
    source = CachedPlayerSource(client, JsonFiles(tmp_path), clock=lambda: now[0])
    source.player(7)

    def down(path):
        raise ConnectionError("OpenDota answered with error 500.")

    client.get = down
    now[0] += CachedPlayerSource.MAX_AGE + 1
    assert source.player(7).name == "Tester"
    assert source.player(7, refresh=True).name == "Tester"
    with pytest.raises(ConnectionError):
        source.player(9)  # nothing saved for this one


def test_unknown_player_is_not_cached(tmp_path):
    for client, account_id in ((FakePlayerClient(known=False), 7), (FakePlayerClient(), 8)):
        source = CachedPlayerSource(client, JsonFiles(tmp_path))
        with pytest.raises(LookupError, match="No player"):
            source.player(account_id)
        assert source.recent() == []
        assert len(client.calls) == 1  # no more questions after the empty profile


def test_avatar_is_downloaded_once(tmp_path):
    client = FakeImageClient()
    cache = PortraitCache(client, tmp_path)
    player = parse_player(7, RAW_PROFILE, None, None, None)
    path = cache.avatar(player)
    assert path.read_bytes() == AVATAR and path.name == "7.jpg"
    assert cache.avatar(player) == path and len(client.downloads) == 1
    player.avatar_url = ""
    assert cache.avatar(player) is None


def test_broken_avatar_is_not_saved(tmp_path):
    player = parse_player(7, RAW_PROFILE, None, None, None)
    cache = PortraitCache(FakeImageClient(broken=[player.avatar_url]), tmp_path)
    with pytest.raises(ConnectionError):
        cache.avatar(player)
    assert not (tmp_path / "avatars" / "7.jpg").exists()


def test_not_found_answer_is_a_lookup_error(monkeypatch):
    def fail(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b""))

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(LookupError):
        OpenDotaClient().get("players/1")


def test_too_many_requests_is_tried_again(monkeypatch):
    answers = [429, 429, 200]

    def answer(request, timeout):
        code = answers.pop(0)
        if code == 429:
            raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, io.BytesIO(b""))
        return io.BytesIO(b'{"ok": 1}')

    monkeypatch.setattr("urllib.request.urlopen", answer)
    pauses = []
    assert OpenDotaClient(sleep=pauses.append).get("x") == {"ok": 1}
    assert pauses == [3, 6]

    answers[:] = [429] * 10
    with pytest.raises(ConnectionError, match="too many requests"):
        OpenDotaClient(sleep=pauses.append).get("x")


def test_stats_are_downloaded_again_when_outdated(tmp_path):
    client = FakeClient()
    now = [2_000_000_000.0]
    source = CachedHeroSource(client, JsonFiles(tmp_path), clock=lambda: now[0])
    assert source.outdated() == "No match stats yet"
    source.download_patch_stats(lambda done, total: None)
    assert source.outdated() is None  # the same patch, downloaded just now

    now[0] += CachedHeroSource.MAX_AGE + 24 * 60 * 60
    assert source.outdated() == "The stats are 4 days old"

    now[0] -= CachedHeroSource.MAX_AGE
    RAW_PATCHES.append({"name": "7.43", "date": "2026-11-28T00:00:00Z"})
    try:
        assert source.outdated() == "Patch 7.43 is out"
    finally:
        RAW_PATCHES.pop()


def test_old_stats_are_used_without_internet(tmp_path):
    client = FakeClient()
    source = CachedHeroSource(client, JsonFiles(tmp_path), clock=lambda: 2_000_000_000.0)
    source.download_patch_stats(lambda done, total: None)

    def offline(path):
        raise ConnectionError("Can't reach OpenDota.")

    client.get = offline
    assert source.outdated() is None and source.has_patch_stats()
