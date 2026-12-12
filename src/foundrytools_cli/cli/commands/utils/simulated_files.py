"""The files a dry run of ``font-renamer`` or ``font-organizer`` would leave behind."""

from pathlib import Path


class SimulatedFiles:
    """
    Tracks the moves of a dry run, so that a later font of the same batch sees the files earlier
    fonts would have taken or freed, as the real run would.
    """

    def __init__(self) -> None:
        self._taken: set[Path] = set()
        self._freed: set[Path] = set()

    def exists(self, path: Path) -> bool:
        """Whether the file would exist at this point of the run."""
        if path in self._taken:
            return True
        return path.exists() and path not in self._freed

    def move(self, old: Path, new: Path) -> None:
        """Record that ``old`` would be moved to ``new``."""
        self._taken.discard(old)
        self._freed.add(old)
        self._freed.discard(new)
        self._taken.add(new)
