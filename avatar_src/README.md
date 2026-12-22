# 指语连心 · 女性数字人

两个界面共用一套女性角色的网格、纹理、关节权重和表情形变。桌面端通过 ctypes 调用本地 x64 DLL，网页端通过 WebAssembly 和浏览器的 DecompressionStream 加载同一份模型。角色显示无需外网、显卡驱动接口、摄像头或 API 密钥。模型是合成的 3D 人物，不是实拍视频，也不依赖 Google 服务。

- 角色：[TalkingHead / MPFB](https://github.com/met4citizen/TalkingHead#credits)，作者项目标注 CC0。原始文件 [mpfb.glb](https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/mpfb.glb)，SHA-256 见 pack.py。保留头发、眉睫、口腔、眼睛、皮肤和服装网格，裁去下半身，合并双侧表情，改用素色青绿制服。
- 手语转文字：扬眉、皱眉、摇头与唇动强度直接驱动角色。波形用于演示，不是摄像头测量值。
- 数字人舞台：按词条时长与衔接时间驱动双臂和手指。七组动作轮廓分别表示展示、指向、制止、指拼提示、数字二、靠近嘴部与普通叙述。表情随词条变化，角色待机时眨眼、呼吸。动作是示意动画，并非逐词校准的国家通用手语库，不能代替医疗或政务口译。

## 运行和重建

在项目根目录运行。已附运行文件，不需要 Zig 才能打开程序。使用 Windows x64 和 Python 3.13，项目依赖之外需要 Pillow、NumPy；浏览器测试需要 Playwright Chromium。

```powershell
python -B launcher.py
# 或运行网页版
python -B -m uvicorn app.server:app --host 127.0.0.1
```

只有重建角色时才需要原始 GLB 和 Zig 0.13.0。以下命令会更新构建产物，先在副本运行：

```powershell
python -B avatar_src/pack.py .review/female-3d/model.glb
pwsh -NoProfile -File avatar_src/build.ps1 -Zig zig
python -B tests/portrait_flow.py
python -B tests/run_all.py
pwsh -NoProfile -File build_exe.ps1 -Preview
```

回滚：关闭程序，在项目根目录运行 `python -B .review/female-3d/rollback.py --apply`。脚本只处理清单中的文件。如果文件被进一步修改会停止，避免覆盖后续工作。
