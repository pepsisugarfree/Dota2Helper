from pathlib import Path

from cli import CLI, Style
from cli.facade import USER_ERRORS
from cli.renderers import CounterPickRenderer, HeroRenderer, PlayerRenderer
from cli.strategies import CounterCommands, PlayerCommands, SystemCommands, download_patch_stats
from core import CounterPick, CounterPicker, CounterSession, Hero, HeroPool, Matchups, Player
from data import CachedHeroSource, CachedPlayerSource, JsonFiles, JsonSaveStore, OpenDotaClient, PortraitCache

DEFAULT_DATA_DIR = Path.home() / ".dota2helper"


class App:
    """Puts the layers together: data -> core -> console interface."""

    def __init__(self, console, data_dir=DEFAULT_DATA_DIR, colors=True, source=None, players=None,
                 portraits=None):
        data_dir = Path(data_dir)
        if source is None:
            client = OpenDotaClient()
            source = CachedHeroSource(client, JsonFiles(data_dir / "cache"))
            players = CachedPlayerSource(client, JsonFiles(data_dir / "players"))
            portraits = PortraitCache(client, data_dir / "images")
        self.source = source
        self.players = players
        self.portraits = portraits
        self.pool = HeroPool(source)
        self.matchups = Matchups(source, self.pool)
        self.picker = CounterPicker(self.pool, self.matchups)
        self.session = CounterSession(self.pool, self.picker, JsonSaveStore(JsonFiles(data_dir / "saves")))

        style = Style(colors)
        Hero.use_renderer(HeroRenderer(style))
        Player.use_renderer(PlayerRenderer(style, self.pool))
        CounterPick.use_renderer(CounterPickRenderer(style))

        self.cli = CLI(console, style)
        self.cli.prompt = lambda: "helper> "
        self.cli.use_strategy(PlayerCommands(self.cli, players, self.pool))
        self.cli.use_strategy(CounterCommands(self.cli, self.session, self.matchups, portraits))
        self.cli.use_strategy(SystemCommands(self.cli, self.session, source, self.matchups, portraits))

    def start(self, update=True):
        """Downloads the match stats on the first start (or fresh ones when they
        are outdated) and opens the last lineup. The window updates the stats
        later in the background, so it gives update=False."""
        source = self.source
        if hasattr(source, "has_patch_stats"):
            try:
                if not source.has_patch_stats():
                    download_patch_stats(self.cli, source)
                elif update:
                    self.update_stats()
                patch, matches = source.patch_info()
                self.cli.info(f"Stats of patch {patch}, {matches:,} Divine+ matches.")
            except USER_ERRORS as error:
                self.cli.error(f"Couldn't download the stats: {error}. Try 'refresh' later.")
        try:
            if self.session.restore():
                self.cli.info("The last lineup is open.")
        except USER_ERRORS as error:
            self.cli.error(f"Couldn't open the last lineup: {error}")

    def update_stats(self):
        """Downloads fresh stats if a new patch is out or they are old. True if they changed."""
        reason = self.source.outdated() if hasattr(self.source, "outdated") else None
        if reason is None:
            return False
        self.cli.info(f"{reason}, downloading fresh stats...")
        try:
            download_patch_stats(self.cli, self.source)
            self.pool.refresh()  # a new patch can bring new heroes and new winrates
        except USER_ERRORS as error:
            self.cli.error(f"Couldn't update the stats: {error}. The old ones are used.")
            return False
        self.matchups.clear()
        return True

    def autosave(self):
        self.session.autosave()

    def run(self):
        self.start()
        self.cli.info("Dota 2 Helper. Try 'player <steam id or nickname>' or 'counters pudge, axe'; "
                      "'help' lists all commands.")
        self.cli.run()
        self.autosave()
        self.cli.info("Bye!")

    def run_once(self, line):
        """Runs one command given in the program arguments."""
        self.start()
        try:
            self.cli.exec_command(line)
        except USER_ERRORS as error:
            self.cli.error(str(error))
            return 1
        except (EOFError, KeyboardInterrupt):
            # the command asked something, but the input is closed or Ctrl+C was pressed
            self.cli.print()
            return 1
        self.autosave()
        return 0
