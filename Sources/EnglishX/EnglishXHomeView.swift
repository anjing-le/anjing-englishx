import SwiftUI

struct EnglishXHomeView: View {
    let enter: () -> Void
    @State private var hovered = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Button(action: enter) {
            Text("It's all good, man.")
                .font(EditorialTypography.text(28)).handwrittenInk()
                .tracking(2)
                .foregroundStyle(hovered ? Palette.ink : Palette.ink.opacity(0.72))
                .multilineTextAlignment(.center)
                .padding(32)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .keyboardShortcut(.defaultAction)
        .accessibilityLabel("It's all good, man. 进入学习")
        .onHover { hovered = $0 }
        .animation(reduceMotion ? nil : .easeOut(duration: 0.22), value: hovered)
    }
}
