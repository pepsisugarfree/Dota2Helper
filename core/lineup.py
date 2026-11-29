from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from core.counter_picker import MAX_ALLIES, MAX_ENEMIES
from core.positions import parse_role

AUTOSAVE = "last"
TEAMS = {"enemies": MAX_ENEMIES, "allies": MAX_ALLIES}


class SaveStore(ABC):
    @abstractmethod
    def save(self, name, data):
        pass

    @abstractmethod
    def load(self, name):
        """The saved data or None."""

    @abstractmethod
    def names(self):
        pass


@dataclass
class Lineup:
    """What is known about the draft: enemy heroes, your team and the role you want."""

    enemies: list = field(default_factory=list)  # hero ids
    allies: list = field(default_factory=list)
    role: str = None

    def taken(self):
        return self.enemies + self.allies

    def is_empty(self):
        return not self.taken()

    def to_dict(self):
        return {"enemies": list(self.enemies), "allies": list(self.allies), "role": self.role}

    @classmethod
    def from_dict(cls, data):
        return cls(list(data.get("enemies", [])), list(data.get("allies", [])), data.get("role"))


class CounterSession:
    """The lineup the user is filling in, with saves of lineups.

    The last lineup is saved on exit as 'last' and opened on the next start."""

    def __init__(self, pool, picker, store):
        self.pool = pool
        self.picker = picker
        self.store = store
        self.lineup = Lineup()

    def add(self, team, hero):
        if team not in TEAMS:
            raise ValueError(f"Team is one of: {', '.join(TEAMS)}.")
        if hero.id in self.lineup.taken():
            raise ValueError(f"{hero.name} is already in the lineup.")
        heroes = getattr(self.lineup, team)
        if len(heroes) >= TEAMS[team]:
            raise ValueError(f"There can be {TEAMS[team]} {team} at most.")
        heroes.append(hero.id)

    def remove(self, hero):
        for team in TEAMS:
            heroes = getattr(self.lineup, team)
            if hero.id in heroes:
                heroes.remove(hero.id)
                return team
        raise ValueError(f"{hero.name} is not in the lineup.")

    def clear(self):
        self.lineup = Lineup(role=self.lineup.role)

    def set_role(self, text):
        self.lineup.role = parse_role(text)

    def heroes(self, team):
        return [self.pool.get(hero_id) for hero_id in getattr(self.lineup, team) if self._known(hero_id)]

    def _known(self, hero_id):
        try:
            self.pool.get(hero_id)
            return True
        except KeyError:
            return False  # a hero that is gone from the hero list after a refresh

    def suggestions(self, count=10):
        return self.picker.suggest(self.heroes("enemies"), self.lineup.role, self.heroes("allies"), count)

    def save(self, name):
        name = name.strip()
        if not name:
            raise ValueError("Write a name for the save.")
        if any(char in name for char in '\\/:*?"<>|'):
            raise ValueError("A save name can't have \\ / : * ? \" < > |.")
        self.store.save(name, self.lineup.to_dict())

    def load(self, name):
        data = self.store.load(name)
        if data is None:
            raise LookupError(f"No save '{name}'.")
        self.lineup = Lineup.from_dict(data)

    def save_names(self):
        return self.store.names()

    def autosave(self):
        if not self.lineup.is_empty():
            self.store.save(AUTOSAVE, self.lineup.to_dict())

    def restore(self):
        """Opens the last lineup; True if there was one."""
        if AUTOSAVE not in self.store.names():
            return False
        self.load(AUTOSAVE)
        return True
