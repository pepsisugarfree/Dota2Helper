import time

import pytest

from core import Lineup
from gui.console import WindowConsole
from gui.view_models import counter_lines, hero_card, hero_cards, hero_page, hero_sections, hero_states, player_view
from tests.conftest import make_app, make_player


@pytest.fixture
def app(tmp_path):
    return make_app(WindowConsole(), tmp_path)


def test_hero_cards_and_filters(app):
    cards = hero_cards(app.pool)
    assert len(cards) == 26 and cards[0].name == "Anti-Mage"
    assert cards[0].roles == "Carry" and cards[0].portrait is None
    assert [card.name for card in hero_cards(app.pool, text="shadow")] == ["Shadow Fiend", "Shadow Shaman"]
    assert [card.name for card in hero_cards(app.pool, text="wd")] == ["Witch Doctor"]
    assert [card.name for card in hero_cards(app.pool, text="necro")] == ["Necrophos"]
    assert "Templar Assassin" in [card.name for card in hero_cards(app.pool, text="ass")]
    supports = hero_cards(app.pool, role="support", attribute="int")
    assert "Crystal Maiden" in [card.name for card in supports]
    assert hero_card(app.pool.find("axe")).details == "Melee, initiator, frontline"
    sections = hero_sections(cards)
    assert [name for _, name, _ in sections] == ["Strength", "Agility", "Intelligence", "Universal"]


def test_hero_page(app):
    page = hero_page(app, app.pool.find("sf"))
    assert page.name == "Shadow Fiend" and page.about == "Agility, Ranged"
    assert [title for title, _ in page.lists] == ["Good against Shadow Fiend", "Good against", "Works well with"]
    assert all(len(lines) == 5 for _, lines in page.lists)
    assert len(page.positions) == 5


def test_counter_lines_and_grid_states(app):
    picks = app.picker.suggest([app.pool.find("pudge")], allies=[app.pool.find("lion")], count=3)
    lines = counter_lines(picks)
    assert len(lines) == 3 and lines[0].total.endswith("%") and "synergy" in lines[0].why
    states = hero_states(Lineup([6], [5]))
    assert states == {6: ("pick", "dire"), 5: ("pick", "radiant")}


def test_player_view(app):
    player = make_player()
    player.heroes[0].hero_id = 99  # a hero the hero list doesn't know
    view = player_view(player, app.pool)
    assert view.name == "Tester" and view.about == "ID 105248644  -  Legend 4"
    assert ("Winrate", "60.0%") in view.stats and ("Matches", "1,000") in view.stats
    assert len(view.matches) == 20 and view.matches[0].cells[1] == "Loss"  # match 0: i % 3 == 0
    assert view.kda[-1] == pytest.approx(player.matches[0].kda)  # the chart goes from old to new
    assert view.average_kda == pytest.approx(player.average_kda)
    assert "Hero #99" in view.hero_names and len(view.hero_winrates) == 5


def test_charts_are_made(app):
    from gui.charts import player_figure

    figure = player_figure(player_view(make_player(), app.pool))
    kda, results, heroes = figure.axes
    assert len(kda.collections) == 2 and "65%" in [text.get_text() for text in results.texts]
    assert len(heroes.patches) == 10  # a track and a bar for each of the 5 heroes
    empty = make_player()
    empty.matches, empty.heroes = [], []
    texts = [text.get_text() for axes in player_figure(player_view(empty, app.pool)).axes for text in axes.texts]
    assert texts == ["No recent matches", "No matches", "No heroes played"]


def wait(window, seconds=5):
    """Lets the window work until the background thread is done."""
    end = time.time() + seconds
    while time.time() < end:
        window.update()
        if not window.busy:
            return
        time.sleep(0.02)
    raise AssertionError("the window is still busy")


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One window for all tests: Tk on Windows sometimes fails to start when it is made many times."""
    from gui.window import MainWindow

    path = tmp_path_factory.mktemp("window")
    window = MainWindow(make_app(WindowConsole(), path))
    window.withdraw()
    wait(window)
    yield window, path
    if not window.closed:
        window.close()


@pytest.fixture
def window(shared):
    window = shared[0]
    window.app.session.clear()
    window.app.session.lineup.role = None
    window.counters_page.entry.clear()
    window.counters_page.target.set("enemies", notify=False)
    window.counters_page.load()
    window.show("counters")
    return window


def test_counters_page_flow(window):
    page = window.counters_page
    assert page.rows.lines == [] and "at least one" in page.results_note.cget("text")
    page.add_by_name("pud")
    assert window.app.session.lineup.enemies == [6]
    assert len(page.rows.lines) == 10 and "Pudge" in page.results_title.cget("text")
    page.target.set("allies")
    page.toggle_hero(5)
    assert window.app.session.lineup == Lineup([6], [5], None)
    assert all(line.hero_id not in (5, 6) for line in page.rows.lines)
    assert page.grid_view.states[5] == ("pick", "radiant")
    page.toggle_hero(5)  # a click on a taken hero takes it out
    assert window.app.session.lineup.allies == []
    page.role.set("support")
    assert window.app.session.lineup.role == "support" and "support" in page.results_title.cget("text")
    page.add_hero(6, "allies")
    assert "already" in page.hint.cget("text")


def test_autocomplete(window):
    page = window.counters_page
    page.entry.text.set("sha")
    window.update()
    assert page.entry.list.get(0, "end") == ("Shadow Fiend", "Shadow Shaman", "Earthshaker")
    page.entry.move(1)
    page.entry.choose()
    assert window.app.session.lineup.enemies == [8] and page.entry.text.get() == ""
    page.entry.text.set("shadow")
    window.update()
    assert page.entry.list.get(0, "end") == ("Shadow Fiend",)  # taken heroes are not offered
    page.add_by_name("nobody")
    assert "No hero" in page.hint.cget("text")


def test_saves_on_the_counters_page(window):
    page = window.counters_page
    page.add_hero(9, "enemies")
    page.save_name.insert(0, "my lineup")
    page.save()
    assert "my lineup" in page.saves.cget("values")
    page.clear()
    page.saves.set("my lineup")
    page.load_selected()
    assert window.app.session.lineup.enemies == [9]
    page.save_name.insert(0, "a/b")
    page.save()
    assert "can't" in page.save_message.cget("text")


def test_player_page(window):
    page = window.player_page
    page.steam_id.set("opendota.com/players/abc")
    page.find()
    assert "not a Steam ID" in page.message.cget("text")
    page.steam_id.set("tester")
    page.find()
    wait(window)
    assert [hit.account_id for hit in page.hits.hits] == [7, 8, 9] and "tester" in page.found_title.cget("text")
    assert page.found.winfo_manager() == "pack"
    page.steam_id.set("nobody")
    page.find()
    wait(window)
    assert "No players" in page.message.cget("text") and not page.found.winfo_manager()
    page.steam_id.set("404")
    page.find()
    wait(window)
    assert "No player" in page.message.cget("text")
    page.steam_id.set("76561198065514372")
    page.find()
    wait(window)
    assert page.name.cget("text") == "Tester" and not page.found.winfo_manager()
    assert len(page.table.get_children()) == 20
    assert len(page.top_rows.lines) == 5 and page.chart is not None
    assert window.app.players.asked[-1] == (105248644, False)
    page.find(refresh=True)
    wait(window)
    assert window.app.players.asked[-1] == (105248644, True)


def test_pages_and_hero_page(window):
    window.show("heroes")
    assert len(window.heroes_page.cards) == 26
    window.open_hero(7)
    assert window.current == "hero" and window.hero_page.hero.name == "Shadow Fiend"
    window.hero_page.choose()
    assert window.current == "counters" and window.app.session.lineup.enemies == [7]


def test_closing_saves_the_lineup(window, shared):
    window.counters_page.add_hero(9, "enemies")
    window.close()
    other = make_app(WindowConsole(), shared[1])
    assert other.session.restore() and other.session.lineup.enemies == [9]
