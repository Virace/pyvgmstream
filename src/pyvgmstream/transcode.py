"""批量 WAV 转码能力。

该模块负责把目录扫描、多进程调度和单文件流式导出组合成稳定的
Python API，避免下游直接复用脚本逻辑。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from itertools import islice
import os
from pathlib import Path
from queue import SimpleQueue
from threading import Thread

from ._paths import PathInput, resolve_export_paths, resolve_root, validate_export_paths
from ._wav import write_wav_file
from .api import open_stream
from .models import DecodeConfig, DecodeResult


DEFAULT_CHUNK_FRAMES = 65536
DEFAULT_MAX_WORKERS = min(os.cpu_count() or 1, 8)
DEFAULT_DISPATCH_CHUNKSIZE = 1


@dataclass(frozen=True, slots=True)
class BatchTranscodeItemResult:
    """单个输入文件的转码结果，失败或无对应规则时 `wav_rule` 为 `None`。"""

    source_path: Path
    output_path: Path
    frame_count: int
    byte_count: int
    error: str | None = None
    wav_rule: str | None = None

    @property
    def success(self) -> bool:
        """当前条目是否成功转码。"""

        return self.error is None


@dataclass(frozen=True, slots=True)
class BatchTranscodeProgress:
    """一批转码任务的进度快照。

    Attributes:
        completed_count: 已完成的条目数。
        total_count: 当前批次的总条目数。
        failed_count: 当前已失败的条目数。
    """

    completed_count: int
    total_count: int
    failed_count: int


ProgressCallback = Callable[[BatchTranscodeProgress], object]


@dataclass(frozen=True, slots=True)
class BatchTranscodeSummary:
    """一批转码任务的汇总结果。"""

    input_root: Path | None
    output_root: Path | None
    processed_count: int
    failed_count: int
    results: tuple[BatchTranscodeItemResult, ...]

    @property
    def success_count(self) -> int:
        """成功转码的条目数。"""

        return self.processed_count - self.failed_count


class _ProgressRelay:
    """异步转发进度回调。"""

    def __init__(self, callback: ProgressCallback | None) -> None:
        self._callback = callback
        self._queue: SimpleQueue[BatchTranscodeProgress | None] | None = None
        self._thread: Thread | None = None

        if callback is None:
            return

        self._queue = SimpleQueue()
        self._thread = Thread(
            target=self._run,
            name="pyvgmstream-transcode-progress",
            daemon=True,
        )
        self._thread.start()

    def notify(self, progress: BatchTranscodeProgress) -> None:
        """推送最新进度。"""

        if self._queue is None:
            return

        self._queue.put(progress)

    def close(self) -> None:
        """关闭进度转发器。"""

        if self._queue is None:
            return

        self._queue.put(None)

    def _run(self) -> None:
        """消费后台队列并调用用户回调。"""

        assert self._callback is not None
        assert self._queue is not None

        while True:
            progress = self._queue.get()
            if progress is None:
                return

            try:
                self._callback(progress)
            except Exception:
                continue


def iter_sources(input_root: Path, pattern: str = "*.wem") -> Iterable[Path]:
    """递归扫描输入目录下匹配的音频文件。"""

    yield from input_root.rglob(pattern)


def build_output_path(source_path: Path, input_root: Path | None, output_root: Path) -> Path:
    """根据输入根目录推导输出 WAV 路径。"""

    if input_root is None:
        return output_root / f"{source_path.stem}.wav"
    if source_path == input_root or not source_path.is_relative_to(input_root):
        raise ValueError(f"source {source_path} must be under input_root {input_root}")
    return (output_root / source_path.relative_to(input_root)).with_suffix(".wav")


def transcode_one(
    source_path: PathInput,
    output_path: PathInput,
    *,
    chunk_frames: int = DEFAULT_CHUNK_FRAMES,
    config: DecodeConfig | None = None,
) -> DecodeResult:
    """把单个输入文件流式导出为 WAV。

    Raises:
        ValueError: 输出与输入指向同一文件，或分块帧数不为正。
    """

    source, target = resolve_export_paths(source_path, output_path)
    return write_wav_file(target, open_stream(source, config=config), chunk_frames)


def _run_transcode_job(
    paths: tuple[Path, Path], *, chunk_frames: int, config: DecodeConfig | None
) -> BatchTranscodeItemResult:
    """使用父进程已核对的路径转码，单条解码或写入失败保留在结果中。"""

    source_path, output_path = paths
    try:
        result = write_wav_file(output_path, open_stream(source_path, config=config), chunk_frames)
    except Exception as exc:
        return BatchTranscodeItemResult(
            source_path=source_path,
            output_path=output_path,
            frame_count=0,
            byte_count=0,
            error=f"{type(exc).__name__}: {exc}",
        )

    return BatchTranscodeItemResult(
        source_path=source_path,
        output_path=result.output_path,
        frame_count=result.frame_count,
        byte_count=result.byte_count,
        wav_rule=result.wav_rule,
        error=None,
    )


def _collect_summary(
    results_iter: Iterable[BatchTranscodeItemResult],
    *,
    input_root: Path | None,
    output_root: Path,
    total_count: int,
    progress_callback: ProgressCallback | None,
) -> BatchTranscodeSummary:
    """消费结果迭代器并汇总最终状态。"""

    results: list[BatchTranscodeItemResult] = []
    failed_count = 0
    relay = _ProgressRelay(progress_callback)

    try:
        for completed_count, result in enumerate(results_iter, start=1):
            results.append(result)
            if not result.success:
                failed_count += 1

            relay.notify(
                BatchTranscodeProgress(
                    completed_count=completed_count,
                    total_count=total_count,
                    failed_count=failed_count,
                )
            )
    finally:
        relay.close()

    return BatchTranscodeSummary(
        input_root=input_root,
        output_root=output_root,
        processed_count=len(results),
        failed_count=failed_count,
        results=tuple(results),
    )


def transcode_many(
    sources: Iterable[PathInput],
    output_root: PathInput,
    *,
    input_root: PathInput | None = None,
    workers: int = DEFAULT_MAX_WORKERS,
    chunk_frames: int = DEFAULT_CHUNK_FRAMES,
    dispatch_chunksize: int = DEFAULT_DISPATCH_CHUNKSIZE,
    config: DecodeConfig | None = None,
    progress_callback: ProgressCallback | None = None,
) -> BatchTranscodeSummary:
    """批量转码任意来源的输入文件列表。

    Args:
        sources: 待转码的输入文件路径序列。
        output_root: 输出 WAV 文件的根目录。
        input_root: 输入根目录。提供后会保留相对目录结构。
        workers: 转码使用的进程数。
        chunk_frames: 每次从流中读取的 PCM 帧数。
        dispatch_chunksize: 多进程派发时每批任务的块大小。
        config: 可选的解码配置。
        progress_callback: 异步接收进度快照的通知回调。回调异常不会中断转码。

    Returns:
        当前批次的转码汇总结果。

    Raises:
        ValueError: 输入不在指定根目录内、目标重复或目标与输入重合。整批在写入前拒绝。
    """

    resolved_output_root = resolve_root(output_root)
    resolved_input_root = None if input_root is None else resolve_root(input_root)
    worker_count = max(int(workers), 1)
    resolved_chunk_frames = max(int(chunk_frames), 1)
    resolved_dispatch_chunksize = max(int(dispatch_chunksize), 1)

    paths = []
    for source in sources:
        source_path = resolve_root(source)
        target = build_output_path(source_path, resolved_input_root, resolved_output_root)
        paths.append((source_path, target.resolve()))
    validate_export_paths(paths)
    total_count = len(paths)
    run_job = partial(_run_transcode_job, chunk_frames=resolved_chunk_frames, config=config)

    if worker_count == 1 or not paths:
        results_iter = map(run_job, paths)
        return _collect_summary(
            results_iter,
            input_root=resolved_input_root,
            output_root=resolved_output_root,
            total_count=total_count,
            progress_callback=progress_callback,
        )

    with ProcessPoolExecutor(max_workers=worker_count) as executor:
        results_iter = executor.map(run_job, paths, chunksize=resolved_dispatch_chunksize)
        return _collect_summary(
            results_iter,
            input_root=resolved_input_root,
            output_root=resolved_output_root,
            total_count=total_count,
            progress_callback=progress_callback,
        )


def transcode_tree(
    input_root: PathInput,
    output_root: PathInput,
    *,
    workers: int = DEFAULT_MAX_WORKERS,
    chunk_frames: int = DEFAULT_CHUNK_FRAMES,
    dispatch_chunksize: int = DEFAULT_DISPATCH_CHUNKSIZE,
    limit: int | None = None,
    pattern: str = "*.wem",
    config: DecodeConfig | None = None,
    progress_callback: ProgressCallback | None = None,
) -> BatchTranscodeSummary:
    """递归扫描目录并批量转码为 WAV。

    Args:
        input_root: 递归扫描的输入目录。
        output_root: 输出 WAV 文件的根目录。
        workers: 转码使用的进程数。
        chunk_frames: 每次从流中读取的 PCM 帧数。
        dispatch_chunksize: 多进程派发时每批任务的块大小。
        limit: 仅处理前 N 个匹配文件。
        pattern: 递归扫描时使用的 glob 模式。
        config: 可选的解码配置。
        progress_callback: 异步接收进度快照的通知回调。回调异常不会中断转码。

    Returns:
        当前批次的转码汇总结果。

    Raises:
        FileNotFoundError: 输入根目录不存在或不是目录。
        ValueError: 扫描结果越界、目标重复或目标与输入重合。
    """

    resolved_input_root = resolve_root(input_root)
    if not resolved_input_root.is_dir():
        raise FileNotFoundError(f"input root does not exist or is not a directory: {resolved_input_root}")

    source_iter = iter_sources(resolved_input_root, pattern=pattern)
    if limit is not None:
        source_iter = islice(source_iter, max(int(limit), 0))

    return transcode_many(
        source_iter,
        output_root,
        input_root=resolved_input_root,
        workers=workers,
        chunk_frames=chunk_frames,
        dispatch_chunksize=dispatch_chunksize,
        config=config,
        progress_callback=progress_callback,
    )
