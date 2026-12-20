# 构建与开发指南

本文档面向无预编译 wheel 的安装场景、打包者与仓库维护者，说明 `pyvgmstream` 的源码编译前提、wheel 构建方式与本地验证流程。

## 预编译 Wheel 覆盖范围

- Python 版本：`>=3.10`（发布 workflow 覆盖 CPython `3.10`–`3.15`）
- 平台架构：Windows `x64`、Linux `x86_64`、macOS `arm64`
- 不提供 32 位及 macOS `x64` 预编译 wheel

## 源码构建前提

- **Windows**：Python `>=3.10`、CMake `>=3.20`、Visual Studio Build Tools（含 `Desktop development with C++` 工作负载）
- **macOS**：Python `>=3.10`、Xcode Command Line Tools、`brew install cmake`
- **Linux**：Python `>=3.10`、`sudo apt-get update && sudo apt-get install -y build-essential cmake git binutils`

构建时自动校验 `vendor/xiph/` 中的 `libogg 1.3.5` 与 `libvorbis 1.3.7` 源码包 SHA-256，解压编译后静态链接至原生扩展，无需系统 Vorbis 开发包或外部 codec 动态库。

## 获取源码

- **PyPI 源码包（sdist）**：已包含构建所需的 `vendor/vgmstream` 源码与 `vendor/xiph/` 压缩包，无需初始化 submodule，可强制走源码构建安装：

  ```bash
  pip install --no-binary pyvgmstream pyvgmstream
  ```

- **GitHub 仓库**：克隆时需初始化 `vendor/vgmstream` submodule：

  ```bash
  git clone --recursive https://github.com/Virace/pyvgmstream
  # 若克隆时未带子模块，在仓库根目录执行：
  git submodule update --init --recursive
  ```

## 本地安装与构建 Wheel

在仓库根目录执行：

```bash
# 从当前工作区源码安装
uv pip install .
# 或
pip install .

# 先生成 sdist，再从 sdist 构建 wheel（贴近正式发布路径）
uv build --python 3.15

# 直接从当前工作区构建 wheel
uv build --wheel --python 3.15
```

维护者一键重建并核验脚本：`scripts/build_wheels.ps1`（Windows）与 `scripts/build_wheels.sh`（Linux/macOS）。

## 本地开发与验证

开发与联调使用标准 CPython `3.15`（关闭 JIT，非自由线程构建）。

```bash
# 同步开发依赖
uv sync --dev

# 创建临时目录并运行测试
mkdir -p .temp
uv run python -m pytest

# 代码静态检查
uv run ruff check src tests
```

在安装好 wheel 或扩展的环境中，从仓库根目录运行发布前核验脚本，校验原生后端、动态库依赖、规则标识与 [tone.wem](wav-reproduction/tone.wem) 的四种 WAV 摘要：

```bash
python -I scripts/check_wheel.py
```

可编辑安装更新原生源码后若导入报 `WAV rule mismatch`，执行以下命令重新编译扩展：

```bash
uv sync --reinstall-package pyvgmstream
```
