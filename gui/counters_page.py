import tkinter as tk
from tkinter import ttk

from cli.facade import USER_ERRORS
from core import ROLES, TEAMS
from gui.hero_views import HeroGrid
from gui.view_models import counter_lines, hero_states
from gui.widgets import (BOLD, CARD, CARD_HOVER, DEEP, FIELD, FONT, GOLD, HEADER, LINE, MUTED, PANEL, SMALL_FONT,
                         TEAM_COLORS, TEXT, TITLE, PillGroup, RoundButton, RoundFrame, height_of, label, round_rect)

SLOT = 72
TEAM_TITLES = {"enemies": "Enemy team", "allies": "Your team"}
TEAM_COLORS_BY_TEAM = {"enemies": TEAM_COLORS["dire"], "allies": TEAM_COLORS["radiant"]}
SLOTS = {"enemies": 5, "allies": 4}
ROW_HEIGHT = 58


class LineupStrip(tk.Canvas):
    """The heroes of one team as pictures with empty places; a click on a hero takes it out."""

    def __init__(self, parent, images, team, on_remove):
        self.team = team
        self.slots = SLOTS[team]
        width = SLOT
        self.slot_width = width
        self.slot_height = height_of(width)
        super().__init__(parent, background=parent.cget("background"), highlightthickness=0,
                         width=self.slots * (width + 6), height=self.slot_height + 20)
        self.images = images
        self.on_remove = on_remove
        self.heroes = []
        self.bind("<Button-1>", self._clicked)

    def show(self, heroes):
        """heroes: [(hero_id, name, portrait)]"""
        self.heroes = heroes
        self.delete("all")
        width, height = self.slot_width, self.slot_height
        for index in range(self.slots):
            x = index * (width + 6)
            if index < len(heroes):
                hero_id, name, portrait = heroes[index]
                picture = self.images.small(portrait, width)
                self.create_image(x, 0, image=picture, anchor="nw")
                self.create_rectangle(x, height - 3, x + width, height, fill=TEAM_COLORS_BY_TEAM[self.team],
                                      outline="")
                short = name if len(name) <= 11 else name[:10] + "."
                self.create_text(x + width / 2, height + 10, text=short, fill=TEXT, font=SMALL_FONT)
            else:
                self.create_rectangle(x, 0, x + width - 1, height - 1, fill=DEEP, outline=LINE)
        self.configure(cursor="hand2" if heroes else "")

    def _clicked(self, event):
        index = int(event.x // (self.slot_width + 6))
        if 0 <= index < len(self.heroes):
            self.on_remove(self.heroes[index][0])


class AutoEntry(ttk.Entry):
    """A text field that shows matching hero names under it. Enter or a click takes a name."""

    def __init__(self, parent, page, complete, on_choose, **options):
        self.text = tk.StringVar()
        super().__init__(parent, textvariable=self.text, **options)
        self.complete = complete
        self.on_choose = on_choose
        self.list = tk.Listbox(page, height=6, font=FONT, activestyle="none", borderwidth=0, highlightthickness=1,
                               highlightbackground=GOLD, background=FIELD, foreground=TEXT,
                               selectbackground=CARD_HOVER, selectforeground=TEXT)
        self.list.bind("<ButtonRelease-1>", lambda e: self.choose())
        self.text.trace_add("write", lambda *args: self.update_list())
        self.bind("<Return>", lambda e: self.choose())
        self.bind("<Down>", lambda e: self.move(1))
        self.bind("<Up>", lambda e: self.move(-1))
        self.bind("<Escape>", lambda e: self.hide())
        self.bind("<FocusOut>", lambda e: self.after(150, self.hide))

    def update_list(self):
        names = self.complete(self.text.get())
        self.list.delete(0, "end")
        if not names:
            self.hide()
            return
        for name in names:
            self.list.insert("end", name)
        self.list.selection_set(0)
        self.list.configure(height=len(names))
        self.list.place(in_=self, relx=0, rely=1, y=2, relwidth=1)
        self.list.lift()

    def move(self, step):
        if not self.list.size():
            return
        selection = self.list.curselection()
        index = min(max((selection[0] if selection else -1) + step, 0), self.list.size() - 1)
        self.list.selection_clear(0, "end")
        self.list.selection_set(index)
        self.list.see(index)

    def choose(self):
        selection = self.list.curselection()
        name = self.list.get(selection[0]) if selection else self.text.get().strip()
        if name:
            self.on_choose(name)

    def hide(self):
        self.list.place_forget()

    def clear(self):
        self.text.set("")
        self.hide()


class CounterRows(tk.Canvas):
    """Top counter picks in two columns: picture, name, roles, why, and the total advantage."""

    def __init__(self, parent, images, on_click):
        super().__init__(parent, background=parent.cget("background"), highlightthickness=0, height=5 * ROW_HEIGHT)
        self.images = images
        self.on_click = on_click
        self.lines = []
        self.hover = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Motion>", lambda e: self._set_hover(self.index_at(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Button-1>", self._clicked)

    def show(self, lines):
        self.lines = lines
        self.draw()

    def column_width(self):
        return (max(self.winfo_width(), 400) - 12) // 2

    def draw(self):
        self.delete("all")
        width = self.column_width()
        why_font = SMALL_FONT
        for index, line in enumerate(self.lines):
            x = (index // 5) * (width + 12)
            y = (index % 5) * ROW_HEIGHT
            round_rect(self, x, y, x + width, y + ROW_HEIGHT - 6, 8, fill=CARD_HOVER if index == self.hover else CARD)
            picture = self.images.small(line.portrait, 64)
            self.create_image(x + 8, y + (ROW_HEIGHT - 6 - 36) // 2, image=picture, anchor="nw")
            left = x + 84
            self.create_text(left, y + 13, text=f"{index + 1}. {line.name}", anchor="w", fill=TEXT, font=BOLD)
            self.create_text(x + width - 12, y + 13, text=line.total, anchor="e", font=BOLD,
                             fill=TEAM_COLORS["radiant"] if line.good else TEAM_COLORS["dire"])
            self.create_text(left, y + 30, text=line.roles, anchor="w", fill=GOLD, font=why_font)
            why = line.why
            room = width - 96
            while len(why) > 10 and self._measure(why) > room:
                why = why[:-6] + "..."
            self.create_text(left, y + 44, text=why, anchor="w", fill=MUTED, font=why_font)

    def _measure(self, text):
        item = self.create_text(0, -100, text=text, font=SMALL_FONT, anchor="w")
        x1, _, x2, _ = self.bbox(item)
        self.delete(item)
        return x2 - x1

    def index_at(self, x, y):
        width = self.column_width()
        column, inside_x = divmod(int(x), width + 12)
        row, inside_y = divmod(int(y), ROW_HEIGHT)
        index = column * 5 + row
        if column > 1 or inside_x > width or inside_y > ROW_HEIGHT - 6 or index >= len(self.lines):
            return None
        return index

    def _set_hover(self, index):
        if index != self.hover:
            self.hover = index
            self.configure(cursor="hand2" if index is not None else "")
            self.draw()

    def _clicked(self, event):
        index = self.index_at(event.x, event.y)
        if index is not None:
            self.on_click(self.lines[index].hero_id)


class CountersPage(tk.Frame):
    """The counter pick helper: the enemy team and your team on the left,
    the best picks and all heroes on the right. Everything is done with clicks;
    the field with autocomplete is for those who like to type."""

    def __init__(self, parent, window):
        super().__init__(parent, background=parent.cget("background"))
        self.window = window
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

        bar = tk.Frame(self, background=self.cget("background"))
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(12, 10))
        label(bar, "Counter picks", TITLE).pack(side="left")
        self.hint = label(bar, "Click heroes in the grid or type their names.", FONT, MUTED)
        self.hint.pack(side="left", padx=16, pady=(6, 0))

        self._build_left()
        self._build_right()

    def _build_left(self):
        left = tk.Frame(self, background=self.cget("background"))
        left.grid(row=1, column=0, sticky="nsw", padx=(16, 12), pady=(0, 12))

        card = RoundFrame(left, color=PANEL, padding=16)
        card.pack(fill="x")
        inner = card.inner
        label(inner, "Add a hero", BOLD).pack(anchor="w")
        self.entry = AutoEntry(inner, self, self.complete, self.add_by_name, font=("Segoe UI", 11), width=30)
        self.entry.pack(fill="x", pady=(4, 10))
        label(inner, "Clicks and Enter add to", SMALL_FONT, MUTED).pack(anchor="w")
        self.target = PillGroup(inner, [("enemies", "Enemies"), ("allies", "Your team")],
                                "enemies", height=30)
        self.target.pack(anchor="w", pady=(4, 12))

        self.strips = {}
        for team in TEAMS:
            line = tk.Frame(inner, background=PANEL)
            line.pack(fill="x", pady=(0, 8))
            label(line, TEAM_TITLES[team], SMALL_FONT, TEAM_COLORS_BY_TEAM[team]).pack(anchor="w")
            strip = LineupStrip(line, self.window.images, team, self.remove_hero)
            strip.pack(anchor="w", pady=(3, 0))
            self.strips[team] = strip

        label(inner, "Role you are looking for", SMALL_FONT, MUTED).pack(anchor="w", pady=(4, 0))
        self.role = PillGroup(inner, [("any", "Any")] + [(role, role.title()) for role in ROLES], "any",
                              lambda value: self.set_role(value), height=30)
        self.role.pack(anchor="w", pady=(4, 12))
        RoundButton(inner, "Clear the lineup", self.clear, kind="ghost").pack(anchor="w")

        saves = RoundFrame(left, color=PANEL, padding=16)
        saves.pack(fill="x", pady=(12, 0))
        label(saves.inner, "Saved lineups", BOLD).pack(anchor="w")
        line = tk.Frame(saves.inner, background=PANEL)
        line.pack(fill="x", pady=(6, 0))
        self.saves = ttk.Combobox(line, state="readonly", width=20, font=FONT)
        self.saves.pack(side="left", fill="x", expand=True)
        RoundButton(line, "Load", self.load_selected, height=30).pack(side="left", padx=(8, 0))
        line = tk.Frame(saves.inner, background=PANEL)
        line.pack(fill="x", pady=(8, 0))
        self.save_name = ttk.Entry(line, font=FONT, width=20)
        self.save_name.pack(side="left", fill="x", expand=True)
        self.save_name.bind("<Return>", lambda e: self.save())
        RoundButton(line, "Save", self.save, kind="gold", height=30).pack(side="left", padx=(8, 0))
        self.save_message = label(saves.inner, "The lineup is also saved on exit and opened on the next start.",
                                  SMALL_FONT, MUTED, wraplength=380, justify="left")
        self.save_message.pack(anchor="w", pady=(8, 0))

    def _build_right(self):
        right = tk.Frame(self, background=self.cget("background"))
        right.grid(row=1, column=1, sticky="nsew", padx=(0, 16), pady=(0, 12))
        right.columnconfigure(0, weight=1)

        results = RoundFrame(right, color=PANEL, padding=14)
        results.grid(row=0, column=0, sticky="ew")
        self.results_title = label(results.inner, "Best picks", HEADER)
        self.results_title.pack(anchor="w", pady=(0, 8))
        self.results_note = label(results.inner, "Add at least one enemy hero.", FONT, MUTED)
        self.results_note.pack(anchor="w")
        self.rows = CounterRows(results.inner, self.window.images, self.window.open_hero)

        heroes = RoundFrame(right, color=PANEL, padding=10)
        heroes.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.grid_view = HeroGrid(heroes.inner, self.window.images, self.window.icon_path, self.toggle_hero,
                                  self.window.open_hero)
        self.grid_view.pack(fill="x")
        # the typed text also dims the heroes that don't match in the grid
        self.entry.text.trace_add("write", lambda *args: self.grid_view.show(
            self.grid_view.cards, self.grid_view.states, self.entry.text.get()))

    @property
    def session(self):
        return self.window.app.session

    def complete(self, text):
        try:
            taken = set(self.session.lineup.taken())
            return [name for name in self.window.app.pool.complete(text)
                    if self.window.app.pool.find(name).id not in taken]
        except USER_ERRORS:
            return []

    def load(self):
        """Draws everything again from the session (after the start, a load or a change)."""
        try:
            cards = self.window.cards()
        except USER_ERRORS:
            return
        lineup = self.session.lineup
        self.role.set(lineup.role or "any", notify=False)
        portraits = self.window.app.portraits
        for team, strip in self.strips.items():
            heroes = self.session.heroes(team)
            strip.show([(hero.id, hero.name, portraits.cached(hero) if portraits else None) for hero in heroes])
        self.grid_view.show(cards, hero_states(lineup), self.entry.text.get())
        self.show_results()
        self.refresh_saves()

    def show_results(self):
        enemies = self.session.heroes("enemies")
        if not enemies:
            self.results_title.configure(text="Best picks")
            self.results_note.configure(text="Add at least one enemy hero.")
            self.results_note.pack(anchor="w")
            self.rows.pack_forget()
            return
        role = self.session.lineup.role
        title = "Best picks against " + ", ".join(hero.name for hero in enemies)
        self.results_title.configure(text=title + (f"  -  {role}" if role else ""))
        try:
            lines = counter_lines(self.session.suggestions(10), self.window.app.portraits)
        except USER_ERRORS as error:
            self.results_note.configure(text=str(error))
            self.results_note.pack(anchor="w")
            self.rows.pack_forget()
            return
        if not lines:
            self.results_note.configure(text="No free hero plays this role.")
            self.results_note.pack(anchor="w")
            self.rows.pack_forget()
            return
        self.results_note.pack_forget()
        self.rows.pack(fill="x")
        self.rows.show(lines)

    def add_by_name(self, name):
        try:
            hero = self.window.app.pool.find(name)
        except USER_ERRORS as error:
            self.hint.configure(text=str(error), foreground=TEAM_COLORS["dire"])
            return
        if self.add_hero(hero.id, self.target.get()):
            self.entry.clear()

    def add_hero(self, hero_id, team):
        hero = self.window.app.pool.get(hero_id)
        try:
            self.session.add(team, hero)
        except ValueError as error:
            self.hint.configure(text=str(error), foreground=TEAM_COLORS["dire"])
            return False
        self.hint.configure(text=f"{hero.name} added to {TEAM_TITLES[team].lower()}. A click on it takes it out.",
                            foreground=MUTED)
        self.load()
        return True

    def toggle_hero(self, hero_id):
        """A click in the grid: a free hero goes to the chosen team, a taken one goes out."""
        if hero_id in self.session.lineup.taken():
            self.remove_hero(hero_id)
        else:
            self.add_hero(hero_id, self.target.get())

    def remove_hero(self, hero_id):
        hero = self.window.app.pool.get(hero_id)
        try:
            self.session.remove(hero)
        except ValueError:
            return
        self.hint.configure(text=f"{hero.name} is out of the lineup.", foreground=MUTED)
        self.load()

    def set_role(self, value):
        self.session.set_role(value)
        self.load()

    def clear(self):
        self.session.clear()
        self.entry.clear()
        self.hint.configure(text="The lineup is empty.", foreground=MUTED)
        self.load()

    def refresh_saves(self):
        self.saves.configure(values=self.session.save_names())

    def load_selected(self):
        name = self.saves.get()
        if not name:
            return
        try:
            self.session.load(name)
        except USER_ERRORS as error:
            self.save_message.configure(text=str(error), foreground=TEAM_COLORS["dire"])
            return
        self.save_message.configure(text=f"Loaded '{name}'.", foreground=MUTED)
        self.load()

    def save(self):
        name = self.save_name.get().strip()
        try:
            self.session.save(name)
        except USER_ERRORS as error:
            self.save_message.configure(text=str(error), foreground=TEAM_COLORS["dire"])
            return
        self.save_message.configure(text=f"Saved as '{name}'.", foreground=MUTED)
        self.save_name.delete(0, "end")
        self.refresh_saves()
