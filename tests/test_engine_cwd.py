"""The engine works in its data folder, not where the desktop app started it (C:\\Windows\\system32, /)."""
import json
import os

import pytest

from motio import __main__ as cli
from motio import config


def test_the_engine_moves_into_its_data_folder(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # restored after the test
    data = tmp_path / "Motio"
    monkeypatch.setattr(config, "DATA", data)
    cli._work_in_data()
    assert data.is_dir() and os.getcwd() == str(data)


def test_a_data_folder_it_cannot_enter_is_only_reported(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "DATA", tmp_path / "Motio")

    def refuse(_path):
        raise PermissionError("denied")

    monkeypatch.setattr(cli.os, "chdir", refuse)
    cli._work_in_data()
    assert os.getcwd() == str(tmp_path) and "cannot work in" in capsys.readouterr().err


def test_only_one_engine_holds_a_data_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA", tmp_path)
    try:
        assert cli.lock_data()
        held = cli._DATA_LOCK
        cli._DATA_LOCK = None  # a second engine opens the lock on its own
        assert not cli.lock_data()
        cli._DATA_LOCK = held
        cli.release_data()
        assert cli.lock_data()  # free again once the first one is gone
    finally:
        cli.release_data()


def test_a_second_engine_says_why_and_stops(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "DATA", tmp_path / "Motio")
    (tmp_path / "Motio").mkdir()
    monkeypatch.setattr(cli, "lock_data", lambda: False)
    with pytest.raises(SystemExit) as e:
        cli.engine(["--port", "0"])
    assert e.value.code == 3
    line = json.loads(capsys.readouterr().out.strip())
    assert line["event"] == "error" and str(tmp_path / "Motio") in line["message"]
