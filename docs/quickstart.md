# 墨轨 · 开始书写

选择与系统一致的 x86_64 压缩包。Linux 请用 `tar -xzf InkRail-linux-x86_64.tar.gz`，Windows 先解压 ZIP。进入解压后的 `InkRail` 目录，使用 Python 3.12。首次安装需要联网下载 Python 依赖；压缩包内已带本机仿真程序，无需安装 GCC 或 CAD。请把整个目录放在可写位置。

## Ubuntu 24.04

```sh
sudo apt-get update
sudo apt-get install -y python3-venv fonts-noto-cjk
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-studio.txt
.venv/bin/python -X utf8 -m ink
```

## Windows · PowerShell

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-studio.txt
.venv/Scripts/python.exe -X utf8 -m ink
```

## 第一次使用

1. 打开终端显示的本机地址。默认端口 8765，冲突时在启动命令末尾加 `--port 0`。服务仅监听本机，按 Ctrl+C 关闭。
2. 双击纸上文字，输入「山高水长」。选中对象拖动 ↻，按 Alt 连续转动，或在浮窗输入角度；越界时先把对象移回纸内。除内置手写字外，中文需本机字体。换电脑前检查实际预览。
3. 未连接机器时点击「模拟书写」，核对彩色笔迹，点「开始」。完成后浏览器下载 PNG，多页文稿下载 ZIP。暂停可回到编辑区，返回书写继续原任务。
4. 实机需匹配 R2S 接线、方向和标定。Linux USB 用户需有串口访问权限，通常由 `dialout` 组授予，调整组后重新登录。连接实机后「开始」会发送运动指令。当前实机效果待测。
