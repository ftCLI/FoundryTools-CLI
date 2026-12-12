"""Every option with a default value shows it in ``--help`` (``[default: ...]``)."""

from collections.abc import Iterator

import click

from foundrytools_cli.__main__ import cli


def _commands(command: click.Command, path: tuple[str, ...]) -> Iterator[tuple[str, click.Command]]:
    if isinstance(command, click.Group):
        for name, sub in sorted(command.commands.items()):
            yield from _commands(sub, (*path, name))
    else:
        yield " ".join(path), command


def _has_default(option: click.Option) -> bool:
    default = option.default
    if default is None or type(default).__name__ == "Sentinel" or default in ((), []):
        return False
    # A single flag is off unless given: nothing to show. Flags that clear a setting
    # (``--keep-hinting`` with ``flag_value=False``) are described in their help.
    return not (option.is_flag and not option.secondary_opts)


def test_defaults_are_shown() -> None:
    missing = [
        f"{path} {'/'.join(option.opts)}"
        for path, command in _commands(cli, ("ftcli",))
        for option in command.params
        if isinstance(option, click.Option)
        and not option.hidden
        and _has_default(option)
        and not option.show_default
    ]
    assert not missing, missing
