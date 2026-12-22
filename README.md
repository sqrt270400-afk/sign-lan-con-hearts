# 指语连心 · Windows 5.5 AI
## 蓝晒图鉴 · 本机问答

在 AI 工作台、任意页的「问 Qwen」（F2）、业务栏快捷提问中使用同一个模型。打开问答时可在后台预热，不自动发送业务内容；需要时手动带入并核对。八个对话任务共享进程内权重，但按任务选取最近三轮，清空会话即丢弃。高风险问句走本地提示；生成内容只是草稿，不自动采用。指拼识别、动作比对、结构化翻译与校验仍由专用模块负责，模型设置中的可选外部服务不接管本机问答。

- 推理：model/assistant/signlink-qwen2.5-q8_0.gguf，Qwen2.5-0.5B-Instruct + 本项目训练合并结果，llama.cpp（llama-cpp-python 0.3.19，CPU）。源码和 EXE 分别从项目与 _internal 载入，不用联网下载或安装 Ollama。打开浏览器工作台不预加载权重。旧 ONNX 路径不再用于问答。
- 训练后导出：见 training/export_gguf.py（gguf 0.19.0）。以 training/out/merged_hf 为输入，另存新文件，校对分词与答复再替换，重新构建 EXE。python -B training/validate_sft.py 检查测试集；精确匹配率不代表语义准确率。使用项目自备或授权、去标识化的训练样本，不收集对话。
- 网页双向手语页：导入后图版原位切换到视频和候选结果，关闭后回到图版。三张为原创数字习作，非历史原件。[图版参考](https://www.metmuseum.org/art/collection/search/291634)。

直接双击本目录的 **指语连心.exe**。请保留同级 _internal 文件夹；复制到别的电脑时这两项要一起复制。不要把自己的 api.json 发给别人。首次使用选择「仅设备内推理」，按 F2 或 Ctrl+K 开启问答。功能与训练示例见 [ai.md](ai.md)。

## 网页版

本机双击 **网页版.cmd**，或从桌面「手语转文字 → 视频 / 摄像头」进入（随附 EXE 无需另装 Python），浏览器自动打开；也可通过源码运行 python -B web_start.py。默认只监听本机 127.0.0.1:8765，被占用则使用终端显示的空闲端口。关闭「指语连心 · 网页版」小窗口停止；源码终端按 Ctrl+C。桌面问答无需启动网页。网页版左侧也有「AI 工作台」，从任何业务页点「问 Qwen」或按 F2 / Ctrl+K 可打开侧栏；八种工具都支持自定义输入，仅在本机生成。

在「双向手语」导入 MP4 / WebM，或点击样片，暂停后可识别当前帧。播放中还会与两段样片进行动作比对，和字母结果分别显示。摄像头需在页面和浏览器中分别授权；可只开本机镜头，不必授权外部模型。右上角 ×、切换页面或隐藏标签页都会停止并释放视频源。下方保留文字、示例、校验与数字人。详情见 [样片来源与使用](test/README.md)。网页与桌面共享本机模型配置，请勿同时修改。

## 开发与复测

- 源码入口：python -B launcher.py。app、desktop_app、web 分别是服务、原生界面和 Web 界面；avatar_src 用于重建角色资源。realtime_sign_language.py 是可选的独立字母识别工具，不是默认摄像头入口。
- 本地依赖：Windows x64、Python 3.13、customtkinter、Pillow、numpy、torch、llama-cpp-python（随附）、fastapi、uvicorn、httpx。vendor 下是随附的本机推理库。源码和 EXE 使用不同路径，本次发布中的相同模型、网页及样片资源通过 NTFS 硬链接共享；更新资源请先输出新文件再替换对应路径并重新打包，不能原地覆盖。更换权重后重新验收并打包。
- 在空配置测试副本运行 python -B tests/run_all.py、python -B tests/media_flow.py、python -B tests/web_assistant_flow.py、python -B tests/portrait_flow.py、python -B tests/ai_flow.py 和 python -B tests/probe_model.py。浏览器回归需 Playwright 及 Chromium。AI 回答是草稿，不自动写入业务结果。
- 需要重建时运行 pwsh -NoProfile -File build_exe.ps1 -Preview（需 PyInstaller）。只向本目录下新建的 Windows 目录输出，不替换正在使用的程序。api.template.json 是打包用的无密钥模板。
- 原有项目文档仍在原位置。文档/历史验收与旧版说明.zip 保存先前报告、说明与相关截图，解压后查看。旧报告里的路径与结论对应历史副本，不是当前入口。
