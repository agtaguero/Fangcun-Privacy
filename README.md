# 方寸 · 脱敏工具箱

[![CI](https://github.com/agtaguero/Fangcun-Privacy/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/agtaguero/Fangcun-Privacy/actions/workflows/ci.yml)
[![GitHub Release](https://img.shields.io/github/v/release/agtaguero/Fangcun-Privacy)](https://github.com/agtaguero/Fangcun-Privacy/releases/latest)

分享订单、聊天记录或扫描件前，先在本机制作一份脱敏副本。你可以让两张表中的同一订单使用同一个代号，也可以在 PDF 上逐页涂黑敏感区域。安装依赖后可以断网使用，无需账号或模型服务。

[下载独立版源码](https://github.com/agtaguero/Fangcun-Privacy/releases/latest) · [使用手册](privacy/README.md) · [更新日志](CHANGELOG.md) · [路线图](docs/ROADMAP.md) · [开发指南](docs/DEVELOPMENT.md)

![批量表格中逐列选择规则并复核模拟订单](privacy/docs/tables.png)

## 开始使用

如果已经安装 [方寸桌面版 v2.0.0](https://github.com/agtaguero/Fangcun/releases/tag/v2.0.0)，直接打开「隐私脱敏」。本仓库独立维护脱敏工具箱，从 v1.0.0 开始编号。

独立版适用于 Linux，需 Python 3.10 或以上版本，推荐 3.12。下载同一版本的 `Fangcun-Privacy-1.0.0-source.zip` 和 `SHA256SUMS`，放入同一个空目录。进入该目录，校验通过后解压。

```bash
sha256sum -c SHA256SUMS && unzip Fangcun-Privacy-1.0.0-source.zip
```

在解压后包含 `privacy/` 的目录中运行以下命令。通过 Git 获取源码时，直接在仓库根目录执行。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r privacy/requirements.txt
.venv/bin/python -B -m privacy
```

在本机打开 [127.0.0.1:3781/privacy/](http://127.0.0.1:3781/privacy/)。端口占用时可在最后一条命令后加 `--port 3782`，相应修改浏览器地址。使用完毕，回到终端按 Ctrl+C 退出。

## 用两张模拟表验证关联

1. 打开「批量表格」，点击「试用两张模拟表」。检查两张表的订单号列都选择了「一致假名」。
2. 点击「生成并复核工作簿」，核对预览和提示后下载 XLSX。打开「表01」和「表02」，两张表的 A2 应为同一个代号。
3. 再生成一次。新文件内的关联仍然成立，代号会随批次改变。需要跨表匹配时，请把所有相关文件放在同一批处理。

## 分享前核对

| 处理对象 | 输出和限制 |
| --- | --- |
| [文本](privacy/docs/text.png) | 可替换常见号码和邮箱。姓名、单位和地址请另加自定义词，每行一个，按原文精确匹配。 |
| CSV 与 XLSX | 每批最多 8 份文件，合计 28 MiB。新工作簿只保留可见表格数据，公式格清空，原排版和批注会丢失。 |
| [图片与 PDF](privacy/docs/paint.png) | 拖动框选区域，导出为不透明 PNG 或逐页重建的图像 PDF。PDF 最多 24 页，原文字层和数字签名不保留。 |
| 残留复核 | 可检查关键词、可提取文字和部分附加信息。工具没有 OCR，须人工查看每页图像、二维码和未处理的列。 |

**即使复核命中为零，也不能保证匿名。** 假名会保留重复频率和关联关系。请分开存放原件与副本，只分享核对过的副本。

服务只监听本机。请勿转发到局域网或公网，也不要处理不可信文件。程序在正常结束后清理临时目录，异常退出、剪贴板和下载记录仍可能留下数据。更多限制见[处理口径与数据安全说明](privacy/README.md)。

## 项目维护

[开发指南](docs/DEVELOPMENT.md) · [路线图](docs/ROADMAP.md) · [贡献流程](CONTRIBUTING.md) · [安全反馈](SECURITY.md) · [发布流程](docs/RELEASING.md) · [更新日志](CHANGELOG.md)
