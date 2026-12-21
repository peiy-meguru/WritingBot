# 墨轨 · InkRail

一台平放 A4 的写字机，配套本地排版工作台、C 运动控制器与非理想机电仿真。当前设计为 **R2S 单背轮**：两根 300 mm 抽屉轨带动纸台，一根 250 mm 轨移动笔架，舵机配弹性笔座实现同笔提按。

**本机仿真、虚拟 USB 串口和本地 TCP 测试端已跑通。** 工作台在编辑时运行控制器，按笔尖接触生成预览。完整模拟书写从复位开始独立重跑，核对任务包、GPIO 与开关、轨迹和整页像素。板端 USB 与无线通信、实机标定、真实墨迹和整机零售总价仍待验证。采购缺价项不按零元计，尚不能确认整机在 60 元以内。

[![播放墨轨 R2S 一分钟演示：从输入到落笔](docs/media/InkRail-R2S.jpg)](docs/media/InkRail-R2S.mp4)

[播放或下载一分钟演示 · MP4 · 1080p · 21.8 MiB](docs/media/InkRail-R2S.mp4)

00:06 输入与预览 · 00:15 传动与提笔 · 00:32 三档笔压对比 · 00:39 书写「山高水长」· 00:49 逐像素核对。视频使用早期工作台界面和加速播放的仿真轨迹。

## 开始书写

**使用发行包**：在 Releases 中按系统下载 `InkRail-linux-x86_64.tar.gz` 或 `InkRail-windows-x86_64.zip`，校验 SHA-256、解压后按[快速开始](docs/quickstart.md)安装 Python 依赖。包内带预编译台架，启动时核对平台、源码与程序摘要。

**从源码启动**：需要 Python 3.12 和 PATH 中的 GCC（C11）。工作台只需 `requirements-studio.txt`；机械 CAD、装配和全套研究工具改用 `requirements.txt`。在仓库根目录执行：

```sh
# Ubuntu 24.04
sudo apt-get update
sudo apt-get install -y build-essential python3-venv fonts-noto-cjk
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-studio.txt
.venv/bin/python -m ink --precompile
.venv/bin/python -X utf8 -m ink
```

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-studio.txt
.venv/Scripts/python.exe -X utf8 -m ink
```

打开终端显示的本机地址（默认 `http://127.0.0.1:8765/`）。双击纸上的文字直接改写，拖动对象或边框控制点调整位置和大小。拖动 ↻ 旋转文字、图形或图片，按 Alt 可自由转动，也能输入精确角度。单击对象，在悬浮窗中按毫米输入坐标或改内容、字形与笔压。从空白处拖动框选，Shift 点选增减对象，Ctrl+A 选择本页对象。左侧设置整纸补偿和仿真工况，右侧调标尺、吸附和缩放。按 Ctrl+C 关闭服务。端口冲突时加 `--port 0`。

点击「模拟书写」进入**默认暂停**的播放器。点选彩色笔迹或输入笔号，按需跳过、设为未写或撤销标记。点「开始」才会执行；暂停后可返回编辑，再点「返回书写」继续原稿。停止会结束该任务。模拟完成自动下载 PNG，整份文稿下载 ZIP。

接入 ESP32-S3 时，打开「连接与校准」，选择 [USB 有线](docs/wired.md) 或 Wi-Fi 无线。按[配对、100 mm 样张与校准步骤](docs/studio.md#连接与校准)确认参数，再按页启动实机。实机模式只提供物理预览和控制器进度，断线后需检查纸面。

要抄写报告、备课或批量填表，点「模板库」。按首页缩略图从 [11 类、105 个场景](docs/scenarios.md) 选一个，替换文字或粘贴电子表格。功能区可直接插入表格、图表，或把图片和 SVG 转成落笔路径。插入窗显示当前页相应位置的模拟笔迹，包括与已有内容的重叠。也可直接拖入 CSV、TSV、TXT 或保存的 JSON。多页文稿支持逐页预览、整份排队与按页打包导出。

内置「山高水长永」的手写笔画，其他字从已安装的字体提取中心线。中文可使用楷体、宋体或 Noto CJK 等，缺字会明确提示。详情见[工作台与验收方法](docs/studio.md)。

## 项目结构

|入口|职责|
|---|---|
|[web](web) · [ink](ink)|浏览器编辑、离线字形、A4 排版、播放器、设备连接、仿真与结果核对|
|[control](control) · [board](board)|共用运动状态机、INK2 解析和 ESP32-S3 适配；板端参数仍为待测值|
|[mechanics](mechanics)|Build123d 实体、Kiwi 与 HiGHS 约束、纸台支承、引脚回放和成本计算|
|[R2S 评审与复算](docs/r2.md) · [零售清单](docs/r2-bom.csv)|当前尺寸、装配、用料、非理想工况、零售报价与缺口|
|[需求](docs/requirements.md) · [结构](docs/mechanics.md) · [电机与接触](docs/simulation.md) · [早期预算](docs/r1-budget.md)|R1 基线与对照试验|

## 验证

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -v
.venv/Scripts/python.exe -X utf8 -m mechanics.simulation --single
node tests/repaint.mjs .venv/Scripts/python.exe
node tests/browser.mjs .venv/Scripts/python.exe
node tests/documents.mjs .venv/Scripts/python.exe
node tests/editor.mjs .venv/Scripts/python.exe
node tests/interactions.mjs .venv/Scripts/python.exe
node tests/drawing.mjs .venv/Scripts/python.exe
node tests/player.mjs .venv/Scripts/python.exe
.venv/Scripts/python.exe -X utf8 etc/audit.py
```

要分别运行所有模板的控制器预览和从复位开始的完整仿真，执行 `.venv/Scripts/python.exe -X utf8 tests/verify_recipes.py`（需要中文字体，耗时较长）。核验后打开 `out/recipes/index.html` 查看逐页图册。可在命令末尾指定 `教学设计 实验报告` 仅跑选定模板。

浏览器测试使用 Node.js 22.4+ 和本地 Chromium 系浏览器，可用 `BROWSER_BIN` 指定可执行文件。仿真输出到 `results/r2s/`，检查 `simulation.json` 的 `gates` 和 `unobserved_faults`；部分工况必须触发故障才算通过。审计命令要求在 Git 工作树内执行，读取暂存区。展示资源仅收录上述成片和封面，审计时校验两者的 SHA-256。制片目录、构建产物、测试截图、任务和仿真数据留在本地。

R1 基线按顺序运行 `python -m mechanics.review`、`python -m mechanics.pins`、`python -m mechanics.cad --x 148.5 --y 105 --us 1700`、`python -m mechanics.clearance`、`python -m mechanics.simulation`，使用已安装依赖的解释器。板端仅在已激活的 ESP-IDF 环境运行 `./build-board.ps1` 构建，仿真工作台不需要连接开发板。


## 构建和发布

- Linux 验收：激活上述虚拟环境后，准备 Node.js 24、Google Chrome 和中文字体，运行 `bash etc/verify-linux.sh`。包含单元测试、局部重绘、编辑器、播放器、教学文稿和逐像素比对。使用其他 Chromium 可设置 `BROWSER_BIN`。
- 工作台：在目标系统的仓库或解压后的源码根目录运行 `python -m etc.package studio`。构建只读取 `.gitignore` 白名单中的文件，无需 Git 元数据。重新编译 C 台架，解压到空目录，确认界面资源齐全并重跑「山高水长」。预览和独立书写一致才生成 `out/release/` 下的归档。Linux 与 Windows 各自构建。加 `--browser` 可使用 Node 和 Chromium 在解压目录中实际输入、书写、检查自动下载的 PNG，并确认没有回退到本地编译。两个平台的发布流程都执行此检查。
- 固件：在激活的 ESP-IDF 6.0.2 环境使用上面的 PowerShell 构建脚本，或在 Linux 运行 `IDF_TARGET=esp32s3 IDF_COMPONENT_MANAGER=0 idf.py -C board -B "$PWD/out/esp" build`。再执行 `python -m etc.package firmware`。压缩包包含引导程序、分区表、应用和对应烧录命令。适用 N16R8，烧录前请核对板型、[接线](docs/wired.md)和标定参数。
- [GitHub Actions](.github/workflows/release.yml) 在主分支、拉取请求和手动运行时构建并保留测试通过的产物。正式发布从已审核的提交创建 `v` 开头的版本标签，例如 `git tag v1.0.0`、`git push origin v1.0.0`。只有推送版本标签且全部构建通过才创建 GitHub Release，上传两个平台包、固件包和 `SHA256SUMS`。Linux 可用 `sha256sum --ignore-missing -c SHA256SUMS`，Windows 用 `Get-FileHash` 核对下载文件。
