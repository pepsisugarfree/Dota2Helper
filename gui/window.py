import queue
import re
import threading
import tkinter as tk

from app import App
from cli.facade import USER_ERRORS
from gui.console import WindowConsole
from gui.counters_page import CountersPage
from gui.pages import HeroesPage, HeroPage
from gui.player_page import PlayerPage
from gui.view_models import hero_cards
from gui.widgets import DEEP, GOLD, MIDNIGHT, MUTED, SMALL_FONT, TITLE, Images, RoundButton, apply_theme, label

POLL_MS = 40
PROGRESS = re.compile(r"(\d+)/(\d+)\s*$")


class MainWindow(tk.Tk):
    """A bar with the pages on top and one page under it: the player, the counter
    picks, the hero cards or one hero. No pop-up windows.

    Downloads (the stats on the first start, a player, the portraits) run in a
    background thread so the window doesn't freeze. tkinter may only be used
    from the main thread, so the thread puts its results into a queue and the
    window takes them out every 40 ms."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.console = app.cli.console
        self.results = queue.Queue()
        self.images = Images()
        self.busy = False
        self.closed = False
        self._cards = None

        self.title("Dota 2 Helper")
        self.geometry("1500x960")
        self.minsize(1400, 900)
        try:
            self.state("zoomed")  # the whole screen on Windows
        except tk.TclError:
            pass
        apply_theme(self)

        bar = tk.Frame(self, background=MIDNIGHT)
        bar.pack(fill="x")
        label(bar, "DOTA 2 HELPER", TITLE, GOLD).pack(side="left", padx=(18, 24), pady=10)
        self.nav = {}
        for key, text in (("player", "Player"), ("counters", "Counter picks"), ("heroes", "Heroes"),
                          ("hero", "Hero")):
            button = RoundButton(bar, text, lambda key=key: self.show(key), kind="ghost", height=32)
            button.pack(side="left", padx=(0, 6))
            self.nav[key] = button
        self.nav["hero"].pack_forget()
        self.status = label(bar, "", SMALL_FONT, MUTED)
        self.status.pack(side="right", padx=18)

        pages = tk.Frame(self, background=DEEP)
        pages.pack(fill="both", expand=True)
        pages.rowconfigure(0, weight=1)
        pages.columnconfigure(0, weight=1)
        self.player_page = PlayerPage(pages, self)
        self.counters_page = CountersPage(pages, self)
        self.heroes_page = HeroesPage(pages, self)
        self.hero_page = HeroPage(pages, self)
        self.pages = {"player": self.player_page, "counters": self.counters_page, "heroes": self.heroes_page,
                      "hero": self.hero_page}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self.current = None
        self.show("counters")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(POLL_MS, self.poll)
        self.player_page.load()
        # the stats don't block the player page: a player can be looked up meanwhile
        self.in_background(lambda: app.start(update=False), lambda result: self.started(), self.start_failed,
                           block=False)

    def show(self, key):
        self.current = key
        self.pages[key].tkraise()
        for name, button in self.nav.items():
            button.configure_button(kind="gold" if name == key else "ghost")

    def in_background(self, work, done, failed=None, block=True):
        """Runs work() in a thread; done(result) or failed(error) are called in the main thread.
        block turns off the buttons of the player page until it is done."""
        if block:
            self.busy = True
            self.set_busy(True)

        def run():
            try:
                result = work()
            except USER_ERRORS as error:
                self.results.put((failed, error, block))
            except Exception as error:
                error = RuntimeError(f"Something went wrong ({type(error).__name__}: {error}).")
                self.results.put((failed, error, block))
            else:
                self.results.put((done, result, block))

        threading.Thread(target=run, daemon=True).start()

    def set_busy(self, busy):
        self.player_page.set_busy(busy)

    def poll(self):
        """Takes what the background threads said and shows it."""
        try:
            self.show_messages()
        finally:
            # even after a bug in the window the messages must keep coming
            if not self.closed:
                self.after(POLL_MS, self.poll)

    def show_messages(self):
        for message in self.console.take():
            if message[0] == "text":
                self.show_status(message[1])
            elif message[0] == "ask":
                message[2].put(None)  # the window asks nothing through the console
            elif message[0] == "portraits":
                self.status.configure(text=f"Downloading portraits {message[1]}/{message[2]}...")
            elif message[0] == "portraits done":
                self.status.configure(text=message[1])
                self._cards = None
                self.reload()
        while True:
            try:
                callback, value, block = self.results.get_nowait()
            except queue.Empty:
                break
            if block:
                self.busy = False
                self.set_busy(False)
            if callback is not None:
                callback(value)

    def show_status(self, text):
        """Messages of the start (downloading the stats) go to the bar on top."""
        text = text.replace("\r", "").strip()
        found = PROGRESS.search(text)
        if text.startswith("[") and found:
            text = f"Downloading match stats {found.group(1)}/{found.group(2)}..."
        if text:
            self.status.configure(text=text)

    def started(self):
        self.reload()
        self.download_portraits()
        self.in_background(self.app.update_stats, self.stats_updated, block=False)

    def stats_updated(self, changed):
        """Fresh stats came in the background: the counter picks are counted again."""
        if changed:
            self._cards = None
            self.reload()
            patch, matches = self.app.source.patch_info()
            self.status.configure(text=f"Stats of patch {patch} updated, {matches:,} Divine+ matches.")

    def start_failed(self, error):
        self.status.configure(text=f"Error: {error}")

    def cards(self):
        if self._cards is None:
            self._cards = hero_cards(self.app.pool, self.app.portraits)
        return self._cards

    def reload(self):
        try:
            self.counters_page.load()
            self.heroes_page.load()
        except USER_ERRORS as error:
            self.status.configure(text=f"Error: couldn't load the heroes: {error}")

    def download_portraits(self):
        """Pictures that are not in the folder yet are downloaded while the user works."""
        portraits = self.app.portraits
        if portraits is None:
            return
        try:
            heroes = self.app.pool.all()
        except USER_ERRORS:
            return
        if not portraits.missing(heroes) and not portraits.missing_icons():
            return

        def run():
            try:
                count = portraits.download_all(heroes, lambda done, total: self.console.post("portraits", done, total))
                self.console.post("portraits done", f"{count} portraits downloaded.")
            except ConnectionError as error:
                self.console.post("portraits done", f"Couldn't download the portraits: {error}")

        threading.Thread(target=run, daemon=True).start()

    def open_hero(self, hero_id):
        hero = self.app.pool.get(hero_id)
        self.hero_page.show(hero)
        self.nav["hero"].configure_button(text=hero.name)
        self.nav["hero"].configure(width=self.nav["hero"].font.measure(hero.name) + 32)
        self.nav["hero"].pack(side="left", padx=(0, 6))
        self.show("hero")

    def icon_path(self, attribute):
        """The downloaded icon of an attribute or None."""
        return self.app.portraits.cached_icon(attribute) if self.app.portraits is not None else None

    def show_heroes(self):
        self.show("heroes")

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.app.autosave()
        except USER_ERRORS:
            pass
        self.destroy()


def run_gui(data_dir):
    app = App(WindowConsole(), data_dir, colors=False)
    MainWindow(app).mainloop()
