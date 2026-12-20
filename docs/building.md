# 构建与开发指南

本文档面向无预编译 wheel 的安装场景、打包者与仓库维护者，说明 Python wheel、独立 Native 与 Web Lite 的构建和验证。

## 预编译 Wheel 覆盖范围

- Python 版本：`>=3.10`（发布 workflow 覆盖 CPython `3.10`–`3.15`）
- 平台架构：Windows `x64`、Linux `x86_64`、macOS `arm64`
- 不提供 32 位及 macOS `x64` 预编译 wheel

## 源码构建前提

- **Windows**：Python `>=3.10`、CMake `>=3.20`、Visual Studio Build Tools（含 `Desktop development with C++` 工作负载）
- **macOS**：Python `>=3.10`、Xcode Command Line Tools、`brew install cmake`
- **Linux**：Python `>=3.10`、`sudo apt-get update && sudo apt-get install -y build-essential cmake git binutils`

构建时自动校验 `vendor/xiph/` 中的 `libogg 1.3.5` 与 `libvorbis 1.3.7` 源码包 SHA-256，解压编译后静态链接至原生扩展，无需系统 Vorbis 开发包或外部 codec 动态库。Git 检出和 sdist 都使用 [vgmstream 锁文件](../vendor/manifest/vgmstream.lock.json) 核对上游源码。常规构建不访问上游网络。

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

  配置时会核对父仓索引中的 gitlink、子模块 HEAD、锁定提交和源码摘要。子模块缺失、错版或有本地文件时，先用 `git -C vendor/vgmstream status --short --ignored` 查看并保留本地工作，再恢复锁定版本。升级和回退见[上游维护入口](developer-upstream-binding.md#同步上游)。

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

在安装好 wheel 或扩展的环境中，从仓库根目录运行发布前核验脚本，校验原生后端、实际编入的上游 SHA、动态库依赖、规则标识与 [tone.wem](wav-reproduction/tone.wem) 的四种 WAV 摘要：

```bash
python -I scripts/check_wheel.py
```

可编辑安装更新原生源码或切换子模块后，执行以下命令重新编译扩展：

```bash
uv sync --reinstall-package pyvgmstream
```

## 独立构建 Native

从 Git 检出根目录运行。示例使用 Ninja 和 Release 配置。Windows 可在 VS DevShell 中执行。Standard 仅需 CMake、Git 和 C/C++17 工具链。

```sh
cmake -S src/native -B .temp/standard -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build .temp/standard --parallel
.temp/standard/vgmstream-render docs/wav-reproduction/tone.wem .temp/standard/tone.wav pcm16
```

Lite 额外使用 [Tree-sitter 与 C 语法包](../lite/requirements.txt)。创建仅用于生成源码的环境，以下命令的 `<python>` 在 Windows 替换为 `.temp/lite-tools/Scripts/python.exe`，在 Linux 与 macOS 替换为 `.temp/lite-tools/bin/python`。传给 CMake 时使用该解释器的绝对路径。

```sh
uv venv --python 3.15 .temp/lite-tools
uv pip install --python .temp/lite-tools -r lite/requirements.txt
cmake -S lite -B .temp/lite -G Ninja -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE=<python>
cmake --build .temp/lite --parallel
.temp/lite/vgmstream-render docs/wav-reproduction/tone.wem .temp/lite/tone.wav pcm16 --memory
```

两种规格均提供 `vgmstream-render INPUT NEW.wav auto|pcm16|pcm24|pcm32|float [--memory]`。程序使用默认子流并忽略循环，目标必须是新文件。`--memory` 让解码器从内存打开同一原件。退出码为零时核对程序输出的修订、帧数、实际格式和规则，再按 [WAV 规范](wav-reproduction/README.md#校验样本与基准摘要) 比较完整文件。Git 增量构建也核对子模块状态和 gitlink。

## 构建 Web Lite

使用相同的 Lite 解释器，另行准备 [Emscripten SDK](https://emscripten.org/docs/getting_started/downloads.html)、Node.js 和 npm。已验证的组合为 Emscripten 7.0.5、Node.js 24.22.2、npm 11.19.1。确认 `emcmake` 和 `emcc` 来自同一 SDK，使用独立构建目录。

```sh
emcmake cmake -S web -B .temp/web -G Ninja -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE=<python>
cmake --build .temp/web --parallel
cmake --install .temp/web --prefix .temp/web/package
npm pack ./.temp/web/package --ignore-scripts
```

在消费项目中用 `npm install ./vgmstream-lite-0.1.0.tgz` 安装，按实际版本替换文件名。使用 `--prefix` 时传入归档的绝对路径，避免 npm 把 `dist/文件名` 解析为 GitHub 仓库。[Web 包说明](../web/README.md) 列出 WASM 资源定位、原件读取、试听与按块保存用法。验收时先对照同版 Native Lite，再从浏览器的实际保存目标回读完整文件。样本与验证边界见[能力矩阵](capability-matrix.md#web-lite)。

## 发版前性能对比

在同一台机器上用[跑分入口](../benchmarks/run.py)比较两个已安装的包。Python 传入两个虚拟环境的解释器，Web 传入解包后含 `index.js` 和 WASM 的包目录。仅测候选版时省略 `--baseline`。从仓库根运行，Windows 将示例中的 `bin/python` 换成 `Scripts/python.exe`。

```sh
uv run --no-sync python benchmarks/run.py python .venv/bin/python --baseline .temp/previous/bin/python --output .temp/benchmarks/python.json
uv run --no-sync python benchmarks/run.py web .temp/web/package --baseline .temp/previous/package --output .temp/benchmarks/web.json
```

每项预热一次，记录五次耗时并比较中位数。正百分比表示变慢。JSON 保留软硬件环境、版本、上游修订、输入与运行文件摘要、各轮毫秒数和触发项。同一版本号的不同构建可按摘要区分。

- `indexed` 和 `linear` 使用同一段自制 Wwise Vorbis v62 单声道音频（44.1 kHz，8,389,632 帧），分别带定位表和不带定位表。计时包括内存打开、首读 4096 帧，随后按 50% → 90% → 70% 连续跳播。每次跳播计入紧接着读取 4096 帧的时间，逐段核对帧号和 PCM。
- 在带表原件上分别计时 PCM16、Float32 整段 WAV 导出。Web 测到 Blob 返回，Python 测到 bytes 返回。计时外按[独立复现路径](wav-reproduction/README.md)核对采样摘要，Float32 来自官方 CLI，PCM16 由 FFmpeg 无抖动量化。版本对比只在同一产品、同一运行时版本间进行。
- 任一项耗时增加超过 25% 且增加超过 0.5 ms 时返回非零。Web 各次带表跳播还须同时满足不超过 10 ms 和无表对应耗时的 20%，首发即检查。帧号、窗口或采样摘要错误也会失败。

两条发布工作流均在创建 Release 前检查实际制品。Python 选取 Linux x86_64 的 CPython 3.15 wheel，Web 使用安装后的 tgz。手动运行时对照同产品的最高正式 Release，标签构建对照发布检查选出的上一版。缺少预期制品时中止。分项结果显示在 Actions 摘要中，原始数据单独保存在 `benchmark-python` 或 `benchmark-web` 制品中，性能回退时仍保留报告。

## 独立发布 Python 与 Web

发布哪个包，就为哪个包准备版本和标签。共享 Native、上游修订或 WAV 规则变化时，分别评估两端是否需要发布。同一提交可以使用两个不同标签，任一产品都可单独发版。推送普通分支不会发布。两条工作流都可从 Actions 手动运行，只上传构建制品供下载。

| 发布目标 | 版本来源 | 新建标签 | 工作流和环境 | 发布内容 |
| --- | --- | --- | --- | --- |
| Python Standard | `pyproject.toml` 的 `project.version` | `vX.Y.Z` | [release.yml](../.github/workflows/release.yml) · `pypi` | GitHub Release、PyPI 的 wheels 和 sdist |
| Web Lite | `web/package.json` 的 `version` | `web-vX.Y.Z` | [release-web.yml](../.github/workflows/release-web.yml) · `npm` | GitHub Release 的 tgz 和 SHA256SUMS、npm 的同一份 tgz |

`X.Y.Z` 为三个数字段。标签须指向已进入 `main` 历史的提交。[发布检查](../.github/scripts/prepare_release.py)只读取目标产品的清单，核对包名和版本，并用同产品标签确定发布说明的比较起点。Web Release 不占用仓库的 Latest。两条工作流的发布权限、制品和重试相互独立。

- Python 发版时同步 `src/pyvgmstream/__init__.py` 的 `__version__`、顶层 CMake 的默认版本、`uv.lock` 和公开版本断言。保留 PyPI Trusted Publisher 绑定的 `release.yml` 文件名及 `pypi` 环境。
- Web 只在安装后的目录执行 `npm pack`。工作流把得到的 tgz 安装到独立消费目录，再用 [check_package.mjs](../web/check_package.mjs) 从包入口加载 WASM，核对上游修订和四种完整 WAV。发布时复用该归档，源码目录 `web/` 不含编译产物。

### npm 首发

首次推送 Web 标签时，如果 npm 公开 registry 对该包返回 404 且没有更早的 Web 标签，工作流创建 GitHub Release 并提示维护者完成首发。此时 npm 上尚无可安装的版本。已有 Web 标签时遇到 404、其他请求错误、同名包的仓库不符或版本已存在，工作流会中止。

1. 从该 Web Release 下载 tgz 和 `SHA256SUMS`，在同一目录核对摘要。确认 npm 登录身份和包名，准备好维护者的双因素认证。下面以 0.1.0 为例，实际操作时使用该次标签对应的文件。

   ```powershell
   Get-FileHash -Algorithm SHA256 -LiteralPath .\vgmstream-lite-0.1.0.tgz
   Get-Content -LiteralPath .\SHA256SUMS
   npm whoami --registry=https://registry.npmjs.org
   npm stage publish ./vgmstream-lite-0.1.0.tgz --access public --ignore-scripts --registry=https://registry.npmjs.org
   ```

2. 在 npmjs.com 上核对待审的包名、版本与内容，由维护者批准该版本。用 `npm view vgmstream-lite@0.1.0 version dist.integrity --registry=https://registry.npmjs.org` 确认结果。首版不需要重复推送标签。参见 [npm 创建新包](https://github.blog/changelog/2026-10-02-npm-staged-publishing-now-supports-creating-new-packages/) 和 [暂存与批准](https://docs.npmjs.com/cli/v11/commands/npm-stage/)。

### npm 后续自动发布

在第一次自动发布前，为 GitHub 仓库准备 `npm` 环境，建议仅允许 `web-v*` 标签部署。在 npmjs.com 的 `vgmstream-lite` 包设置中添加 [Trusted Publisher](https://docs.npmjs.com/trusted-publishers/)，选择 GitHub Actions。

| npm 设置项 | 值 |
| --- | --- |
| Organization or user | `Virace` |
| Repository | `pyvgmstream` |
| Workflow filename | `release-web.yml`，只填文件名 |
| Environment name | `npm` |
| Allowed actions | 勾选直接发布 `npm publish`，无需管理 dist-tags |

新绑定须在 [48 小时内成功发布一次](https://github.blog/changelog/2026-10-02-unvalidated-npm-trusted-publishing-configurations-now-expire/)，过期需重新创建。安排好下一版再绑定。只有 `publish_npm` 使用 GitHub 托管运行器的 OIDC 发布权限，无需设置 `NPM_TOKEN`。如果 GitHub Release 已生成而 registry 发布失败，先核对对应版本是否已经存在。未发布时修复配置后只重跑失败的发布作业，避免重建同一标签的 Release。
