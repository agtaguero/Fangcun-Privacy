# 更新日志

独立版采用[语义化版本](https://semver.org/lang/zh-CN/)。[历史发布](https://github.com/agtaguero/Fangcun-Privacy/releases)保留各版本源码包和校验文件。

## [v1.0.0](https://github.com/agtaguero/Fangcun-Privacy/releases/tag/v1.0.0) · 2026-12-17

首个独立版本。与[方寸桌面版 v2.0.0](https://github.com/agtaguero/Fangcun/releases/tag/v2.0.0) 集成的脱敏工具箱对应，可在 Linux 上通过 `python -m privacy` 单独启动。

### 功能

- 文本支持类别标签、一致假名和局部打码，可添加人名、单位等自定义词。
- CSV、XLSX 可按列选择处理规则。同批次的关联列可共享代号，导出为一个新工作簿。
- 图片和多页 PDF 支持手工框选，导出时覆盖像素并检查遮挡结果。
- 残留复核可显示命中类别、数量和前 10 个位置。图片文字仍需人工检查。

### 运行与交付

- 仅监听本机回环地址，校验请求来源和大小。文件处理使用独立子进程和临时目录。
- 提供单元测试、无头浏览器测试、源码 ZIP 和 SHA-256 校验文件。
