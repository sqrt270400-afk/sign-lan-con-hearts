# 真人美式手语短片 · 仅用于本机功能测试

取自 WLASL 单词级视频的 [jherng/wlasl_reduced](https://huggingface.co/datasets/jherng/wlasl_reduced/tree/main/videos) 数据集，原始 MP4 未剪辑，版权归原作者。仅作研究测试，展示、发布前另核对原始数据条款与肖像授权。

- [doctor.mp4](https://huggingface.co/datasets/jherng/wlasl_reduced/blob/8067c4e5f76b36445cdcd3065232484e5319c930/videos/doctor/17014.mp4) · 医生 · 70 帧
- [help.mp4](https://huggingface.co/datasets/jherng/wlasl_reduced/blob/8067c4e5f76b36445cd3065232484e5319c930/videos/help/27209.mp4) · 帮助 · 47 帧

双向手语 → 试试样片，或导入上述任一文件。确认画面、暂停、拖动、当前帧识别和关闭。样片名是数据集标签，不是模型答案。两段均为完整单词，并非指拼测试集；只能验证解码、取帧和推理，不可用来计算字母准确率。媒体审计中它们是预置材料，不是用户录像。

播放约两秒后可查看「样片动作比对」。此项只匹配两段参考运动，和单帧的字母结果是两项独立输出。同源片段回放不用于评估泛化。
