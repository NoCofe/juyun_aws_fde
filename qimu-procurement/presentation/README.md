# 网页版 PPT

单文件 `index.html`，20 分钟展示用（需求 FR9）。

## 打开

```bash
bash qimu-procurement/presentation/build.sh          # 复制评估汇总，生成 data/*.js
python3 -m http.server 8090 --directory qimu-procurement/presentation
# 浏览器打开 http://127.0.0.1:8090/
```

也可以直接双击 `index.html`：这时浏览器不允许读 JSON，幻灯片改读 `build.sh` 生成的 `data/summary.js`。

## 操作

→、PageDown、空格、Enter 下一页；←、PageUp 上一页；Home、End 首页和末页；F 或「全屏」按钮切换全屏；点击页面右半边下一页、左半边上一页。地址栏 `#5` 直接打开第 5 页。

## 数据

- 评估数字全部来自 `data/summary.json`，由 `build.sh` 从 `qimu-procurement/evaluation/results/summary.json` 复制，不手工抄写。
- 还没有真实评估结果时，幻灯片读 `data/summary.sample.json`（带 `"sample": true`），顶部显示「示例数据」横幅；示例数字只用于排版，不能当作结果展示。
- 可观测性截图放在 `assets/`，文件名见 `assets/README.md`。
