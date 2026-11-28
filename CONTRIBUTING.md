# Contributing

## 报告问题

请附上：操作系统与 Python 版本、`ffmpeg -version` 首行、完整报错、以及 `scripts/doctor.py` 的输出。
如果是画面问题，附一张静帧比十段描述更有用。

## 改代码

- **机制层改动的门槛高**：`assets/engine/` 里的绘图原语被所有镜头共用，
  改一个参数可能让别的镜头错位。请附改前/改后静帧对比。
- **新增镜头**：在 `assets/template/preview.py` 里加一个 `s_*` 函数，
  并在 `SCENES` 注册；同时提交一张 `render_frame()` 出的静帧。
- **不要提交**生成的 `work/`、`out/`、`*.mp4`、`*.wav`，以及 `scripts/legacy_paths.local.json`。
- 提交前跑：`python3 tests/test_public.py`。

## 文档

`references/pitfalls.md` 是这个项目最值钱的文件。踩到新坑请补一条，
格式：现象 → 原因 → 正确做法。不要写"注意 XX"这种没有因果的条目。
