import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from core import looks_like_id, parse_steam_id
from gui.hero_views import HeroRows
from gui.view_models import player_view
from gui.widgets import (BOLD, CARD, CARD_HOVER, FIELD, FONT, GOLD, HEADER, MINI_TILE, MUTED, PANEL, SMALL_FONT,
                         TEAM_COLORS, TEXT, TITLE, RoundButton, RoundFrame, label, round_rect, wheel_scroll)

AVATAR = 92
HIT_AVATAR = 44
HIT_HEIGHT = 60
HIT_WIDTH = 360
MATCH_URL = "https://www.opendota.com/matches/{}"


def avatar_image(path, size, master):
    """A Steam avatar (JPG) as a Tk picture, or None. Tk itself can't open JPG,
    Pillow comes with matplotlib."""
    if path is None:
        return None
    try:
        from PIL import Image, ImageTk

        with Image.open(path) as image:
            small = image.convert("RGB").resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(small, master=master)
    except (ImportError, OSError):
        return None


class PlayerHits(tk.Canvas):
    """Players found by nickname as cards with the avatar; a click opens one."""

    def __init__(self, parent, on_click):
        super().__init__(parent, background=parent.cget("background"), highlightthickness=0)
        self.on_click = on_click
        self.hits = []
        self.pictures = {}
        self.hover = None
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Motion>", lambda e: self._set_hover(self.index_at(e)))
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Button-1>", self._clicked)
        wheel_scroll(self)

    def show(self, hits, avatars):
        """hits: PlayerHit list; avatars: {account_id: file or None}"""
        self.hits = hits
        self.pictures = {hit.account_id: avatar_image(avatars.get(hit.account_id), HIT_AVATAR, self)
                         for hit in hits}
        self.yview_moveto(0)
        self.draw()

    def columns(self):
        return max(1, (self.winfo_width() + 12) // (HIT_WIDTH + 12))

    def draw(self):
        self.delete("all")
        columns = self.columns()
        for index, hit in enumerate(self.hits):
            x = (index % columns) * (HIT_WIDTH + 12)
            y = (index // columns) * (HIT_HEIGHT + 10)
            round_rect(self, x, y, x + HIT_WIDTH, y + HIT_HEIGHT, 8, fill=CARD_HOVER if index == self.hover else CARD)
            picture = self.pictures.get(hit.account_id)
            top = y + (HIT_HEIGHT - HIT_AVATAR) // 2
            if picture is not None:
                self.create_image(x + 8, top, image=picture, anchor="nw")
            else:
                self.create_rectangle(x + 8, top, x + 8 + HIT_AVATAR, top + HIT_AVATAR, fill=FIELD, outline="")
                self.create_text(x + 8 + HIT_AVATAR / 2, top + HIT_AVATAR / 2, text=hit.name[:1].upper(), fill=TEXT,
                                 font=HEADER)
            name = hit.name if len(hit.name) <= 28 else hit.name[:27] + "..."
            self.create_text(x + HIT_AVATAR + 20, y + 20, text=name, anchor="w", fill=TEXT, font=BOLD)
            played = f"last match {hit.last_match}" if hit.last_match else "no matches known"
            self.create_text(x + HIT_AVATAR + 20, y + 40, text=f"ID {hit.account_id}   -   {played}", anchor="w",
                             fill=MUTED, font=SMALL_FONT)
        rows = (len(self.hits) + columns - 1) // columns
        self.configure(scrollregion=(0, 0, self.winfo_width(), rows * (HIT_HEIGHT + 10)))

    def index_at(self, event):
        x, y = self.canvasx(event.x), self.canvasy(event.y)
        column, inside_x = divmod(int(x), HIT_WIDTH + 12)
        row, inside_y = divmod(int(y), HIT_HEIGHT + 10)
        index = row * self.columns() + column
        if column >= self.columns() or inside_x > HIT_WIDTH or inside_y > HIT_HEIGHT or index >= len(self.hits):
            return None
        return index

    def _set_hover(self, index):
        if index != self.hover:
            self.hover = index
            self.configure(cursor="hand2" if index is not None else "")
            self.draw()

    def _clicked(self, event):
        index = self.index_at(event)
        if index is not None:
            self.on_click(self.hits[index].account_id)


class PlayerPage(tk.Frame):
    """Statistics of one player: the profile, the top heroes, two charts and the last 20 matches."""

    def __init__(self, parent, window):
        super().__init__(parent, background=parent.cget("background"))
        self.window = window
        self.view = None
        self.chart = None
        self.avatar_image = None

        bar = tk.Frame(self, background=self.cget("background"))
        bar.pack(fill="x", padx=16, pady=(12, 4))
        label(bar, "Player", TITLE).pack(side="left")
        label(bar, "Steam ID or nickname", SMALL_FONT, MUTED).pack(side="left", padx=(24, 8), pady=(6, 0))
        self.steam_id = tk.StringVar()
        self.entry = ttk.Entry(bar, textvariable=self.steam_id, width=34, font=("Segoe UI", 11))
        self.entry.pack(side="left")
        self.entry.bind("<Return>", lambda e: self.find())
        self.find_button = RoundButton(bar, "Find", self.find, kind="gold", width=90)
        self.find_button.pack(side="left", padx=(8, 0))
        self.refresh_button = RoundButton(bar, "Refresh", lambda: self.find(refresh=True), kind="ghost")
        self.refresh_button.pack(side="left", padx=(6, 0))

        self.recent_bar = tk.Frame(self, background=self.cget("background"))
        self.recent_bar.pack(fill="x", padx=16, pady=(4, 0))
        self.message = label(self, "Write a nickname, a Friend ID from Dota 2 (like 105248644), a Steam ID 64 or a "
                                   "steamcommunity.com/profiles/... link and press Find.", FONT, MUTED)
        self.message.pack(anchor="w", padx=16, pady=(6, 8))

        self.found = RoundFrame(self, color=PANEL, padding=14, fill=True)
        self.found_title = label(self.found.inner, "", HEADER)
        self.found_title.pack(anchor="w", pady=(0, 10))
        self.hits = PlayerHits(self.found.inner, self.open)
        self.hits.pack(fill="both", expand=True)

        self.body = tk.Frame(self, background=self.cget("background"))
        self.body.columnconfigure(1, weight=1)
        self.body.rowconfigure(1, weight=1)
        self._build_left()
        self._build_right()

    def _build_left(self):
        left = tk.Frame(self.body, background=self.body.cget("background"))
        left.grid(row=0, column=0, rowspan=2, sticky="nsw", padx=(16, 12), pady=(0, 12))
        profile = RoundFrame(left, color=PANEL, padding=16)
        profile.pack(fill="x")
        top = tk.Frame(profile.inner, background=PANEL)
        top.pack(fill="x")
        self.avatar = tk.Canvas(top, width=AVATAR, height=AVATAR, background=PANEL, highlightthickness=0)
        self.avatar.pack(side="left")
        names = tk.Frame(top, background=PANEL)
        names.pack(side="left", padx=(14, 0), fill="y")
        self.name = label(names, "", TITLE)
        self.name.pack(anchor="w", pady=(10, 0))
        self.about = label(names, "", BOLD, GOLD)
        self.about.pack(anchor="w")
        self.stats = tk.Frame(profile.inner, background=PANEL)
        self.stats.pack(fill="x", pady=(12, 0))

        heroes = RoundFrame(left, color=PANEL, padding=14)
        heroes.pack(fill="x", pady=(12, 0))
        label(heroes.inner, "Top heroes", HEADER).pack(anchor="w", pady=(0, 8))
        self.top_rows = HeroRows(heroes.inner, self.window.images, self.window.open_hero, width=340)
        self.top_rows.pack(fill="x")

    def _build_right(self):
        charts = RoundFrame(self.body, color=PANEL, padding=8)
        charts.grid(row=0, column=1, sticky="new", padx=(0, 16))
        self.chart_holder = charts.inner

        matches = RoundFrame(self.body, color=PANEL, padding=12, fill=True)
        matches.grid(row=1, column=1, sticky="nsew", padx=(0, 16), pady=(12, 12))
        title = tk.Frame(matches.inner, background=PANEL)
        title.pack(fill="x", pady=(0, 6))
        label(title, "Last matches", HEADER).pack(side="left")
        label(title, "double click opens the match on OpenDota", SMALL_FONT, MUTED).pack(side="left", padx=10,
                                                                                         pady=(4, 0))
        columns = ("date", "result", "score", "kda", "lane", "time")
        self.table = ttk.Treeview(matches.inner, columns=columns, height=10, style="Matches.Treeview")
        self.table.heading("#0", text="Hero", anchor="w")
        self.table.column("#0", width=210, anchor="w")
        for column, title_text, width in zip(columns, ("Date", "Result", "K / D / A", "KDA", "Lane", "Time"),
                                             (140, 70, 90, 60, 70, 70)):
            self.table.heading(column, text=title_text)
            self.table.column(column, width=width, anchor="center")
        self.table.tag_configure("win", foreground=TEAM_COLORS["radiant"])
        self.table.tag_configure("loss", foreground=TEAM_COLORS["dire"])
        scrollbar = ttk.Scrollbar(matches.inner, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<Double-Button-1>", self._open_match)

    def load(self):
        """Buttons for the players looked up before."""
        for widget in self.recent_bar.winfo_children():
            widget.destroy()
        players = self.window.app.players
        recent = players.recent() if players is not None else []
        if not recent:
            return
        label(self.recent_bar, "Recent", SMALL_FONT, MUTED).pack(side="left", padx=(0, 8))
        for account_id, name in recent:
            RoundButton(self.recent_bar, name, lambda account_id=account_id: self.open(account_id), height=28,
                        font=SMALL_FONT).pack(side="left", padx=(0, 6))

    def open(self, account_id):
        self.steam_id.set(str(account_id))
        self.find()

    def find(self, refresh=False):
        if self.window.busy:
            return
        text = self.steam_id.get().strip()
        if text and not looks_like_id(text):
            self.search(text)
            return
        try:
            account_id = parse_steam_id(text)
        except ValueError as error:
            self.message.configure(text=str(error), foreground=TEAM_COLORS["dire"])
            return
        self.message.configure(text="Asking OpenDota...", foreground=MUTED)
        app = self.window.app

        def work():
            player = app.players.player(account_id, refresh=refresh)
            avatar = None
            try:
                avatar = app.portraits.avatar(player) if app.portraits is not None else None
            except ConnectionError:
                pass  # the statistics are more important than the picture
            return player, avatar

        self.window.in_background(work, self.show_player, self.show_error)

    def search(self, nickname):
        """Players with a nickname like this one, with their avatars (downloaded at once, 8 at a time)."""
        self.message.configure(text=f"Looking for '{nickname}'...", foreground=MUTED)
        app = self.window.app

        def avatar(hit):
            try:
                return hit.account_id, app.portraits.avatar(hit) if app.portraits is not None else None
            except ConnectionError:
                return hit.account_id, None

        def work():
            hits = app.players.search(nickname)
            with ThreadPoolExecutor(8) as pool:
                return nickname, hits, dict(pool.map(avatar, hits))

        self.window.in_background(work, self.show_hits, self.show_error)

    def show_hits(self, result):
        nickname, hits, avatars = result
        self.body.pack_forget()
        self.message.pack_forget()
        self.found_title.configure(text=f"Players like '{nickname}': {len(hits)}  -  click one to open it")
        self.found.pack(fill="both", expand=True, padx=16, pady=(8, 12))
        self.hits.show(hits, avatars)

    def show_error(self, error):
        self.found.pack_forget()
        self.body.pack_forget()
        self.message.configure(text=str(error), foreground=TEAM_COLORS["dire"])
        self.message.pack(anchor="w", padx=16, pady=(6, 8))

    def show_player(self, result):
        player, avatar = result
        app = self.window.app
        self.view = view = player_view(player, app.pool, app.portraits)
        self.message.configure(text="", foreground=MUTED)
        self.message.pack_forget()
        self.found.pack_forget()
        self.body.pack(fill="both", expand=True)

        self.name.configure(text=view.name)
        self.about.configure(text=view.about)
        self._show_avatar(avatar)
        for widget in self.stats.winfo_children():
            widget.destroy()
        for row, (title, value) in enumerate(view.stats):
            label(self.stats, title, SMALL_FONT, MUTED, width=12, anchor="w").grid(row=row, column=0, sticky="w")
            label(self.stats, value, BOLD).grid(row=row, column=1, sticky="w", pady=1)
        self.top_rows.show(view.top)

        self.table.delete(*self.table.get_children())
        for row in view.matches:
            picture = self.window.images.small(row.portrait, MINI_TILE)
            self.table.insert("", "end", iid=str(row.match_id), text="  " + row.hero, image=picture,
                              values=row.cells, tags=("win" if row.won else "loss",))
        self._show_charts(view)
        self.load()

    def _show_avatar(self, path):
        self.avatar.delete("all")
        self.avatar_image = avatar_image(path, AVATAR, self)
        if self.avatar_image is not None:
            self.avatar.create_image(0, 0, image=self.avatar_image, anchor="nw")
        else:
            self.avatar.create_rectangle(0, 0, AVATAR - 1, AVATAR - 1, fill="#1d2535", outline="")
            self.avatar.create_text(AVATAR / 2, AVATAR / 2, text=self.view.name[:1].upper(), fill=TEXT,
                                    font=("Segoe UI", 30, "bold"))

    def _show_charts(self, view):
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        from gui.charts import player_figure

        if self.chart is not None:
            self.chart.get_tk_widget().destroy()
        self.chart = FigureCanvasTkAgg(player_figure(view), master=self.chart_holder)
        self.chart.draw()
        self.chart.get_tk_widget().configure(background=PANEL, highlightthickness=0)
        self.chart.get_tk_widget().pack(fill="x")

    def _open_match(self, event):
        item = self.table.identify_row(event.y)
        if item:
            webbrowser.open(MATCH_URL.format(item))

    def set_busy(self, busy):
        for button in (self.find_button, self.refresh_button):
            button.configure_button(enabled=not busy)
