"""What the window shows, made from the core objects. There is no tkinter here,
so it is easy to test and the widgets only copy these fields to the screen."""

from dataclasses import dataclass, field
from datetime import datetime

from core import ATTRIBUTES, LANE_ROLES, POSITIONS, TEAMS, matches, position_shares, roles, search_keys, traits
from core.hero_notes import support_share
from core.positions import lane_shares

TEAM_STATES = {"enemies": ("pick", "dire"), "allies": ("pick", "radiant")}


@dataclass
class HeroCard:
    hero_id: int
    name: str
    attribute: str
    details: str  # "Melee, initiator"
    roles: str
    winrate: str
    portrait: object = None  # local file or None
    keys: tuple = ()  # name, initials, aliases and nicknames for the search

    def fits(self, text):
        return matches(self.keys, self.name, text)


@dataclass
class HeroLine:
    """One row in a list of heroes: a hero and a number."""
    hero_id: int
    name: str
    value: str
    good: bool
    portrait: object = None


@dataclass
class HeroPage:
    hero_id: int
    name: str
    attribute: str
    about: str  # "Strength, Melee"
    roles: str
    traits: str
    winrate: str
    lanes: str
    positions: list  # (title, share)
    lists: list = field(default_factory=list)  # (title, [HeroLine])
    note: str = ""
    portrait: object = None


@dataclass
class CounterLine:
    hero_id: int
    name: str
    total: str  # "+4.5%"
    good: bool
    roles: str
    why: str
    portrait: object = None


@dataclass
class MatchRow:
    match_id: int
    hero_id: int
    hero: str
    won: bool
    cells: tuple  # date, result, K/D/A, KDA, lane, duration
    portrait: object = None


@dataclass
class PlayerView:
    name: str
    about: str  # "ID 105248644 - Immortal"
    stats: list  # (title, value)
    top: list  # HeroLine of the top heroes
    matches: list  # MatchRow, newest first
    kda: list  # KDA of each match, oldest first, for the chart
    average_kda: float
    results: list  # won of each match, oldest first
    hero_names: list  # names of the top heroes for the chart
    hero_winrates: list
    hero_games: list


def local_portrait(portraits, hero):
    return portraits.cached(hero) if portraits is not None else None


def role_names(hero):
    return ", ".join(role.title() for role in roles(hero))


def winrate_text(hero):
    if not hero.games:
        return "no games yet"
    return f"{hero.winrate * 100:.1f}% in {hero.games:,} games"


def hero_card(hero, portraits=None):
    return HeroCard(
        hero_id=hero.id,
        name=hero.name,
        attribute=hero.attribute,
        details=", ".join([hero.attack_type] + traits(hero)),
        roles=role_names(hero),
        winrate=winrate_text(hero),
        portrait=local_portrait(portraits, hero),
        keys=search_keys(hero),
    )


def hero_cards(pool, portraits=None, role=None, attribute=None, text=""):
    """Cards for the heroes that pass the filters, sorted by name."""
    cards = [hero_card(hero, portraits) for hero in pool.filter(role, attribute)]
    return [card for card in cards if card.fits(text)]


def hero_sections(cards):
    """Cards split by attribute like in the game: strength, agility, intelligence, universal."""
    return [(attribute, name, [card for card in cards if card.attribute == attribute])
            for attribute, name in ATTRIBUTES.items()]


def hero_page(app, hero, portraits=None):
    shares = lane_shares(hero)
    if shares:
        safe, mid, off = shares
        lanes = (f"safe {safe * 100:.0f}%, mid {mid * 100:.0f}%, off {off * 100:.0f}%, "
                 f"support ~{support_share(hero) * 100:.0f}%")
    else:
        lanes = "not enough games yet"
    page = HeroPage(
        hero_id=hero.id,
        name=hero.name,
        attribute=hero.attribute,
        about=f"{ATTRIBUTES.get(hero.attribute, hero.attribute)}, {hero.attack_type}",
        roles=role_names(hero),
        traits=", ".join(traits(hero)) or "-",
        winrate=winrate_text(hero),
        lanes=lanes,
        positions=[(f"{position} {POSITIONS[position]}", share)
                   for position, share in position_shares(hero).items()],
        portrait=local_portrait(portraits, hero),
    )

    matchups = app.matchups
    try:
        tables = [
            ("Good against " + hero.name, matchups.counters_of(hero.id), False),
            ("Good against", matchups.good_against(hero.id), True),
            ("Works well with", matchups.best_allies(hero.id), True),
        ]
    except LookupError as error:  # no match statistics yet
        page.note = str(error)
        return page
    for title, rows, good in tables:
        lines = []
        for other_id, value in rows:
            other = app.pool.get(other_id)
            lines.append(HeroLine(other.id, other.name, f"{value * 100:+.1f}%", good,
                                  local_portrait(portraits, other)))
        page.lists.append((title, lines))
    return page


def counter_lines(picks, portraits=None):
    return [CounterLine(pick.hero.id, pick.hero.name, f"{pick.total * 100:+.1f}%", pick.total >= 0,
                        role_names(pick.hero), pick.explanation()
                        + (f"; synergy {pick.synergy * 100:+.1f}%" if pick.allies else ""),
                        local_portrait(portraits, pick.hero))
            for pick in picks]


def hero_states(lineup):
    """{hero_id: (action, team)} for the hero grid: enemies are red, allies green."""
    states = {}
    for team in TEAMS:
        for hero_id in getattr(lineup, team):
            states[hero_id] = TEAM_STATES[team]
    return states


def player_view(player, pool, portraits=None):
    def hero(hero_id):
        try:
            return pool.get(hero_id)
        except KeyError:
            return None

    def name(hero_id):
        found = hero(hero_id)
        return found.name if found else f"Hero #{hero_id}"

    kills, deaths, assists = player.averages()
    stats = [
        ("Matches", f"{player.games:,}"),
        ("Winrate", f"{player.winrate * 100:.1f}%"),
        ("Average KDA", f"{player.average_kda:.2f}"),
        (f"Last {len(player.matches)}", f"{player.recent_wins} W - {len(player.matches) - player.recent_wins} L"),
        ("K / D / A", f"{kills:.1f} / {deaths:.1f} / {assists:.1f}"),
    ]
    top = []
    for stats_line in player.top_heroes():
        found = hero(stats_line.hero_id)
        top.append(HeroLine(stats_line.hero_id, name(stats_line.hero_id),
                            f"{stats_line.winrate * 100:.0f}%  {stats_line.games} games", stats_line.winrate >= 0.5,
                            local_portrait(portraits, found) if found else None))
    rows = []
    for match in player.matches:
        found = hero(match.hero_id)
        date = datetime.fromtimestamp(match.start_time).strftime("%d.%m.%Y %H:%M") if match.start_time else "-"
        rows.append(MatchRow(match.match_id, match.hero_id, name(match.hero_id), match.won,
                             (date, "Win" if match.won else "Loss", match.score, f"{match.kda:.1f}",
                              LANE_ROLES.get(match.lane_role, "-"), match.duration_text),
                             local_portrait(portraits, found) if found else None))
    oldest_first = list(reversed(player.matches))
    top_stats = player.top_heroes()
    return PlayerView(
        name=player.name,
        about=f"ID {player.account_id}  -  {player.rank}",
        stats=stats,
        top=top,
        matches=rows,
        kda=[match.kda for match in oldest_first],
        average_kda=player.average_kda,
        results=[match.won for match in oldest_first],
        hero_names=[name(stats_line.hero_id) for stats_line in top_stats],
        hero_winrates=[stats_line.winrate * 100 for stats_line in top_stats],
        hero_games=[stats_line.games for stats_line in top_stats],
    )
