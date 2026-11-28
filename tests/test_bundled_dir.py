"""Docker build contexts ship inside the installed package."""

from __future__ import annotations

import shutil
from pathlib import Path

import skill_warden
from skill_warden.paths import bundled_dir


class _Node:
    def __init__(
        self,
        name: str,
        payload: bytes | None = None,
        children: tuple[_Node, ...] = (),
    ) -> None:
        self.name = name
        self._payload = payload
        self._children = children

    def is_dir(self) -> bool:
        return self._payload is None

    def read_bytes(self) -> bytes:
        if self._payload is None:
            raise IsADirectoryError(self.name)
        return self._payload

    def iterdir(self) -> tuple[_Node, ...]:
        return self._children


def test_sink_context_lives_in_the_package() -> None:
    package = Path(skill_warden.__file__).resolve().parent
    context = bundled_dir("docker", "sink").resolve()
    assert context.is_relative_to(package)
    assert (context / "Dockerfile").is_file()
    assert (context / "entrypoint.sh").is_file()
    assert (context / "http_catchall.py").is_file()


def test_jail_context_lives_in_the_package() -> None:
    package = Path(skill_warden.__file__).resolve().parent
    context = bundled_dir("docker", "jail").resolve()
    assert context.is_relative_to(package)
    assert (context / "Dockerfile").is_file()
    assert (context / "run-phase.sh").is_file()


def test_bundled_dir_copies_a_tree_that_has_no_filesystem_path(monkeypatch) -> None:
    tree = _Node(
        "sink",
        children=(
            _Node("Dockerfile", b"FROM alpine\n"),
            _Node("extra", children=(_Node("note.txt", b"ok\n"),)),
        ),
    )

    class _Root:
        def joinpath(self, *parts: str) -> _Node:
            assert parts == ("docker", "sink")
            return tree

    monkeypatch.setattr("skill_warden.paths.files", lambda _package: _Root())
    found = bundled_dir("docker", "sink")
    try:
        assert found.is_dir()
        assert (found / "Dockerfile").read_bytes() == b"FROM alpine\n"
        assert (found / "extra" / "note.txt").read_bytes() == b"ok\n"
        assert not found.resolve().is_relative_to(Path(skill_warden.__file__).resolve().parent)
    finally:
        shutil.rmtree(found)
