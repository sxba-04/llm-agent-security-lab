"""Save only changed files between simulated requests and recover the chain after VM loss."""
from pathlib import Path

from . import delta_archive, live_drill, recovery_drill


class Incremental:
    """A trusted final digest and every preceding packet are needed for a restore."""
    mode = "multi"
    archive = delta_archive

    @staticmethod
    def backup(returned: Path) -> Path:
        return returned.parent

    @staticmethod
    def recovery_paths(folder: Path, confirmations: list[dict]) -> list[tuple[Path, dict]]:
        recovery = recovery_drill._new_folder(folder / "recovery")
        return [(recovery / row["file"], row) for row in confirmations]


def run(image: Path, expected: str, directory: Path) -> dict:
    return live_drill.run(image, expected, directory, protocol=Incremental)


if __name__ == "__main__":
    live_drill.main(Incremental, __doc__)
