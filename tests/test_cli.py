import pytest

import main
from cli import MemoryConsole
from app import App
from tests.conftest import FakePlayers, FakeSource, make_app


def test_help_lists_all_groups(run_app):
    text = run_app("help").text
    for word in ("Player", "Counters", "System", "player [steam id or nickname]", "search <nickname>",
                 "counters [heroes]", "save <name>"):
        assert word in text


def test_player_summary_matches_and_top_heroes(run_app):
    text = run_app("player 105248644").text
    assert "Tester  (ID 105248644, Legend 4)" in text
    assert "Matches: 1,000   Winrate: 60.0% (600 W / 400 L)" in text
    assert "Top heroes" in text and "Crystal Maiden" in text
    assert "Last matches" in text and text.count("Win ") + text.count("Loss ") >= 20
    assert "Hero #99" not in text  # an unknown hero isn't in the top 5 here


def test_player_dialog_and_steam_id_64(run_app):
    text = run_app("player", "76561198065514372").text
    assert "Steam ID or nickname: " in text
    assert "ID 105248644" in text


def test_wrong_player_input(run_app):
    text = run_app("player steamcommunity.com/profiles/abc", "player 404", "player", "", "recent").text
    assert "Error: 'steamcommunity.com/profiles/abc' is not a Steam ID" in text
    assert "Error: No player with ID 404." in text
    assert "Error: Write a Steam ID." in text
    assert "No players yet" in text  # nothing wrong is remembered


def test_search_by_nickname(run_app):
    text = run_app("search test", "search nobody", "search x").text
    assert "1.  Tester     7  29.11.2026" in text and "3.  Tester 3   9  -" in text
    assert "Open one with 'player <id>'." in text
    assert "No players with a nickname like 'nobody'." in text
    assert "Write at least 2 letters of the nickname." in text


def test_player_by_nickname(run_app):
    text = run_app("player tester", "abc", "9", "3", "player solo", "player tester", "").text
    assert "Number of the player [1-3, empty = none]: " in text
    assert "Error: Write a number from 1 to 3." in text
    assert "Tester  (ID 9, Legend 4)" in text
    assert "Tester  (ID 7, Legend 4)" in text  # one found player is opened at once
    assert text.count("(ID ") == 2  # empty answer opens nobody


def test_recent_players(run_app):
    text = run_app("recent", "player 7", "recent").text
    assert "No players yet" in text
    assert "           7  Tester" in text


def test_counters_with_names_and_role(run_app):
    text = run_app("counters pudge lina --role=support --count=3").text
    assert "Best picks against Pudge, Lina, role support" in text
    assert " 1. " in text and " 3. " in text and " 4. " not in text
    assert "strong against" in text or "no big counter" in text


def test_counters_with_spaces_in_names(run_app):
    text = run_app("counters crystal maiden, shadow fiend").text
    assert "Best picks against Crystal Maiden, Shadow Fiend" in text


def test_counters_dialog(run_app):
    text = run_app("counters", "axe, nobody", "counters", "axe, sven", "tank", "carry").text
    assert "Enemy heroes, 1 to 5, with commas: " in text
    assert "Error: No hero 'nobody'." in text
    assert "Error: Role is carry, mid, offlane or support." in text
    assert "Best picks against Axe, Sven, role carry" in text


def test_wrong_counter_input(run_app):
    text = run_app("counters axe axe", "counters a b c d e f", "counters shadow", "counters axe --count=0",
                   "role tank").text
    assert "Axe is written twice." in text
    assert "There can be 5 enemies at most." in text
    assert "'shadow' can be: Shadow Fiend, Shadow Shaman" in text
    assert "'0' is not a positive number." in text
    assert "Role is carry, mid, offlane or support." in text


def test_lineup_commands(run_app):
    text = run_app("enemy pudge, lina", "ally lion", "ally pudge", "role mid", "lineup", "remove lion",
                   "lineup", "clear", "lineup", "ban axe").text
    assert "Added to enemies: Pudge, Lina." in text
    assert "Pudge is already in the lineup." in text
    assert "Enemies  Pudge, Lina" in text and "Allies   Lion" in text and "Bans" not in text
    assert "Unknown command 'ban'" in text
    assert "Role     mid" in text
    assert "Lion is out of allies." in text
    assert "The lineup is empty." in text
    assert "synergy with your team" in text


def test_saves_and_the_last_lineup(tmp_path):
    console = MemoryConsole(["enemy sven, zeus", "role carry", "save my game", "clear", "saves", "load my game",
                             "lineup", "exit"])
    make_app(console, tmp_path).run()
    assert "Saved as 'my game'." in console.text
    assert "saves\nmy game\n" in console.text  # 'last' is written only on exit
    assert "Loaded 'my game'." in console.text and "Enemies  Sven, Zeus" in console.text

    again = MemoryConsole(["lineup"])
    make_app(again, tmp_path).run()
    assert "The last lineup is open" in again.text and "Enemies  Sven, Zeus" in again.text


def test_empty_lineup_is_not_saved(tmp_path):
    make_app(MemoryConsole(["help"]), tmp_path).run()
    assert not (tmp_path / "saves").exists()


def test_wrong_save_and_load(run_app):
    text = run_app("load nothing", "save a/b", "save").text
    assert "No save 'nothing'." in text
    assert "A save name can't have" in text
    assert "Usage: save <name>" in text


def test_heroes_and_hero(run_app):
    text = run_app("heroes --role=support --attr=int", "heroes --attr=xyz", "hero sf").text
    assert "Crystal Maiden" in text and "Witch Doctor" in text
    assert "Attribute is one of" in text
    assert "Shadow Fiend  (Agility, Ranged)" in text
    assert "Good against Shadow Fiend" in text and "Shadow Fiend works well with" in text
    assert "Portrait: https://img/7.png" in text


def test_unknown_command_and_bad_quotes(run_app):
    text = run_app("dance", 'counters "axe').text
    assert "Unknown command 'dance'" in text
    assert "Can't read the command" in text


def test_main_runs_one_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(main, "App", lambda console, data_dir, colors: make_app(console, tmp_path))
    assert main.main(["--no-color", "counters", "axe"]) == 0
    assert "Best picks against Axe" in capsys.readouterr().out
    assert main.main(["--no-color", "player", "abc"]) == 1

    def closed_input(prompt):
        raise EOFError

    monkeypatch.setattr("builtins.input", closed_input)
    assert main.main(["--no-color", "player"]) == 1  # asks for an ID, but there is no input


def test_main_opens_the_window_by_default(monkeypatch, tmp_path):
    opened = []
    import gui

    monkeypatch.setattr(gui, "run_gui", lambda data_dir: opened.append(data_dir))
    assert main.main([f"--data={tmp_path}"]) == 0
    assert opened == [str(tmp_path)]


@pytest.mark.parametrize("line", ["enemy", "ally", "remove", "role", "hero"])
def test_commands_that_need_an_argument(run_app, line):
    assert "Usage:" in run_app(line).text


class OutdatedSource(FakeSource):
    def __init__(self, reason, fails=False):
        super().__init__()
        self.reason = reason
        self.fails = fails
        self.downloads = 0

    def has_patch_stats(self):
        return True

    def patch_info(self):
        return "7.42", 1000

    def outdated(self):
        return self.reason

    def download_patch_stats(self, on_progress):
        if self.fails:
            raise ConnectionError("OpenDota answered with error 500.")
        self.downloads += 1
        on_progress(1, 1)
        return "7.43", 2000


def test_outdated_stats_are_downloaded_on_start(tmp_path):
    source = OutdatedSource("Patch 7.43 is out")
    console = MemoryConsole(["exit"])
    App(console, tmp_path, colors=False, source=source, players=FakePlayers()).run()
    assert "Patch 7.43 is out, downloading fresh stats..." in console.text and source.downloads == 1

    fresh = OutdatedSource(None)
    App(MemoryConsole(["exit"]), tmp_path, colors=False, source=fresh, players=FakePlayers()).run()
    assert fresh.downloads == 0


def test_failed_update_keeps_the_old_stats(tmp_path):
    console = MemoryConsole(["counters axe", "exit"])
    App(console, tmp_path, colors=False, source=OutdatedSource("The stats are 5 days old", fails=True),
        players=FakePlayers()).run()
    assert "Couldn't update the stats" in console.text and "The old ones are used." in console.text
    assert "Best picks against Axe" in console.text
