"""为 GitHub Actions 校验目标产品，只向工作流输出已核对的标签。"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib
from urllib.error import HTTPError
from urllib.request import urlopen

VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
REPOSITORY = "git+https://github.com/Virace/pyvgmstream.git"


def _npm_mode(version: str, previous: str) -> str:
    """新包交给维护者首次暂存。已有发布记录时不能把 registry 故障当成首发。"""
    try:
        with urlopen("https://registry.npmjs.org/vgmstream-lite", timeout=20) as response:
            package = json.load(response)
    except HTTPError as exc:
        if exc.code == 404 and not previous:
            return "bootstrap"
        raise SystemExit(f"Cannot verify vgmstream-lite on npm (HTTP {exc.code})") from exc

    if package.get("name") != "vgmstream-lite" or package.get("repository", {}).get("url") != REPOSITORY:
        raise SystemExit("Check the npm package name and repository before publishing")
    if version in package["versions"]:
        raise SystemExit(f"vgmstream-lite@{version} already exists on npm")
    return "oidc"


def main() -> None:
    """手动运行只构建。推送标签时核对本产品的清单和 main 历史。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", choices=("python", "web"))
    product = parser.parse_args().product
    event = os.environ["GITHUB_EVENT_NAME"]
    if event == "workflow_dispatch":
        return
    if event != "push" or os.environ["GITHUB_REF_TYPE"] != "tag":
        raise SystemExit("Expected a tag push")

    if product == "python":
        package = tomllib.loads(Path("pyproject.toml").read_bytes().decode())["project"]
        name, prefix = "pyvgmstream", "v"
    else:
        package = json.loads(Path("web/package.json").read_bytes())
        name, prefix = "vgmstream-lite", "web-v"

    version = package["version"]
    tag = os.environ["GITHUB_REF_NAME"]
    if package["name"] != name or not re.fullmatch(VERSION, version):
        raise SystemExit(f"Expected a {name} manifest with a numeric X.Y.Z version")
    if tag != prefix + version:
        raise SystemExit(f"Expected {name} release tag {prefix}{version}, got {tag}")
    try:
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", "HEAD", "refs/remotes/origin/main"], check=True
        )
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Cannot verify {tag} is part of main") from exc

    # 同一提交可以有两个产品的标签。只用同产品的前一版生成发布说明。
    tags = subprocess.check_output(
        ["git", "tag", "--merged", "HEAD", "--sort=-version:refname", "--list", f"{prefix}[0-9]*"],
        text=True,
    )
    same_product = re.compile(prefix + VERSION)
    previous = next((t for t in tags.splitlines() if t != tag and same_product.fullmatch(t)), "")
    if product == "web":
        print(f"npm={_npm_mode(version, previous)}")
    print(f"tag={tag}")
    print(f"previous={previous}")


if __name__ == "__main__":
    main()
