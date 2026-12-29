"""The engine works in its data folder, not where the desktop app started it (C:\\Windows\\system32, /)."""
import os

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
