"""Three groups of commands: player statistics, counter picks and app infrastructure."""

from cli.command import Command, CommandStrategy
from cli.errors import CommandError, ExitRequested
from cli.graphics import Table
from cli.renderers import advantage_text, percent
from core import ATTRIBUTES, ROLES, TEAMS, looks_like_id, parse_steam_id, roles, traits


def positive_number(text, default=None):
    if text is None or text is True:
        return default
    if not str(text).isdigit() or int(text) < 1:
        raise CommandError(f"'{text}' is not a positive number.")
    return int(text)


def split_names(args):
    """'pudge axe' or 'crystal maiden, axe' -> hero names. With commas a name can have spaces."""
    text = " ".join(args.positional)
    if "," in text:
        return [name.strip() for name in text.split(",") if name.strip()]
    return list(args.positional)


def print_counters(cli, session, count=10):
    picks = session.suggestions(count)
    enemies = ", ".join(hero.name for hero in session.heroes("enemies"))
    role = session.lineup.role
    cli.print(cli.style.bold(f"Best picks against {enemies}" + (f", role {role}" if role else "")))
    if not picks:
        cli.info("No free hero plays this role.")
    for number, pick in enumerate(picks, start=1):
        cli.print(f"{number:>2}. {pick.render()}")


class PlayerCommands(CommandStrategy):
    title = "Player"

    def __init__(self, cli, players, pool):
        self.players = players
        self.pool = pool
        super().__init__(cli)

    def register_commands(self):
        self.register_command(Command("player", "player [steam id or nickname] [--refresh]",
                                      "matches, winrate, KDA and top heroes", self.player))
        self.register_command(Command("search", "search <nickname>", "find players by nickname", self.search, 1))
        self.register_command(Command("recent", "recent", "players you looked up before", self.recent))

    def player(self, args):
        text = " ".join(args.positional) or self.cli.ask("Steam ID or nickname: ")
        if text.strip() and not looks_like_id(text):
            account_id = self.choose(self.show_hits(text))
            if account_id is None:
                return
        else:
            account_id = parse_steam_id(text)
        self.cli.info("Asking OpenDota...")
        player = self.players.player(account_id, refresh=bool(args.option("refresh")))
        self.cli.display(player)

    def search(self, args):
        self.show_hits(" ".join(args.positional))
        self.cli.info("Open one with 'player <id>'.")

    def show_hits(self, nickname):
        hits = self.players.search(nickname)
        table = Table(["", "Nickname", "ID", "Last match"], right_aligned=[0, 2])
        for number, hit in enumerate(hits, start=1):
            table.add_row(f"{number}.", hit.name, hit.account_id, hit.last_match or "-")
        self.cli.print(table.render(self.cli.style))
        return hits

    def choose(self, hits):
        """Asks which of the found players to open; one found player is opened at once."""
        if len(hits) == 1:
            return hits[0].account_id
        while True:
            answer = self.cli.ask(f"Number of the player [1-{len(hits)}, empty = none]: ")
            if not answer:
                return None
            if answer.isdigit() and 1 <= int(answer) <= len(hits):
                return hits[int(answer) - 1].account_id
            self.cli.error(f"Write a number from 1 to {len(hits)}.")

    def recent(self, args):
        players = self.players.recent()
        if not players:
            self.cli.info("No players yet, try 'player <steam id>'.")
            return
        for account_id, name in players:
            self.cli.print(f"{account_id:>12}  {name}")


class CounterCommands(CommandStrategy):
    title = "Counters"

    def __init__(self, cli, session, matchups, portraits=None):
        self.session = session
        self.pool = session.pool
        self.matchups = matchups
        self.portraits = portraits
        super().__init__(cli)

    def register_commands(self):
        self.register_command(Command("counters", "counters [heroes] [--role=R] [--count=N]",
                                      "best heroes against the enemies", self.counters))
        self.register_command(Command("enemy", "enemy <heroes>", "add enemy heroes", self.add_to("enemies"), 1))
        self.register_command(Command("ally", "ally <heroes>", "add heroes of your team", self.add_to("allies"), 1))
        self.register_command(Command("remove", "remove <hero>", "take a hero out of the lineup", self.remove, 1))
        self.register_command(Command("role", "role <carry|mid|offlane|support|any>", "role you are looking for",
                                      self.role, 1))
        self.register_command(Command("lineup", "lineup", "enemies, allies and role", self.show_lineup))
        self.register_command(Command("clear", "clear", "empty the lineup", self.clear))
        self.register_command(Command("heroes", "heroes [--role=R] [--attr=A]", "all heroes, can filter",
                                      self.heroes))
        self.register_command(Command("hero", "hero <name>", "roles, winrate, counters, portrait", self.hero, 1))

    def counters(self, args):
        if args.option("role") is not None:
            self.session.set_role(args.option("role"))
        names = split_names(args)
        asked = not names and not self.session.lineup.enemies
        if asked:
            names = self.cli.ask("Enemy heroes, 1 to 5, with commas: ").split(",")
        if names:
            self.set_enemies(names)
        if asked and args.option("role") is None:
            self.ask_role()
        count = positive_number(args.option("count"), 10)
        print_counters(self.cli, self.session, count)

    def set_enemies(self, names):
        enemies = self.session.picker.heroes(names, 5, "enemies")
        if not enemies:
            raise CommandError("Write at least one enemy hero.")
        old = self.session.lineup.enemies
        self.session.lineup.enemies = []
        try:
            for hero in enemies:
                self.session.add("enemies", hero)
        except ValueError:
            self.session.lineup.enemies = old  # a hero that is also an ally
            raise

    def ask_role(self):
        while True:
            try:
                self.session.set_role(self.cli.ask("Role [carry/mid/offlane/support, empty = any]: "))
                return
            except ValueError as error:
                self.cli.error(str(error))

    def add_to(self, team):
        def action(args):
            heroes = [self.pool.find(name) for name in split_names(args)]
            for hero in heroes:
                self.session.add(team, hero)
            self.cli.success(f"Added to {team}: {', '.join(hero.name for hero in heroes)}.")
            if self.session.lineup.enemies:
                print_counters(self.cli, self.session)
        return action

    def remove(self, args):
        hero = self.pool.find(" ".join(args.positional))
        team = self.session.remove(hero)
        self.cli.success(f"{hero.name} is out of {team}.")

    def role(self, args):
        self.session.set_role(args.get(0))
        self.cli.success(f"Role: {self.session.lineup.role or 'any'}.")
        if self.session.lineup.enemies:
            print_counters(self.cli, self.session)

    def show_lineup(self, args):
        for team in TEAMS:
            names = ", ".join(hero.name for hero in self.session.heroes(team))
            self.cli.print(f"{team.title():<8} {names or self.cli.style.dim('-')}")
        self.cli.print(f"{'Role':<8} {self.session.lineup.role or 'any'}")

    def clear(self, args):
        self.session.clear()
        self.cli.success("The lineup is empty.")

    def heroes(self, args):
        attribute = args.option("attr")
        if attribute and attribute not in ATTRIBUTES:
            raise CommandError(f"Attribute is one of: {', '.join(ATTRIBUTES)}.")
        heroes = self.pool.filter(args.option("role"), attribute)
        if not heroes:
            self.cli.info("No heroes like that.")
            return
        table = Table(["Hero", "Attr", "Attack", "Roles", "Winrate", "Traits"], right_aligned=[4])
        for hero in heroes:
            table.add_row(hero.name, self.cli.style.attribute(hero.attribute), hero.attack_type,
                          ", ".join(roles(hero)), percent(hero.winrate), ", ".join(traits(hero)))
        self.cli.print(table.render(self.cli.style))
        self.cli.info(f"{len(heroes)} heroes")

    def hero(self, args):
        hero = self.pool.find(" ".join(args.positional))
        self.cli.display(hero)
        self.cli.print()
        for title, column, rows in (
            (f"Good against {hero.name}", "Advantage", self.matchups.counters_of(hero.id)),
            (f"{hero.name} is good against", "Advantage", self.matchups.good_against(hero.id)),
            (f"{hero.name} works well with", "Synergy", self.matchups.best_allies(hero.id)),
        ):
            table = Table(["Hero", column], right_aligned=[1])
            for other_id, value in rows:
                table.add_row(self.pool.get(other_id).name, advantage_text(value))
            self.cli.print(self.cli.style.bold(title))
            self.cli.print(table.render(self.cli.style))
            self.cli.print()
        if self.portraits is None:
            self.cli.print(f"Portrait: {hero.image_url or '-'}")
            return
        try:
            path = self.portraits.portrait(hero)
        except ConnectionError as error:
            self.cli.print(f"Portrait: {hero.image_url} (not downloaded: {error})")
            return
        self.cli.print(f"Portrait: {path or '-'}")


def download_patch_stats(cli, source):
    cli.info("Downloading Divine+ matches of the current patch from OpenDota, it takes about 10 seconds...")
    try:
        patch, matches = source.download_patch_stats(cli.progress)
    except ConnectionError:
        cli.print()  # the error goes under the progress bar, not after it
        raise
    cli.success(f"Patch {patch}: {matches:,} Divine+ matches.")


class SystemCommands(CommandStrategy):
    title = "System"

    def __init__(self, cli, session, source, matchups, portraits=None):
        self.session = session
        self.source = source
        self.matchups = matchups
        self.portraits = portraits
        super().__init__(cli)

    def register_commands(self):
        self.register_command(Command("refresh", "refresh", "download fresh stats of the current patch",
                                      self.refresh))
        self.register_command(Command("portraits", "portraits [--again]", "download pictures of all heroes",
                                      self.download_portraits))
        self.register_command(Command("save", "save <name>", "save the lineup", self.save, 1))
        self.register_command(Command("load", "load [name]", "load a lineup (default: the last one)", self.load))
        self.register_command(Command("saves", "saves", "list of saves", self.saves))
        self.register_command(Command("help", "help", "this list", self.help))
        self.register_command(Command("exit", "exit", "save the lineup and quit", self.exit))

    def refresh(self, args):
        if hasattr(self.source, "download_patch_stats"):
            download_patch_stats(self.cli, self.source)
        count = self.session.pool.refresh()
        self.matchups.clear()
        self.cli.success(f"Stats of {count} heroes are up to date.")

    def download_portraits(self, args):
        if self.portraits is None:
            raise CommandError("Portraits are not available here.")
        if args.option("again"):
            self.portraits.clear()
        heroes = self.session.pool.all()
        if not self.portraits.missing(heroes) and not self.portraits.missing_icons():
            self.cli.info(f"All portraits are already in {self.portraits.root}")
            return
        self.cli.info("Downloading hero portraits...")
        try:
            count = self.portraits.download_all(heroes, self.cli.progress)
        except ConnectionError:
            self.cli.print()
            raise
        self.cli.success(f"{count} portraits saved to {self.portraits.root}")

    def save(self, args):
        name = " ".join(args.positional)
        self.session.save(name)
        self.cli.success(f"Saved as '{name}'.")

    def load(self, args):
        name = " ".join(args.positional) or "last"
        self.session.load(name)
        self.cli.success(f"Loaded '{name}'.")
        if self.session.lineup.enemies:
            print_counters(self.cli, self.session)

    def saves(self, args):
        names = self.session.save_names()
        if names:
            self.cli.print(", ".join(names))
        else:
            self.cli.info("No saves yet.")

    def help(self, args):
        for strategy in self.cli.strategies:
            self.cli.print(self.cli.style.bold(strategy.title))
            for command in strategy.commands:
                self.cli.print(f"  {command.usage:<42}{command.summary}")
        self.cli.print()
        self.cli.info(f"Roles: {', '.join(ROLES)}. Heroes with spaces go with commas: "
                      "counters crystal maiden, axe")

    def exit(self, args):
        raise ExitRequested
