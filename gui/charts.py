"""Matplotlib charts of a player, drawn in the colors of the window."""

from matplotlib.figure import Figure

from gui.widgets import FIELD, GOLD, LINE, MUTED, PANEL, TEAM_COLORS, TEXT

WIN = TEAM_COLORS["radiant"]
LOSS = TEAM_COLORS["dire"]
FONT = {"family": ["Segoe UI", "DejaVu Sans"]}


def style_axes(axes, title):
    axes.set_facecolor(PANEL)
    axes.set_title(title, color=TEXT, fontsize=11, loc="left", pad=12, fontdict=FONT, fontweight="bold")
    axes.tick_params(colors=MUTED, labelsize=8, length=0)
    for side in axes.spines.values():
        side.set_visible(False)
    axes.grid(axis="y", color=LINE, alpha=0.4, linewidth=0.6)
    axes.set_axisbelow(True)


def empty(axes, text):
    axes.set_xticks([])
    axes.set_yticks([])
    axes.text(0.5, 0.5, text, color=MUTED, ha="center", va="center", transform=axes.transAxes, fontdict=FONT)


def draw_kda(axes, view):
    """KDA of every match as a line from the oldest to the newest, a dot is green for a win."""
    style_axes(axes, f"KDA in the last {len(view.kda)} matches")
    if not view.kda:
        empty(axes, "No recent matches")
        return
    numbers = list(range(1, len(view.kda) + 1))
    axes.fill_between(numbers, view.kda, color=GOLD, alpha=0.12, linewidth=0)
    axes.plot(numbers, view.kda, color=GOLD, linewidth=1.8, alpha=0.9)
    colors = [WIN if won else LOSS for won in view.results]
    axes.scatter(numbers, view.kda, c=colors, s=42, zorder=3, edgecolors=PANEL, linewidths=1.5)
    average = view.average_kda  # the same number as in the profile
    axes.axhline(average, color=TEXT, alpha=0.5, linestyle=(0, (4, 3)), linewidth=1)
    axes.text(len(numbers) + 0.4, average, f" avg {average:.2f}", color=TEXT, fontsize=8, va="center",
              fontdict=FONT)
    axes.set_xlim(0.5, len(numbers) + 2.4)
    axes.set_ylim(0, max(view.kda) * 1.15 + 0.5)
    axes.set_xticks([n for n in numbers if n == 1 or n % 5 == 0])
    axes.set_xlabel("old  ->  new", color=MUTED, fontsize=8, fontdict=FONT)


def draw_results(axes, view):
    """Wins and losses of the recent matches as a ring with the winrate inside."""
    axes.set_facecolor(PANEL)
    axes.set_title("Recent results", color=TEXT, fontsize=11, loc="left", pad=12, fontdict=FONT,
                   fontweight="bold")
    wins = sum(view.results)
    losses = len(view.results) - wins
    if not view.results:
        axes.axis("off")
        empty(axes, "No matches")
        return
    axes.pie([wins, losses], colors=[WIN, LOSS], startangle=90, counterclock=False, radius=1.15,
             wedgeprops={"width": 0.3, "edgecolor": PANEL, "linewidth": 2})
    axes.text(0, 0.1, f"{wins / len(view.results):.0%}", color=TEXT, fontsize=17, ha="center", va="center",
              fontdict=FONT, fontweight="bold")
    axes.text(0, -0.25, f"{wins}W - {losses}L", color=MUTED, fontsize=8, ha="center", va="center", fontdict=FONT)
    axes.set_aspect("equal")


def draw_heroes(axes, view):
    """Winrate on the most played heroes: a bar on a track from 0 to 100%, the 50% mark in gold."""
    style_axes(axes, "Winrate on the top heroes")
    axes.grid(visible=False)
    if not view.hero_names:
        empty(axes, "No heroes played")
        return
    rows = list(range(len(view.hero_names)))
    axes.barh(rows, [100] * len(rows), color=FIELD, height=0.55)
    colors = [WIN if winrate >= 50 else LOSS for winrate in view.hero_winrates]
    axes.barh(rows, view.hero_winrates, color=colors, height=0.55)
    axes.axvline(50, color=GOLD, linewidth=1.2, alpha=0.8)
    for row, (winrate, games) in enumerate(zip(view.hero_winrates, view.hero_games)):
        on_bar = winrate > 72  # the text lies on the colored bar, dark is easier to read there
        axes.text(98, row, f"{winrate:.0f}%  /  {games} games", color=FIELD if on_bar else TEXT, fontsize=8,
                  va="center", ha="right", fontdict=FONT, fontweight="bold")
    axes.set_yticks(rows, view.hero_names, color=TEXT, fontsize=9, fontdict=FONT)
    axes.invert_yaxis()  # the most played hero on top
    axes.set_xlim(0, 100)
    axes.set_xticks([0, 50, 100], ["0", "50%", "100%"])


def player_figure(view):
    """Three charts in a row: KDA per match, recent wins and losses, winrate on the top heroes."""
    figure = Figure(figsize=(9, 3.2), dpi=96, facecolor=PANEL)
    grid = figure.add_gridspec(1, 3, width_ratios=[2.4, 1.2, 2.4])
    draw_kda(figure.add_subplot(grid[0]), view)
    draw_results(figure.add_subplot(grid[1]), view)
    draw_heroes(figure.add_subplot(grid[2]), view)
    figure.tight_layout(pad=1.2, w_pad=2.5)
    return figure
