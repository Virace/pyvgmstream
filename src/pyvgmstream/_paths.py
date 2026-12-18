"""单文件与批量导出共用的路径解析和冲突检查。"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from os import PathLike
from pathlib import Path
from time import sleep


PathInput = str | PathLike[str]
_PathKey = Path | tuple[int, int]


def resolve_root(path_text: PathInput) -> Path:
    """展开用户目录并解析相对路径、符号链接与目录联接。"""

    return Path(path_text).expanduser().resolve()


def _path_keys(path: Path) -> Iterator[_PathKey]:
    """沿用本平台的 Path 比较规则，用文件标识补充识别硬链接。"""

    yield path
    try:
        info = path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return
    if info.st_ino:
        yield info.st_dev, info.st_ino


def validate_export_paths(paths: Sequence[tuple[Path, Path]]) -> None:
    """检查已解析的输入输出对，包含前一项输出指向后续输入的情况。

    Raises:
        ValueError: 输出相互冲突，或输出会替换任一输入。
    """

    inputs = {key: source for source, _ in paths for key in _path_keys(source)}
    outputs: dict[_PathKey, tuple[Path, Path]] = {}
    for source, target in paths:
        for key in _path_keys(target):
            if key in inputs:
                raise ValueError(f"output {target} for {source} conflicts with input {inputs[key]}")
            if key in outputs:
                other_source, other_target = outputs[key]
                raise ValueError(
                    f"conflicting outputs: {other_source} -> {other_target} and {source} -> {target}"
                )
            outputs[key] = source, target

    # 目标不能同时充当另一目标的目录，例如 A.wav 和 A.wav/B.wav。
    checked: set[Path] = set()
    for source, target in paths:
        for parent in target.parents:
            if parent in checked:
                break
            if parent in outputs:
                other_source, _ = outputs[parent]
                raise ValueError(
                    f"output {parent} for {other_source} is a directory required by {source} -> {target}"
                )
            checked.add(parent)


def resolve_export_paths(source: PathInput, target: PathInput) -> tuple[Path, Path]:
    """在打开单文件输入前解析路径并拒绝原地覆盖。"""

    paths = resolve_root(source), resolve_root(target)
    validate_export_paths([paths])
    return paths


def replace_output(pending: Path, target: Path) -> None:
    """原子替换目标，Windows 短暂拒绝替换时仅重试一次。"""

    try:
        pending.replace(target)
    except PermissionError as exc:
        if getattr(exc, "winerror", None) != 5:
            raise
        sleep(0.01)
        pending.replace(target)
