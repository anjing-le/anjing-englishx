# 从一句需求到一个片段

1. [收集 Agent](../.agents/skills/englishx/SKILL.md)根据用户指定的作品、事件和台词查找可处理的来源，或直接使用用户提供的本地文件。下载和再分发权限分开核实。搜索和下载由外部 Agent 执行。
2. 通过设置或 `scripts/englishx.py import` 进入同一份 [ingest.py](../Sources/EnglishX/Resources/Processing/ingest.py)。完整场景保留为一条记录。来源信息从同名署名文件或显式参数读取。
3. 本地 ffmpeg 生成播放文件和单声道音轨。Whisper small.en 负责英文听写并估算逐词时间。没有可靠时间时保留失败状态，可另行配置声学对齐。
4. [分析 Agent](agent-protocol.md)按阶段接收提示词、上下文和输出结构。影视额外分析抽帧，演讲和比赛解说跳过角色识别。所有类型都完成单词解释、英美音标、跨段短语、整句翻译和意群关联。
5. 处理过程中在片段库的隐藏目录暂存结果。所有阶段成功后发布完整目录。客户端通过 `ClipPackage.validated()` 校验，命令行再检查媒体音视频轨和时长。校验失败要检查原片和结果，禁止改返回码冒充通过。
6. 默认仅存本地。客户端可选[私有备份](private-backup.md)，上传前核实目标，回下载验证后再检查原生播放和跳转。删除本地副本需要另外确认。
7. 日常播放使用已保存数据。修改原文或时间时，走[校对流程](review-workflow.md)生成新版本，保留原始记录。

参见[教学数据](teaching-contract.md)、[角色](character-analysis.md)、[短语与读音](learning-units.md)和[真实素材验收方法](real-sample-validation.md)。
