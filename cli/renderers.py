"""Renderers for the core objects. The core only knows the Renderer interface."""

from datetime import datetime

from cli.graphics import Table, bar
from core import ATTRIBUTES, LANE_ROLES, POSITIONS, Renderer, position_shares, roles, traits
from core.hero_notes import support_share
from core.positions import lane_shares


def percent(value):
    return f"{value * 100:.1f}%"


def advantage_text(value):
    return f"{value * 100:+.1f}%"


def hero_name(pool, hero_id):
    try:
        return pool.get(hero_id).name
    except KeyError:
        return f"Hero #{hero_id}"  # a hero that is newer than the hero list


class HeroRenderer(Renderer):
    def __init__(self, style):
        self.style = style

    def render(self, hero):
        s = self.style
        attribute = s.attribute(hero.attribute, ATTRIBUTES.get(hero.attribute, hero.attribute))
        lines = [
            f"{s.bold(hero.name)}  ({attribute}, {hero.attack_type})",
            f"Roles: {', '.join(roles(hero))}",
            f"Traits: {', '.join(traits(hero)) or '-'}",
            f"Winrate this patch: {percent(hero.winrate)} in {hero.games:,} Divine+ games",
        ]
        shares = lane_shares(hero)
        if shares:
            safe, mid, off = shares
            lines.append(f"Lanes: safe {percent(safe)}, mid {percent(mid)}, off {percent(off)}; "
                         f"played as support ~{support_share(hero) * 100:.0f}%")
        else:
            lines.append("Lanes: not enough games yet, the hero can be anything")
        lines += ["", "Positions (guessed part of games):"]
        for position, share in position_shares(hero).items():
            lines.append(f"  {position} {POSITIONS[position]:<8} {s.dim(bar(share, 1, 20))} {share * 100:>3.0f}%")
        return "\n".join(lines)


class PlayerRenderer(Renderer):
    """Summary, top heroes and the last matches of a player."""

    def __init__(self, style, pool):
        self.style = style
        self.pool = pool

    def render(self, player):
        s = self.style
        kills, deaths, assists = player.averages()
        lines = [
            f"{s.bold(player.name)}  (ID {player.account_id}, {player.rank})",
            f"Matches: {player.games:,}   Winrate: {percent(player.winrate)} "
            f"({player.wins:,} W / {player.losses:,} L)",
            f"Last {len(player.matches)} matches: {player.recent_wins} wins, average KDA {player.average_kda:.2f} "
            f"({kills:.1f} / {deaths:.1f} / {assists:.1f})",
            "",
            s.bold("Top heroes"),
        ]
        top = Table(["Hero", "Games", "Winrate", ""], right_aligned=[1, 2])
        for stats in player.top_heroes():
            top.add_row(hero_name(self.pool, stats.hero_id), stats.games, percent(stats.winrate),
                        s.dim(bar(stats.winrate, 1, 20)))
        lines.append(top.render(s) if player.top_heroes() else s.dim("No heroes played."))

        lines += ["", s.bold("Last matches")]
        if not player.matches:
            lines.append(s.dim("No recent matches."))
            return "\n".join(lines)
        table = Table(["Date", "Hero", "Result", "K/D/A", "KDA", "Lane", "Time"], right_aligned=[4, 6])
        for match in player.matches:
            date = datetime.fromtimestamp(match.start_time).strftime("%d.%m %H:%M") if match.start_time else "-"
            table.add_row(date, hero_name(self.pool, match.hero_id), s.result(match.won), match.score,
                          f"{match.kda:.1f}", LANE_ROLES.get(match.lane_role, "-"), match.duration_text)
        lines.append(table.render(s))
        return "\n".join(lines)


class CounterPickRenderer(Renderer):
    """One line of the counter pick list: total, the roles and why."""

    def __init__(self, style):
        self.style = style

    def render(self, pick):
        s = self.style
        text = f"{pick.hero.name} {s.signed(pick.total, advantage_text(pick.total))} ({', '.join(roles(pick.hero))})"
        lines = [text, "    " + pick.explanation()]
        if pick.allies:
            lines.append(f"    synergy with your team {advantage_text(pick.synergy)}")
        return "\n".join(lines)
