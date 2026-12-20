"""同机比较已安装的 pyvgmstream 或 vgmstream-lite，输出分项耗时和退步项。"""

from __future__ import annotations

import argparse
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median
from struct import pack, pack_into
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BLOCKS = 16386
HOP = 512
ROUNDS = 5
SEEK = (50, 90, 70)
# 官方 vgmstream-cli -i -W 4 的原始采样及 FFmpeg 无抖动量化结果，不含 WAV 头。
DIGESTS = {
    "pcm16": "c89e6aa4cec02967d2f736c3b22227d7bb87a57752cce9ef39822addb5ef0f24",
    "float": "dafb58395d759c06018851c110b8eb11997b0bdd4b7d20d4ad48b0144e126109",
}


def _make_wem(indexed: bool) -> bytes:
    """生成同一段非静音的 Wwise v62 音频，表项指向目标块的预滚包。"""
    # 自制单声道 setup，含两字节长度。aoTuV 603 码本 0 和 103，
    # 单个 floor1、residue1 和短块模式。两个块长相同，使用标准音频包。
    setup = bytes.fromhex("1d0001009c0104000024402000000001008000008000002200000000000000")
    # 首包预滚。每包 3 字节，改变 floor 的起始振幅，使错位跳播可观测。
    audio = b"".join(pack("<HBH", 3, 0x6A + 4 * (i % 31), 0x1393) for i in range(BLOCKS + 1))
    seek = b""
    if indexed:
        seek = pack("<HH", HOP, len(setup) + 5) + pack("<HH", HOP, 5) * (BLOCKS - 1)
    fmt = bytearray(66)
    pack_into("<HHIIHHHHI", fmt, 0, 0xFFFF, 1, 44100, 431, 0, 0, 48, 0, 0x3101)
    pack_into("<I", fmt, 24, BLOCKS * HOP)
    pack_into("<II", fmt, 40, len(seek), len(seek) + len(setup))
    fmt[-2:] = bytes([10, 10])
    data = seek + setup + audio
    body = b"WAVEfmt " + pack("<I", len(fmt)) + fmt + b"data" + pack("<I", len(data)) + data
    return b"RIFF" + pack("<I", len(body)) + body


def _measure(product: str, target: Path, request: bytes) -> dict:
    """分开加载两个版本，避免 Python 扩展或 WASM 模块缓存串用。"""
    if product == "web":
        command = ["node", HERE / "lite.mjs", target.absolute()]
    else:
        # 不解引用 venv 的 python 符号链接。
        command = [target.absolute(), "-I", "-B", HERE / "standard.py"]
    result = subprocess.run(
        command, input=request, stdout=subprocess.PIPE, check=True,
        env={**os.environ, "PYTHON_JIT": "0"},
    )
    run = json.loads(result.stdout)
    run["median_ms"] = {key: median(times) for key, times in run["samples_ms"].items()}
    return run


def _compare(product: str, candidate: dict, baseline: dict | None) -> tuple[str, list[str]]:
    """逐项判定，首个 Web 版本也要显著快于同一音频的无表路径。"""
    current = candidate["median_ms"]
    previous = baseline["median_ms"] if baseline else {}
    if baseline and (baseline["runtime"] != candidate["runtime"] or previous.keys() != current.keys()):
        raise ValueError("Runtime or measured operations differ between versions")

    def label(run: dict) -> str:
        return f'{run["version"]} ({run["sha256"][:12]})'

    title = f'{product} · {candidate["runtime"]} · '
    if baseline:
        title += f"{label(baseline)} -> "
    title += label(candidate)
    lines = [title, "", "| Operation | Base ms | New ms | Change | Result |", "|---|---:|---:|---:|---|"]
    failures = []
    for key, value in current.items():
        reasons = []
        old = delta = "—"
        if baseline:
            before = previous[key]
            old, delta = f"{before:.3f}", f"{value / before - 1:+.1%}"
            if value > before * 1.25 and value - before > 0.5:
                reasons.append("regression")
        if product == "web" and key.startswith("indexed.seek"):
            control = current[key.replace("indexed.", "linear.")]
            if value > min(10, control / 5):
                reasons.append("slow indexed seek")
        status = ", ".join(reasons) or "ok"
        if reasons:
            failures.append(f"{key}: {status}")
        lines.append(f"| {key} | {old} | {value:.3f} | {delta} | {status} |")
    return "\n".join(lines), failures


def main() -> int:
    """运行候选包及可选的基准包，保留原始计时，性能回退时返回非零。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("python", "web"))
    parser.add_argument("candidate", type=Path, help="已安装 wheel 的 Python 解释器或 Web 包目录")
    parser.add_argument("--baseline", type=Path, help="上一版解释器或 Web 包目录")
    parser.add_argument("--output", type=Path, help="保存本次结果的 JSON 路径")
    args = parser.parse_args()
    inputs = {"indexed": _make_wem(True), "linear": _make_wem(False)}
    spec = {"digests": DIGESTS, "frames": BLOCKS * HOP, "block": 4096, "seek": SEEK, "rounds": ROUNDS}
    encoded = {name: b64encode(data).decode() for name, data in inputs.items()}
    request = json.dumps({**spec, "inputs": encoded}).encode()
    baseline = _measure(args.product, args.baseline, request) if args.baseline else None
    candidate = _measure(args.product, args.candidate, request)
    summary, failures = _compare(args.product, candidate, baseline)
    print(summary)
    if args.output:
        report = {
            "schema": 1, "product": args.product, "utc": datetime.now(timezone.utc).isoformat(),
            "platform": platform.platform(), "cpu": platform.processor(), "commit": os.getenv("GITHUB_SHA"),
            "workload": spec,
            "inputs": {name: sha256(data).hexdigest() for name, data in inputs.items()},
            "baseline": baseline, "candidate": candidate, "failures": failures,
        }
        if baseline:
            report["change_percent"] = {
                key: (value / baseline["median_ms"][key] - 1) * 100
                for key, value in candidate["median_ms"].items()
            }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if path := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as stream:
            print(summary, file=stream)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
