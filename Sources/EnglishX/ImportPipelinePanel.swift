import SwiftUI

struct ImportPipelinePanel: View {
    @ObservedObject var pipeline: ImportPipeline
    private func size(_ bytes: Int64) -> String { ByteCountFormatter.string(fromByteCount: bytes, countStyle: .decimal) }
    var body: some View {
        if let state = pipeline.state {
            VStack(alignment: .leading, spacing: 16) {
                HStack(spacing: 14) {
                    ForEach(Array(state.stages.enumerated()), id: \.offset) { index, name in
                        HStack(spacing: 5) {
                            Image(systemName: pipeline.step > index ? "checkmark" : "circle.fill")
                                .font(.system(size: pipeline.step > index ? 10 : 4))
                            Text(name).font(EditorialTypography.text(13)).handwrittenInk()
                        }
                        .foregroundStyle(pipeline.step >= index ? Palette.spoken : Palette.muted.opacity(0.45))
                        .accessibilityLabel(name + (pipeline.step > index ? "已完成" : pipeline.step == index ? "进行中" : "未开始"))
                    }
                }
                Text(state.message).font(EditorialTypography.text(12)).handwrittenInk()
                    .foregroundStyle(state.failed ? Palette.spoken : Palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityLabel("任务进度：" + state.message)
                if let bytes = pipeline.freedBytes {
                    Text((bytes > 0 ? "可用空间净增加 " : "可用空间净变化 ") + size(bytes)).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.spoken)
                }
                if pipeline.needsDecision, let plan = pipeline.cleanupPlan, !pipeline.running {
                    if pipeline.confirmingCleanup {
                        VStack(alignment: .leading, spacing: 12) {
                            Text("清理本地媒体？").font(EditorialTypography.text(17)).handwrittenInk()
                            Text("片段库内 \(plan.owned.count) 个视频与音轨文件 · 预计释放 " + size(plan.estimatedBytes(includeSource: pipeline.includeSource)))
                                .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                            ForEach(plan.owned, id: \.path) { file in
                                HStack {
                                    Text(URL(fileURLWithPath: file.path).lastPathComponent == "media.mp4" ? "播放视频" : URL(fileURLWithPath: file.path).lastPathComponent == "audio.wav" ? "音轨" : "原视频副本")
                                    Spacer()
                                    Text(size(file.bytes)).foregroundStyle(Palette.muted)
                                }.font(EditorialTypography.text(12)).handwrittenInk().help(file.path)
                            }
                            Text("台词、音标、讲解和缩略图保留，视频从私有备份按需播放。")
                                .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                            if let source = plan.external {
                                Button { pipeline.includeSource.toggle() } label: {
                                    HStack(alignment: .top, spacing: 8) {
                                        Image(systemName: pipeline.includeSource ? "checkmark.square" : "square")
                                        VStack(alignment: .leading, spacing: 4) {
                                            Text("同时删除拖入的原文件 · " + size(source.bytes))
                                            Text(source.path).font(.system(size: 10)).foregroundStyle(Palette.muted).textSelection(.enabled)
                                        }
                                    }
                                }.buttonStyle(.plain).font(EditorialTypography.text(12)).handwrittenInk()
                                    .accessibilityLabel("同时删除拖入的原文件").accessibilityValue(pipeline.includeSource ? "已选择" : "未选择")
                            }
                            HStack(spacing: 15) {
                                Button("确认清理") { pipeline.cleanup() }.buttonStyle(PaintedButtonStyle(color: Palette.peach))
                                Button("取消") { pipeline.confirmingCleanup = false }.buttonStyle(.plain).font(EditorialTypography.text(12)).handwrittenInk()
                            }
                        }
                        .padding(18).frame(maxWidth: .infinity, alignment: .leading)
                        .background(Palette.ink.opacity(0.035), in: RoundedRectangle(cornerRadius: 14))
                    } else {
                        HStack(spacing: 15) {
                            Button("清理本地副本…") { pipeline.requestCleanup() }
                                .buttonStyle(PaintedButtonStyle(color: Palette.sage))
                            Button("保留本地") { pipeline.keepLocal() }.buttonStyle(.plain).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                        }
                    }
                }
            }
            .accessibilityElement(children: .contain)
        }
    }
}
