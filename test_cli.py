from __future__ import annotations

from typing import Any

import pytest

from oikentic.cli import _confirm, build_parser


def test_parser_exposes_required_commands() -> None:
    parser = build_parser()
    args = parser.parse_args(["run", "hello", "--workspace", "."])
    assert args.command == "run"
    assert args.task == "hello"
    assert callable(args.handler)


def test_git_commit_confirmation_prints_complete_preview(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sentinel = "THIS_IS_THE_LAST_LINE_OF_THE_REVIEWED_DIFF"
    monkeypatch.setattr("builtins.input", lambda _prompt: "YES")
    details: dict[str, Any] = {
        "message": "review", "staged_files": ["safe.py"],
        "staged_diff": "diff contents\n" + sentinel,
        "diff_truncated": False,
    }
    assert _confirm("git_commit", details) is True
    assert sentinel in capsys.readouterr().out


def test_oversized_git_commit_preview_is_denied_without_prompt(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unexpected_prompt(_prompt: str) -> str:
        pytest.fail("Oversized commit previews must not prompt for approval")

    monkeypatch.setattr("builtins.input", unexpected_prompt)
    assert _confirm("git_commit", {"staged_diff": "x" * 200_001}) is False
    assert "refused" in capsys.readouterr().out



def test_parser_exposes_init_templates_and_run_template() -> None:
    parser = build_parser()
    init_args = parser.parse_args(["init", "--path", "settings.yaml"])
    template_args = parser.parse_args(["run", "Fix the bug", "--template", "bugfix"])
    list_args = parser.parse_args(["templates", "list"])
    assert init_args.command == "init"
    assert template_args.template == "bugfix"
    assert list_args.command == "templates"
    assert callable(init_args.handler)


def test_init_creates_private_config_and_never_overwrites(tmp_path: Any) -> None:
    import os
    import stat

    from oikentic.cli import _command_init

    destination = tmp_path / "config.yaml"
    args = type("Args", (), {"path": str(destination)})()
    assert _command_init(args) == 0
    content = destination.read_text(encoding="utf-8")
    assert "repo_map_ast: true" in content
    assert "project_memory: false" in content
    if os.name != "nt":
        assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        _command_init(args)
    assert destination.read_text(encoding="utf-8") == content


def test_init_config_can_be_loaded_as_valid_configuration(tmp_path: Any) -> None:
    from oikentic.cli import _command_init
    from oikentic.config import load_config

    destination = tmp_path / "new-project" / "config.yaml"
    args = type("Args", (), {"path": str(destination)})()
    assert _command_init(args) == 0
    config = load_config(destination)
    assert config.workspace_root == destination.parent.resolve()
    assert config.feature_flags["repo_map_ast"] is True
    assert config.feature_flags["task_templates"] is True


def test_init_rejects_symlinked_parent(tmp_path: Any) -> None:
    import pytest
    from oikentic.cli import _command_init
    from oikentic.config import ConfigError

    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation unavailable")
    args = type("Args", (), {"path": str(link / "config.yaml")})()
    with pytest.raises(ConfigError, match="symlinks"):
        _command_init(args)
    assert not (outside / "config.yaml").exists()


def test_version_flag_reports_package_version(capsys: Any) -> None:
    from oikentic import __version__
    from oikentic.cli import build_parser

    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out
