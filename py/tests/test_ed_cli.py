from argparse import Namespace

from bbsengine6.ed import cli


def test_cli_forwards_file_and_mode(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        return "edited"

    monkeypatch.setattr(cli, "run_editor", fake_run)

    assert cli.main(["notes.txt", "--mode", "line"]) == 0
    assert calls == [
        (
            Namespace(debug=False),
            {"moniker": "", "mode": "line", "filepath": "notes.txt"},
        )
    ]


def test_cli_returns_failure_status_when_editor_returns_none(monkeypatch):
    monkeypatch.setattr(cli, "run_editor", lambda *_args, **_kwargs: None)
    assert cli.main([]) == 1
