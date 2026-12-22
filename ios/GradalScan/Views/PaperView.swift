import SwiftUI

/// One paper: its picture with the marks, whose it is, and every answer. Nothing changes until «Save».
struct PaperView: View {
    @EnvironmentObject private var store: Store
    @Environment(\.dismiss) private var dismiss
    @State var scan: Scan
    @State private var image: UIImage?
    @State private var changed = false
    @State private var deleting = false

    private var isNew: Bool { store.scan(scan.id) == nil }

    var body: some View {
        Group {
            if let quiz = store.quiz(scan.quizId) { content(quiz) } else {
                ContentUnavailableView(tr("حُذف هذا الاختبار من الكمبيوتر", "This test was deleted on the computer"), systemImage: "trash")
            }
        }
        .navigationTitle(tr("الورقة", "Paper")).navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button(changed ? tr("إلغاء", "Cancel") : tr("إغلاق", "Close")) { dismiss() } }
            ToolbarItem(placement: .confirmationAction) {
                Button(tr("حفظ", "Save")) { store.saveScan(scan); dismiss() }.disabled(!changed)
            }
        }
        .interactiveDismissDisabled(changed)
        .task {
            if scan.hasImage, !store.imageHere(scan.id) { await store.fetchImage(scan.id) }
            draw()
        }
        .onChange(of: scan) { _, _ in changed = true; draw() }
    }

    private func draw() {
        guard let quiz = store.quiz(scan.quizId), store.imageHere(scan.id),
              let cg = GradedPage.image(store.gradedPage(scan, quiz), bubbleRadiusMm: store.bubbleRadius) else { return }
        image = UIImage(cgImage: cg)
    }

    private func content(_ quiz: Quiz) -> some View {
        let g = store.grade(scan, quiz)
        return List {
            Section {
                HStack {
                    VStack(alignment: .leading) {
                        Text(store.displayName(scan)).font(.headline)
                        Text(quiz.name).font(.subheadline).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Text(ratio(fmt(g.earned), fmt(g.possible))).font(.title2.bold()).monospacedDigit()
                        .foregroundStyle(percentOf(g.earned, g.possible) >= 60 ? Color.green : Color.red).accessibilityIdentifier("grade")
                }
                Picker(tr("الطالب", "Student"), selection: $scan.studentId) {
                    Text(tr("غير محدد", "Not set")).tag(String?.none)
                    ForEach(store.studentsFor(quiz)) { Text("\($0.name) (\($0.gradalId))").tag(String?.some($0.id)) }
                }
            }
            if let image {
                Section {
                    NavigationLink { ZoomView(image: image) } label: { Image(uiImage: image).resizable().scaledToFit().frame(maxWidth: .infinity).frame(maxHeight: 330) }
                }
            }
            Section(tr("الإجابات (الصحيحة بإطار أخضر)", "Answers (the right one has a green ring)")) {
                ForEach(0..<quiz.questionCount, id: \.self) { row($0, quiz) }
            }
            if !isNew {
                Button(tr("حذف الورقة", "Delete the paper"), role: .destructive) { deleting = true }
                    .confirmationDialog(tr("حذف هذه الورقة؟ تُحذف من الكمبيوتر أيضًا.", "Delete this paper? It is deleted on the computer too."), isPresented: $deleting, titleVisibility: .visible) {
                        Button(tr("حذف", "Delete"), role: .destructive) { store.deleteScan(scan.id); dismiss() }
                    }
            }
        }
    }

    private func row(_ i: Int, _ quiz: Quiz) -> some View {
        let answer = i < scan.answers.count ? scan.answers[i] : "", key = i < quiz.key.count ? quiz.key[i] : ""
        let choices = min(4, quiz.sheet.flatMap { i < $0.questionBubbles.count ? $0.questionBubbles[i].count : nil } ?? 4)
        return HStack(spacing: 8) {
            Text("\(i + 1)").monospacedDigit().foregroundStyle(.secondary).frame(width: 30)
            HStack(spacing: 8) {
                ForEach(Grading.letters.prefix(choices), id: \.self) { letter in
                    let on = answer.contains(letter)
                    Button {
                        while scan.answers.count <= i { scan.answers.append("") }
                        scan.answers[i] = on ? answer.replacingOccurrences(of: letter, with: "") : Grading.normalized(answer + letter)
                    } label: {
                        Text(Grading.display(letter, language: quiz.language)).font(.body.bold()).frame(width: 38, height: 38)
                            .background(Circle().fill(on ? Color.primary.opacity(0.85) : Color.gray.opacity(0.13)))
                            .overlay(Circle().stroke(key.contains(letter) ? Color.green : .clear, lineWidth: 2.5))
                            .foregroundStyle(on ? Color(.systemBackground) : .primary)
                    }
                    .buttonStyle(.borderless).accessibilityIdentifier("q\(i + 1)\(letter)")
                }
            }
            .environment(\.layoutDirection, quiz.isArabic ? .rightToLeft : .leftToRight)
            Spacer(minLength: 0)
            if key.isEmpty { Text(tr("لا يُحتسب", "Not counted")).font(.caption).foregroundStyle(.secondary) } else {
                let right = Grading.isCorrect(answer: answer, key: key)
                Image(systemName: right ? "checkmark.circle.fill" : "xmark.circle.fill").foregroundStyle(right ? .green : .red)
            }
        }
    }
}

struct ZoomView: View {
    let image: UIImage

    var body: some View {
        ScrollView([.horizontal, .vertical]) { Image(uiImage: image).resizable().interpolation(.high).scaledToFit().frame(width: 1000) }
            .navigationTitle(tr("الورقة", "Paper"))
    }
}
