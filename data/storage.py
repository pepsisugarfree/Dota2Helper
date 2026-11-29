import json
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core import Hero, HeroSource, Player, PlayerSource, SaveStore
from data.opendota import (LANE_NAMES, WINDOW, add_ally_rows, add_matchup_rows, latest_patch, parse_heroes,
                           parse_lanes, parse_player, parse_search, window_sql)

CACHE_VERSION = 1  # change it when the format of the cache files changes
WORKERS = 6  # windows asked at once; more is faster but not kind to a free server
MAX_WINDOWS = 256


class JsonFiles:
    """Reads and writes small JSON files inside one folder."""

    def __init__(self, root):
        self.root = Path(root)

    def path(self, name):
        return self.root / f"{name}.json"

    def read(self, name):
        path = self.path(name)
        if not path.exists():
            return None
        with open(path, encoding="utf-8") as file:
            return json.load(file)

    def write(self, name, data):
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf-8") as file:
            json.dump(data, file)
        temp.replace(path)  # so a crash never leaves half a file

    def names(self):
        if not self.root.exists():
            return []
        return sorted(path.stem for path in self.root.glob("*.json"))


class CachedHeroSource(HeroSource):
    """Heroes, matchups and synergy of the current patch, kept in files.

    - heroes.json: names, attributes, images (/heroStats) and lane games (/scenarios/laneRoles)
    - patch.json:  every hero against and together with every hero in Divine+ public
                   matches since the patch came out

    The files are downloaded again when a new patch comes out or when they are
    older than MAX_AGE (new matches of the patch are played every day).
    """

    MAX_AGE = 3 * 24 * 60 * 60  # seconds

    def __init__(self, client, files, clock=time.time):
        self.client = client
        self.files = files
        self.clock = clock
        self._patch = None

    def heroes(self, refresh=False):
        cached = None if refresh else self.files.read("heroes")
        if not isinstance(cached, dict) or cached.get("version") != CACHE_VERSION:
            cached = None  # a file from an older version of the app, download again
        if cached is None:
            heroes = parse_heroes(self.client.get("heroStats"))
            raw_lanes = {}
            for lane_role in LANE_NAMES:
                raw_lanes[lane_role] = self.client.get(f"scenarios/laneRoles?lane_role={lane_role}")
            lanes = parse_lanes(raw_lanes)
            for hero in heroes:
                hero.lanes = lanes.get(hero.id, {})
            self.files.write("heroes", {"version": CACHE_VERSION,
                                        "heroes": [hero.to_dict() for hero in heroes]})
        else:
            heroes = [Hero.from_dict(item) for item in cached["heroes"]]

        if not self.has_patch_stats():
            return heroes

        # winrate of the patch: every game of a hero is counted once for each of the 5 enemies
        totals = {}
        for (hero_id, _), (games, wins) in self._pairs().items():
            total = totals.setdefault(hero_id, [0, 0])
            total[0] += games
            total[1] += wins
        for hero in heroes:
            games, wins = totals.get(hero.id, (0, 0))
            hero.games, hero.wins = games // 5, wins // 5
        return heroes

    def matchups(self, hero_id):
        return self._rows("table", "pairs", hero_id)

    def allies(self, hero_id):
        return self._rows("ally_table", "allies", hero_id)

    def patch_info(self):
        """(patch name, number of matches) or None if nothing is downloaded yet."""
        data = self._load_patch()
        if data is None:
            return None
        return data["patch"], data["matches"]

    def has_patch_stats(self):
        return self._load_patch() is not None

    def outdated(self):
        """Why the stats should be downloaded again, or None if they are fine.
        Costs one small request; without the internet the old stats are used."""
        data = self._load_patch()
        if data is None:
            return "No match stats yet"
        try:
            patch, _ = latest_patch(self.client.get("constants/patch"))
        except (ConnectionError, LookupError):
            return None
        if patch != data["patch"]:
            return f"Patch {patch} is out"
        if "downloaded" not in data:
            return "The stats are old"
        age = self.clock() - data["downloaded"]
        if age > self.MAX_AGE:
            return f"The stats are {age / (24 * 60 * 60):.0f} days old"
        return None

    def download_patch_stats(self, on_progress):
        """Counts every pair of heroes in Divine+ matches since the patch came out.

        The matches are split into windows of match ids (a query is limited to
        15 seconds on OpenDota), and several windows are asked at once: the
        server counts each one ~2 s, so one by one it took about a minute."""
        patch, since = latest_patch(self.client.get("constants/patch"))
        newest = int(self.client.query("SELECT max(match_id) AS id FROM public_matches")[0]["id"])
        count = self._windows_since(newest, since)
        windows = [newest - number * WINDOW for number in range(count, 0, -1)]
        table, allies = {}, {}
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = [pool.submit(self.client.query, window_sql(low, low + WINDOW, since)) for low in windows]
            try:
                for done, future in enumerate(as_completed(futures), start=1):
                    rows = future.result()
                    add_matchup_rows(table, [row for row in rows if row["kind"] == "vs"])
                    add_ally_rows(allies, [row for row in rows if row["kind"] == "with"])
                    on_progress(done, len(futures))
            except ConnectionError:
                for future in futures:
                    future.cancel()  # no reason to wait for the rest
                raise

        matches = sum(games for (a, b), (games, _) in table.items() if a < b) // 25
        self.files.write("patch", {
            "version": CACHE_VERSION,
            "patch": patch,
            "since": since,
            "downloaded": self.clock(),
            "matches": matches,
            "pairs": [[a, b, games, wins] for (a, b), (games, wins) in table.items()],
            "allies": [[a, b, games, wins] for (a, b), (games, wins) in allies.items()],
        })
        self._patch = None
        return patch, matches

    def _windows_since(self, newest, since):
        """How many windows back the patch starts. The window is doubled until it
        is older than the patch, then halved back (a few queries instead of ~20)."""
        def older(number):
            rows = self.client.query(
                f"SELECT start_time FROM public_matches WHERE match_id > {newest - number * WINDOW} "
                "ORDER BY match_id LIMIT 1")
            return not rows or int(rows[0]["start_time"]) < since

        high = 1
        while not older(high) and high < MAX_WINDOWS:
            high *= 2
        low = high // 2  # this one is still inside the patch (or 0)
        while high - low > 1:
            middle = (low + high) // 2
            if older(middle):
                high = middle
            else:
                low = middle
        return high

    def _load_patch(self):
        if self._patch is None:
            data = self.files.read("patch")
            if isinstance(data, dict) and data.get("version") == CACHE_VERSION:
                self._patch = data
        return self._patch

    def _pairs(self, table="table", rows="pairs"):
        data = self._load_patch()
        if data is None:
            raise LookupError("No match statistics yet, type 'refresh' to download them.")
        if table not in data:
            data[table] = {(a, b): (games, wins) for a, b, games, wins in data[rows]}
        return data[table]

    def _rows(self, table, rows, hero_id):
        return {other: value for (hero, other), value in self._pairs(table, rows).items() if hero == hero_id}


class JsonSaveStore(SaveStore):
    def __init__(self, files):
        self.files = files

    def save(self, name, data):
        self.files.write(name, data)

    def load(self, name):
        return self.files.read(name)

    def names(self):
        return self.files.names()


class CachedPlayerSource(PlayerSource):
    """Players from OpenDota, kept in files for a few minutes.

    Looking at the same player again (or opening the app again) doesn't ask
    the server, and the files also give the list of players looked up before."""

    MAX_AGE = 10 * 60  # seconds; new matches show up after that

    def __init__(self, client, files, clock=time.time):
        self.client = client
        self.files = files
        self.clock = clock

    def player(self, account_id, refresh=False):
        name = str(account_id)
        cached = self.files.read(name)
        if not isinstance(cached, dict) or cached.get("version") != CACHE_VERSION:
            cached = None
        if cached and not refresh and self.clock() - cached.get("saved", 0) < self.MAX_AGE:
            return Player.from_dict(cached["player"])
        try:
            player = self._download(account_id)
        except ConnectionError:
            if cached is None:
                raise
            return Player.from_dict(cached["player"])  # the server is down: the last known data is better
        self.files.write(name, {"version": CACHE_VERSION, "saved": self.clock(), "player": player.to_dict()})
        return player

    def _download(self, account_id):
        try:
            profile = self.client.get(f"players/{account_id}")
        except LookupError:
            profile = None  # parse_player says what is wrong
        if not (profile or {}).get("profile"):
            parse_player(account_id, profile, None, None, None)
        return parse_player(account_id, profile, self.client.get(f"players/{account_id}/wl"),
                            self.client.get(f"players/{account_id}/recentMatches"),
                            self.client.get(f"players/{account_id}/heroes"))

    def search(self, nickname):
        nickname = nickname.strip()
        if len(nickname) < 2:
            raise ValueError("Write at least 2 letters of the nickname.")
        hits = parse_search(self.client.get("search?q=" + urllib.parse.quote(nickname)))
        if not hits:
            raise LookupError(f"No players with a nickname like '{nickname}'.")
        return hits

    def recent(self, count=8):
        found = []
        for name in self.files.names():
            data = self.files.read(name)
            if isinstance(data, dict) and data.get("version") == CACHE_VERSION:
                found.append((data.get("saved", 0), data["player"]["account_id"], data["player"]["name"]))
        found.sort(reverse=True)
        return [(account_id, name) for _, account_id, name in found[:count]]
