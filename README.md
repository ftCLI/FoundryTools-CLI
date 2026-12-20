# FoundryTools-CLI

FoundryTools-CLI is a command line interface and a Python library for working with font files. It is
designed to be used from the command line, allowing users to perform various operations on font
files without the need for a graphical user interface.

The CLI provides a range of commands for manipulating font files, including converting between
different font formats, extracting and modifying font metadata, and performing various font-related
operations. It is built on top of `foundrytools_cli.lib`, which provides a comprehensive set of
tools for working with font files in Python.

The CLI is designed to be easy to use and provides a consistent interface for working with different
font formats. It is suitable for both developers and font designers who need to perform various
operations on font files from the command line. The CLI is also extensible, allowing users to add
their own commands and functionality as needed.

![image](https://github.com/user-attachments/assets/f1389440-8b94-463f-b9c8-29c0c37dfced)

The command line interface is built with [click](https://github.com/pallets/click/) and tables are
rendered by [rich](https://github.com/Textualize/rich).

## Project layout

- `src/foundrytools_cli/cli`: the `ftcli` commands (click, rich, loguru).
- `src/foundrytools_cli/lib`: the font library. It was the standalone
  [FoundryTools](https://github.com/ftCLI/FoundryTools) package (`import foundrytools`), merged here
  with its full git history. Replace `foundrytools.` imports with `foundrytools_cli.lib.`; the
  former `foundrytools.lib` subpackage is now `foundrytools_cli.lib.outlines`, and `font_finder` and
  `unicode` moved to `foundrytools_cli.lib.utils`. The library never imports from the `cli` layer.

## Installation

FoundryTools-CLI requires Python 3.11 or later.

### pip

FoundryTools-CLI releases are available on the Python Package Index (PyPI), so it can be installed
with [pip](https://pip.pypa.io/):

```
python -m pip install foundrytools-cli
```

The `specimen` extra adds what `ftcli utils build-specimen` needs to list the languages of a font
([Hyperglot](https://github.com/rosettatype/hyperglot)) and, in a coming release, to write PDF
specimens ([Typst](https://github.com/messense/typst-py)):

```
python -m pip install "foundrytools-cli[specimen]"
```

### Editable mode

If you would like to contribute to the development, you can clone the repository from GitHub,
install the package in 'editable' mode and modify the source code in place. Install
[uv](https://docs.astral.sh/uv/getting-started/installation/) first to create the project
environment.

```
# clone the repository:
git clone https://github.com/ftCLI/foundrytools-cli.git
cd foundrytools-cli

# install the project and development tools in a managed environment:
uv sync --locked --group dev

# run the CLI:
uv run ftcli --help
```

## Shell completion

Click can complete commands and options in bash, zsh and fish. Add one of these lines to your
shell's startup file:

```
# bash (~/.bashrc)
eval "$(_FTCLI_COMPLETE=bash_source ftcli)"

# zsh (~/.zshrc)
eval "$(_FTCLI_COMPLETE=zsh_source ftcli)"

# fish (~/.config/fish/completions/ftcli.fish)
_FTCLI_COMPLETE=fish_source ftcli | source
```

## Common options

- `-h`, `--help` show the help of any command.
- `ftcli --debug ...` shows the full traceback of errors; `ftcli -q ...` (`--quiet`) shows only
  warnings and errors. Both go before the command name.
- Commands that change fonts accept `--dry-run`, which runs the command without saving.
- The exit code is 1 when at least one font fails.

## Documentation

FoundryTools-CLI is a Terminal app where commands are logically organized into subcommands.

Please refer to the [user documentation](https://foundrytools-cli.readthedocs.io/en/stable/).

## License

FoundryTools-CLI is available under the [MIT license](LICENSE)

## Credits

To Sergiev. May You rest in peace.
