from dataclasses import dataclass, field

from core.rendering import Renderable

MAX_ENEMIES = 5
MAX_ALLIES = 4
STRONG = 0.005  # +0.5% against a hero is worth naming in the explanation


@dataclass(eq=False)
class CounterPick(Renderable):
    hero: object
    against: list  # [(enemy hero, advantage)]
    allies: list = field(default_factory=list)  # [(ally hero, synergy)]

    @property
    def advantage(self):
        return sum(value for _, value in self.against)

    @property
    def synergy(self):
        return sum(value for _, value in self.allies)

    @property
    def total(self):
        return self.advantage + self.synergy

    def strong_against(self):
        """Enemies this hero is really good against, the best first."""
        good = [(enemy, value) for enemy, value in self.against if value >= STRONG]
        return sorted(good, key=lambda pair: pair[1], reverse=True)

    def explanation(self):
        good = self.strong_against()
        if not good:
            return "no big counter, but no bad matchup either"
        return "strong against " + ", ".join(f"{enemy.name} {value * 100:+.1f}%" for enemy, value in good)


class CounterPicker:
    """Finds heroes with the biggest total advantage against the enemy team.

    For every hero that is still free: the advantage against each enemy is
    added up (see Matchups.advantage). Heroes of your own team add their
    synergy, so the pick also fits the team. Heroes that are already taken
    are left out, and a role keeps only the heroes that play it."""

    def __init__(self, pool, matchups):
        self.pool = pool
        self.matchups = matchups

    def heroes(self, names, limit, what):
        """Names -> heroes, each once; a name that is not a hero is an error."""
        heroes = []
        for name in names:
            name = name.strip()
            if not name:
                continue
            hero = self.pool.find(name)
            if hero in heroes:
                raise ValueError(f"{hero.name} is written twice.")
            heroes.append(hero)
        if len(heroes) > limit:
            raise ValueError(f"There can be {limit} {what} at most.")
        return heroes

    def suggest(self, enemies, role=None, allies=(), count=10):
        if not enemies:
            raise ValueError("Choose at least one enemy hero.")
        if len(enemies) > MAX_ENEMIES:
            raise ValueError(f"There can be {MAX_ENEMIES} enemies at most.")
        if len(allies) > MAX_ALLIES:
            raise ValueError(f"There can be {MAX_ALLIES} allies at most.")
        taken = {hero.id for hero in (*enemies, *allies)}
        if len(taken) < len(enemies) + len(allies):
            raise ValueError("One hero can't be in both teams.")

        self.matchups.load(hero.id for hero in enemies)
        for ally in allies:
            self.matchups.ally_table(ally.id)
        picks = []
        for hero in self.pool.filter(role):
            if hero.id in taken:
                continue
            against = [(enemy, self.matchups.advantage(hero.id, enemy.id)) for enemy in enemies]
            friends = [(ally, self.matchups.synergy(hero.id, ally.id)) for ally in allies]
            picks.append(CounterPick(hero, against, friends))
        picks.sort(key=lambda pick: pick.total, reverse=True)
        return picks[:count]
