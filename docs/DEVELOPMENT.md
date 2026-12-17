# 开发指南

## 准备环境

在 Linux 上安装 Python 3.12、venv 和 Git。下文命令均从仓库根目录执行。

```bash
git clone https://github.com/agtaguero/Fangcun-Privacy.git
cd Fangcun-Privacy
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r privacy/requirements.txt
python -B -m privacy --port 3781
```

访问 [本机页面](http://127.0.0.1:3781/privacy/)，用模拟数据验证流程。按 Ctrl+C 停止服务。独立运行需要 Python 服务，直接打开 HTML 无法处理文件。

## 一次请求如何执行

1. [独立入口](../privacy/__main__.py)将 FastAPI 子应用挂载到 `/privacy/`，只监听回环地址。桌面版由父应用挂载同一子应用，集成时请核对[文件清单和退出检查](../privacy/PACKAGING.md)。
2. [前端](../privacy/static/app.js)向同源的 `/privacy/api/{action}` 提交表单。[服务端](../privacy/app.py)检查 Host、Origin、`X-Fangcun` 和请求大小。文件总计最多 28 MiB，最多同时处理两项。
3. 服务端为每项任务建立临时目录，以当前解释器启动 [worker.py](../privacy/worker.py)，超时为 100 秒。子进程按操作和文件类型分派任务，限制 CPU 时间、地址空间和文件大小。
4. [core.py](../privacy/core.py)处理文本、匹配规则和假名。[tables.py](../privacy/tables.py)读取可见数据并重建工作簿。[pictures.py](../privacy/pictures.py)处理图片和 PDF。结果以 JSON 或下载文件返回，下载响应的 `X-Privacy-Review` 头携带 Base64 编码的复核信息。

一致假名使用每次处理随机生成的密钥。请勿记录密钥、对应表、原始文件名、表单内容或复核响应。进程资源限制不能隔离恶意文件，异常终止可能留下临时文件。

## 回归测试

```bash
python -B -m unittest privacy.tests.test_privacy -v
python -m pip install playwright
python -m playwright install --with-deps chromium
python -B privacy/tests/browser.py
```

单元测试会运行真实子进程，检查跨表代号、公式与隐藏数据、像素遮挡、PDF 附件和文字层、异常输入及请求限制。浏览器测试会在随机回环端口临时启动服务，验证桌面和窄屏布局、跨站拦截、下载文件与残留提示。系统已有可用的 `chromium` 时可跳过浏览器安装命令。Playwright 仅供测试使用。

验证[方寸桌面版](https://github.com/agtaguero/Fangcun)集成时，先用 `--no-browser --port 3861` 启动桌面版，再运行以下命令。此模式会额外检查「返回方寸」链接。

```bash
python -B privacy/tests/browser.py http://127.0.0.1:3861/privacy/
```

## 维护与发布

- 从 `main` 建立 `feat/主题`、`fix/主题` 或 `docs/主题` 分支，按改动目的拆分提交。PR 附上模拟数据、复现步骤和测试结果。只提交合成样本，提交前检查暂存差异，排除个人文件、密钥、虚拟环境和缓存。
- 更新 [VERSION](../VERSION)、[更新日志](../CHANGELOG.md) 和[路线图](ROADMAP.md)。独立版使用 `主版本.次版本.修订号`，标签在版本号前加 `v`。同步桌面版时单独记录对应版本。
- [CI](../.github/workflows/ci.yml)在推送到 `main`、提交 PR、手动运行或其他工作流调用时执行。它从当前提交构建 ZIP，解压后验证入口、单元测试及浏览器流程，通过后上传 `source` 构件。
- 在确认通过测试的提交上创建版本标签。发布时核对 [GitHub Releases](https://github.com/agtaguero/Fangcun-Privacy/releases) 中的 ZIP 和 `SHA256SUMS`，保留旧标签和历史附件。修订已发布内容时使用新版本号。

本地复现源码包构建时先确认工作区干净。`git archive` 仅打包当前提交中的文件。

```bash
root="Fangcun-Privacy-$(cat VERSION)"
mkdir -p dist
git archive --format=zip --prefix="$root/" --output="dist/$root-source.zip" HEAD
cd dist
sha256sum "$root-source.zip" > SHA256SUMS
sha256sum -c SHA256SUMS
```
