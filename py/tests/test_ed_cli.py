from argparse import Namespace

from bbsengine6 import bottombar
from bbsengine6.ed import cli


def test_cli_forwards_file_and_mode(monkeypatch):
    calls = []
    shutdowns = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return "edited"

    monkeypatch.setattr(cli, "run_editor", fake_run)
    monkeypatch.setattr(bottombar, "shutdown", lambda: shutdowns.append(True))

    assert cli.main(["notes.txt", "--mode", "line"]) == 0
    assert calls == [
        (
            Namespace(debug=False),
            {
                "moniker": "",
                "mode": "line",
                "filepath": "notes.txt",
                "standalone": True,
            },
        )
    ]
    assert shutdowns == [True]


def test_cli_returns_failure_status_when_editor_returns_none(monkeypatch):
    monkeypatch.setattr(cli, "run_editor", lambda *_args, **_kwargs: None)
    shutdowns = []
    monkeypatch.setattr(bottombar, "shutdown", lambda: shutdowns.append(True))
    assert cli.main([]) == 1
    assert shutdowns == [True]
