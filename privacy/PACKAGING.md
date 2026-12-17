# 方寸桌面版集成清单

仅把以下 11 个文件按目录结构放到 `launcher.py` 旁边的 `privacy/`，不需要复制示例截图、测试、说明、虚拟环境或缓存。源文件使用 UTF-8。

```text
privacy/
  __init__.py
  __main__.py
  app.py
  worker.py
  core.py
  tables.py
  pictures.py
  static/
    index.html
    app.css
    app.js
    icon.svg
```

## 挂载

```python
from privacy.app import app as privacy_app, busy as privacy_busy
app.mount("/privacy", privacy_app)
```

父应用退出前可以用 `privacy_busy()` 判断子应用是否有正在处理的请求。源码模式需要让 `privacy/` 的父目录位于 Python 模块搜索路径上。子应用单独检查 Host、同源 Origin、X-Fangcun 请求头和大小，父应用应让 `/privacy/` 请求保留子应用自己的 CSP。启动入口须仅监听 127.0.0.1，并禁用反向代理头。不要通过域名或局域网转发此应用。

入口使用带尾斜杠的 `/privacy/`。挂载后会显示「返回方寸」链接，指向 `/`。独立启动时不显示。无额外运行依赖，使用方寸现有 Python、FastAPI、uvicorn、python-multipart、openpyxl、Pillow、pypdf、pypdfium2。子进程通过当前 `sys.executable` 执行只读目录内的 worker.py，仅写入系统临时目录。不要把测试依赖 Playwright 和浏览器打包进去。

## 在打包后验证

用实际文件名启动 AppImage，参数加 `--no-browser --port 3861`。在已有 Playwright 和系统 Chromium 的开发环境中，进入 privacy 目录另开一个终端执行以下命令。

```bash
python -B tests/browser.py http://127.0.0.1:3861/privacy/
```

脚本只使用模拟数据，检查返回链接、同源拦截、桌面与手机布局、批量表格、图片和多页 PDF 下载以及文本残留。测试完成后可在方寸主页面「关于与退出」中退出。
