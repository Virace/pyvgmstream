"""检查、隔离验证或采用 vgmstream 子模块的指定提交。"""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import mkdtemp


ROOT = Path(__file__).resolve().parents[1]
MODULE = Path("vendor/vgmstream")
LOCK = Path("vendor/manifest/vgmstream.lock.json")
REPOSITORY = "https://github.com/vgmstream/vgmstream"
# 保留未提交的本仓实现以便适配候选，排除仓库其他位置的本地材料。
CANDIDATE_INPUTS = (
    "CMakeLists.txt", "pyproject.toml", "README.md", "LICENSE", "LICENSES",
    "THIRD_PARTY_NOTICES.md", "cmake", "src", "vendor/manifest", "vendor/xiph",
    "scripts/check_wheel.py", "docs/wav-reproduction/tone.wem", "lite", "web",
)


def _git(*args: str, cwd: Path = ROOT / MODULE) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, text=True, encoding="utf-8").strip()


def _check(root: Path = ROOT) -> None:
    """与正常构建共用校验入口，避免维护两套 gitlink 和归档规则。"""
    subprocess.run(["cmake", "-P", "cmake/verify_vgmstream.cmake"], cwd=root, check=True)


def _snapshot(commit: str, paths: list[str], target: Path | None = None) -> str:
    """按提交对象计算源码子集摘要，可同时展开到全新的候选目录。"""
    data = subprocess.check_output(
        ["git", "archive", "--format=tar", commit, "--", *paths], cwd=ROOT / MODULE
    )
    digest = sha256(f"{commit}\n".encode())
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        for member in sorted(archive.getmembers(), key=lambda item: item.name):
            if member.isdir():
                continue
            path = Path(member.name)
            if not member.isfile() or path.anchor or ".." in path.parts:
                raise ValueError(f"Unexpected archive entry: {member.name}")
            with archive.extractfile(member) as reader:
                content = reader.read()
            checksum = sha256(content.replace(b"\r\n", b"\n")).hexdigest()
            digest.update(f"{checksum}  {member.name}\n".encode())
            if target is not None:
                dest = target / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as writer:
                    writer.write(content)
    return digest.hexdigest()


def _lock_bytes(base: bytes, commit: str, target: Path | None = None) -> bytes:
    manifest = json.loads(base)
    manifest["pinned_commit"] = commit
    manifest["source_sha256"] = _snapshot(commit, manifest["source_paths"], target)
    return (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()


def _verify(base: bytes, commit: str) -> None:
    """用未提交的包装层和指定上游构建独立 wheel，通过安装检查后才记录结果。"""
    parent = ROOT / ".temp" / "native-profiles"
    parent.mkdir(parents=True, exist_ok=True)
    work = Path(mkdtemp(prefix=f"candidate-{commit[:8]}-", dir=parent))
    root = work / "source"
    print(f"Candidate: {work}", flush=True)
    files = _git(
        "ls-files", "-z", "--cached", "--others", "--exclude-standard",
        "--", *CANDIDATE_INPUTS, cwd=ROOT,
    )
    for name in files.split("\0"):
        if not name or not (ROOT / name).is_file():
            continue
        if (ROOT / name).is_symlink() or not (ROOT / name).resolve().is_relative_to(ROOT):
            raise ValueError(f"Unexpected candidate symlink: {name}")
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    (root / LOCK).write_bytes(_lock_bytes(base, commit, root / MODULE))
    _check(root)
    dist = work / "dist"
    subprocess.run(
        ["uv", "build", "--wheel", "--python", sys.executable, "--out-dir", dist],
        env={**os.environ, "SKBUILD_BUILD_DIR": str(work / "build")},
        cwd=root, check=True,
    )
    wheel, = dist.glob("*.whl")
    env = work / "venv"
    subprocess.run(["uv", "venv", "--python", sys.executable, env], cwd=work, check=True)
    subprocess.run(
        ["uv", "pip", "install", "--python", env, "--no-deps", wheel], cwd=work, check=True
    )
    subprocess.run(
        ["uv", "run", "--no-project", "--offline", "--python", env,
         "python", "-IB", "scripts/check_wheel.py"],
        cwd=root, check=True,
    )
    record = {"base": sha256(base).hexdigest(), "commit": commit}
    (work / "verified.json").write_text(json.dumps(record) + "\n", encoding="utf-8")
    print(f"Verified {commit} in {work}")


def _adopt(base: bytes, commit: str, work: Path) -> None:
    """仅采用当前基线验证过的提交，不覆盖子模块内改动或暂存其他文件。"""
    record = json.loads((work / "verified.json").read_bytes())
    if record != {"base": sha256(base).hexdigest(), "commit": commit}:
        raise ValueError("Candidate verification does not match the current lock and requested SHA")
    new = _lock_bytes(base, commit)
    if new != (work / "source" / LOCK).read_bytes():
        raise ValueError("Verified source manifest no longer matches the candidate")
    previous = json.loads(base)["pinned_commit"]
    lock = ROOT / LOCK
    _check()
    if lock.read_bytes() != base:
        raise ValueError("Lock changed during verification")
    _git("checkout", "--detach", "--no-overwrite-ignore", commit)
    try:
        lock.write_bytes(new)
        _git("add", "--", MODULE.as_posix(), cwd=ROOT)
        _check()
    except BaseException:
        # 只回退本次改动，不使用强制检出，不重置父仓的其他暂存项。
        _git("checkout", "--detach", "--no-overwrite-ignore", previous)
        _git("add", "--", MODULE.as_posix(), cwd=ROOT)
        lock.write_bytes(base)
        raise
    print(f"Adopted {commit}. Only the gitlink has been staged. Review {LOCK} and revision references.")


def main() -> int:
    """运行维护命令。默认仅核对本机，不联网、不变更检出。"""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--print-target", action="store_true", help="显示受管子模块路径")
    mode.add_argument("--check", action="store_true", help="核对父仓索引、工作区和源码清单")
    mode.add_argument("--compare", metavar="SHA", help="显示与锁定版的提交和文件差异")
    mode.add_argument("--verify", metavar="SHA", help="在独立目录构建、安装并检查候选 wheel")
    mode.add_argument("--adopt", metavar="SHA", help="采用已验证的提交并更新 gitlink 与锁文件")
    parser.add_argument("--fetch", action="store_true", help="从官方仓库获取指定的完整 SHA")
    parser.add_argument("--candidate", type=Path, help="本次 --verify 输出的目录")
    args = parser.parse_args()
    if args.print_target:
        print(ROOT / MODULE)
        return 0
    commit = args.compare or args.verify or args.adopt
    if commit is not None and not re.fullmatch("[0-9a-f]{40}", commit):
        parser.error("use a full 40-character commit SHA")
    if bool(args.adopt) != bool(args.candidate):
        parser.error("--adopt and --candidate must be used together")
    if args.fetch and not (args.compare or args.verify):
        parser.error("--fetch requires --compare or --verify")
    try:
        if not (ROOT / ".git").exists():
            raise ValueError("Run from a Git checkout, not an unpacked sdist")
        _check()
        if not commit:
            return 0
        base = (ROOT / LOCK).read_bytes()
        pin = json.loads(base)["pinned_commit"]
        if args.fetch:
            _git("fetch", "--no-tags", "--no-recurse-submodules", REPOSITORY, commit)
        if _git("cat-file", "-t", commit) != "commit":
            raise ValueError(f"Not a commit: {commit}")
        if args.compare:
            print(_git("log", "--oneline", f"{pin}..{commit}"))
            print(_git("diff", "--stat", pin, commit))
        elif args.verify:
            _verify(base, commit)
        else:
            _adopt(base, commit, args.candidate)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        parser.exit(1, f"Upstream check failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
