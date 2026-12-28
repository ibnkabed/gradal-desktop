import PhotosUI
import SwiftUI

/// «Grade papers»: an answer sheet opens the camera at once; a question paper needs its test and its student first.
private struct GradingWays: ViewModifier {
    @EnvironmentObject private var store: Store
    @Binding var asked: Bool
    let quizId: String?
    @State private var choosing = false
    @State private var next: Open?
    @State private var open: Open?

    enum Open: Identifiable {
        case sheet, paper(Quiz)
        var id: String { if case let .paper(q) = self { return q.id } else { return "sheet" } }
    }

    private var quizzes: [Quiz] { store.paperQuizzes.filter { quizId == nil || $0.id == quizId } }

    func body(content: Content) -> some View {
        content
            .onChange(of: asked) { _, now in
                guard now else { return }
                asked = false
                if quizzes.isEmpty { open = .sheet } else { choosing = true }
            }
            .sheet(isPresented: $choosing, onDismiss: { open = next; next = nil }) {
                WhichPaper(quizzes: quizzes) { next = $0; choosing = false }
            }
            .fullScreenCover(item: $open) { way in
                switch way {
                case .sheet: ScannerView()
                case let .paper(quiz): PickStudentView(quizId: quiz.id)
                }
            }
    }

    private struct WhichPaper: View {
        let quizzes: [Quiz]
        let choose: (Open) -> Void

        var body: some View {
            NavigationStack {
                List {
                    Section {
                        if quizzes.count == 1 {
                            Button { choose(.paper(quizzes[0])) } label: { question }.accessibilityIdentifier("wayPaper")
                        } else {
                            NavigationLink { tests } label: { question }.accessibilityIdentifier("wayPaper")
                        }
                    }
                    Section {
                        Button { choose(.sheet) } label: {
                            way("circle.grid.3x3.fill", tr("ورقة الإجابة", "Answer sheet"), tr("الجوال يعرف الاختبار والطالب منها.", "The phone knows the test and the student from it."))
                        }
                        .accessibilityIdentifier("waySheet")
                    }
                }
                .flat().navigationTitle(tr("أي ورقة تصحح؟", "Which paper?")).navigationBarTitleDisplayMode(.inline)
            }
            .tint(Color.primary)
            .presentationDetents([.medium, .large])
        }

        private var question: some View {
            way("doc.text", tr("ورقة الأسئلة", "Question paper"), tr("الدوائر بجانب البدائل. تختار الطالب، ثم تصوّر صفحاته بأي ترتيب.", "The circles are beside the options. Choose the student, then take the pages in any order."))
        }

        private var tests: some View {
            List(quizzes) { q in
                Button { choose(.paper(q)) } label: {
                    VStack(alignment: .leading, spacing: 3) {
                        Text(q.name).font(.headline)
                        Text("\(q.date) · \(questionsWord(q.questionCount))").font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                .accessibilityIdentifier("test-\(q.id)")
            }
            .flat().navigationTitle(tr("أي اختبار؟", "Which test?")).navigationBarTitleDisplayMode(.inline)
        }

        private func way(_ symbol: String, _ title: String, _ text: String) -> some View {
            HStack(spacing: 14) {
                Image(systemName: symbol).font(.title3).foregroundStyle(Color.accentInk).frame(width: 46, height: 46).background(Color.accentSoft, in: RoundedRectangle(cornerRadius: 13))
                VStack(alignment: .leading, spacing: 3) {
                    Text(title).font(.headline)
                    Text(text).font(.subheadline).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                }
            }
            .padding(.vertical, 5)
        }
    }
}

extension View {
    /// Opens the way to grade when `asked` turns true; `quizId`: only this test's question paper.
    func grading(_ asked: Binding<Bool>, quizId: String? = nil) -> some View { modifier(GradingWays(asked: asked, quizId: quizId)) }
}

/// Whose paper: the test's students by name or number, with the marks of those already graded.
struct PickStudentView: View {
    @EnvironmentObject private var store: Store
    @Environment(\.dismiss) private var dismiss
    let quizId: String
    @State private var search = ""
    @State private var again: Student?
    @State private var camera: Student?
    @State private var review: Scan?
    @State private var reviewNext: Scan?

    var body: some View {
        NavigationStack {
            Group {
                if let quiz = store.quiz(quizId), quiz.paperReady { list(quiz) } else {
                    ContentUnavailableView(tr("حُذف هذا الاختبار من الكمبيوتر", "This test was deleted on the computer"), systemImage: "trash")
                }
            }
            .navigationTitle(tr("من صاحب الورقة؟", "Whose paper?")).navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button(tr("إغلاق", "Close")) { dismiss() }.accessibilityIdentifier("closePick") } }
        }
    }

    private func list(_ quiz: Quiz) -> some View {
        let all = store.paperStudents(quiz), wanted = search.trimmingCharacters(in: .whitespaces)
        let papers = Dictionary(store.countedScans(quiz).compactMap { s in s.studentId.map { ($0, s) } }, uniquingKeysWith: { a, _ in a })
        let done = all.filter { papers[$0.id] != nil }.count
        return List {
            Section(tr("\(quiz.name): صُحح \(done) من \(all.count)", "\(quiz.name): \(done) of \(all.count) graded")) {
                if all.isEmpty { Text(tr("تأتي الفصول وأسماء الطلاب من الكمبيوتر.", "Classes and students come from the computer.")).foregroundStyle(.secondary) }
                ForEach(all.filter { wanted.isEmpty || $0.name.localizedCaseInsensitiveContains(wanted) || $0.gradalId.hasPrefix(wanted) }) { s in
                    Button { if papers[s.id] != nil { again = s } else { camera = s } } label: {
                        HStack(spacing: 12) {
                            Text(s.gradalId).font(.subheadline).monospacedDigit().foregroundStyle(.secondary)
                            Text(s.name).foregroundStyle(Color.primary)
                            Spacer()
                            if let scan = papers[s.id] {
                                let g = store.grade(scan, quiz)
                                Text(ratio(fmt(g.earned), fmt(g.possible))).bold().monospacedDigit().foregroundStyle(percentOf(g.earned, g.possible) >= 60 ? Color.good : Color.bad)
                            }
                        }
                    }
                    .tint(Color.primary)
                }
            }
        }
        .flat()
        .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: tr("بحث باسم الطالب أو رقمه", "Search by name or number"))
        .alert(again?.name ?? "", isPresented: Binding(get: { again != nil }, set: { if !$0 { again = nil } }), presenting: again) { s in
            Button(tr("تصحيح من جديد", "Grade again")) { camera = s }
            Button(tr("إلغاء", "Cancel"), role: .cancel) {}
        } message: { _ in
            Text(tr("صُححت ورقته من قبل. تحل الدرجة الجديدة محل القديمة بعد تصوير الورقة كاملة.", "This paper was graded before. The new mark replaces the old one once the whole paper is taken."))
        }
        .fullScreenCover(item: $camera, onDismiss: { review = reviewNext; reviewNext = nil }) { s in
            PaperScannerView(quiz: quiz, student: s) { reviewNext = $0; camera = nil }
        }
        .sheet(item: $review) { scan in NavigationStack { PaperView(scan: scan) } }
    }
}

/// The camera on one student's question paper: the name on top, the wrong questions in red, then the mark.
struct PaperScannerView: View {
    @EnvironmentObject private var store: Store
    @Environment(\.dismiss) private var dismiss
    let quiz: Quiz
    let review: (Scan) -> Void
    @StateObject private var model: PaperScannerModel
    @State private var picked: [PhotosPickerItem] = []

    init(quiz: Quiz, student: Student, review: @escaping (Scan) -> Void) {
        self.quiz = quiz
        self.review = review
        _model = StateObject(wrappedValue: PaperScannerModel(quiz: quiz, student: student))
    }

    var body: some View {
        VStack(spacing: 0) {
            top.padding(.horizontal).padding(.vertical, 10)
            picture
            if !model.pages.isEmpty { result.padding(16) }
        }
        .foregroundStyle(.white)
        .background(Color.black.ignoresSafeArea())
        .onChange(of: picked) { _, items in
            guard !items.isEmpty else { return }
            Task {
                var images: [UIImage] = []
                for item in items { if let data = try? await item.loadTransferable(type: Data.self), let image = UIImage(data: data) { images.append(image) } }
                picked = []
                model.read(images)
            }
        }
        .onAppear {
            model.onComplete = { [store, quiz] student, answers, code, jpeg in store.addPaperScan(quiz, student, answers, code, jpeg) }
            model.start()
            UIApplication.shared.isIdleTimerDisabled = true
            // `-pages <path>,<path>`: the tests read pictures where the simulator has no camera
            if let i = CommandLine.arguments.firstIndex(of: "-pages"), i + 1 < CommandLine.arguments.count {
                model.read(CommandLine.arguments[i + 1].split(separator: ",").compactMap { UIImage(contentsOfFile: String($0)) })
            }
        }
        .onDisappear {
            model.stop()
            UIApplication.shared.isIdleTimerDisabled = false
        }
    }

    private var top: some View {
        HStack(spacing: 10) {
            round("xmark", tr("إغلاق", "Close")) { dismiss() }.accessibilityIdentifier("closePaper")
            VStack(alignment: .leading, spacing: 2) {
                Text(model.student.name).font(.headline).lineLimit(1)
                Text(model.saved != nil ? tr("حُفظت الورقة", "Saved") : model.pageCount == 1 ? tr("صفحة واحدة", "One page")
                     : tr("صُوّر \(model.pages.count) من \(model.pageCount)", "\(model.pages.count) of \(model.pageCount) pages")).font(.subheadline).opacity(0.7)
            }
            Spacer()
            if model.saved == nil {
                PhotosPicker(selection: $picked, maxSelectionCount: 4, matching: .images) {
                    Image(systemName: "photo").font(.title3.bold()).frame(width: 46, height: 46).background(.white.opacity(0.14), in: Circle())
                }
                .accessibilityLabel(tr("من صورة", "From a picture"))
            }
            round(model.torchOn ? "flashlight.on.fill" : "flashlight.off.fill", tr("الإضاءة", "Light")) { model.toggleTorch() }
        }
    }

    private var picture: some View {
        CameraPreview(session: model.camera.session) { model.previewLayer = $0 }
            .overlay(MarkerOutline(points: model.outline).stroke(Color(red: 0.12, green: 0.6, blue: 0.43), lineWidth: 4))
            .overlay {
                ForEach(model.marks) { m in
                    Text("\(m.number)").font(.footnote.bold()).monospacedDigit().padding(.horizontal, 7).padding(.vertical, 3)
                        .background(Color(red: 0.85, green: 0.19, blue: 0.15), in: Capsule()).position(m.at)
                }
            }
            .environment(\.layoutDirection, .leftToRight)
            .overlay { if let still = model.still { Image(uiImage: still).resizable().scaledToFit().frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.black) } }
            .overlay { if model.denied, model.still == nil { denied } }
            .overlay(alignment: .bottom) {
                let status = model.problem.isEmpty ? (model.saved == nil ? model.status : "") : model.problem
                if !status.isEmpty {
                    Text(status).font(.headline).multilineTextAlignment(.center).padding(.horizontal, 16).padding(.vertical, 10)
                        .background(.black.opacity(0.7), in: RoundedRectangle(cornerRadius: 18)).padding(12)
                }
            }
            .clipped()
    }

    private var result: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let saved = model.saved {
                let g = store.grade(saved, quiz)
                HStack(alignment: .firstTextBaseline, spacing: 10) {
                    Text(ratio(fmt(g.earned), fmt(g.possible))).font(.largeTitle.bold()).accessibilityIdentifier("paperMark")
                    Text("\(Int(percentOf(g.earned, g.possible).rounded()))%").font(.title3).opacity(0.7)
                }
                .monospacedDigit()
            }
            WrongNumbers(list: model.wrongAll)
            if let saved = model.saved {
                let graded = Set(store.countedScans(quiz).compactMap(\.studentId)), all = store.paperStudents(quiz)
                let at = all.firstIndex { $0.id == model.student.id } ?? -1
                if let next = (all.dropFirst(at + 1) + all.prefix(max(at, 0))).first(where: { !graded.contains($0.id) }) {
                    Button { model.begin(next) } label: { Text(tr("التالي: \(next.name)", "Next: \(next.name)")).font(.headline).lineLimit(1).frame(maxWidth: .infinity).padding(.vertical, 8) }
                        .buttonStyle(.borderedProminent).buttonBorderShape(.roundedRectangle(radius: 15)).accessibilityIdentifier("nextStudent")
                } else {
                    Text(tr("صُححت أوراق كل الطلاب", "Every student's paper is graded")).font(.headline)
                }
                HStack(spacing: 10) {
                    dark(tr("مراجعة الورقة", "Review")) { review(saved) }.accessibilityIdentifier("review")
                    dark(tr("إعادة التصوير", "Take again")) { model.begin(model.student) }
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func dark(_ title: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { Text(title).font(.subheadline.bold()).frame(maxWidth: .infinity, minHeight: 48).background(Color(red: 0.125, green: 0.17, blue: 0.153), in: RoundedRectangle(cornerRadius: 15)) }
    }

    private func round(_ symbol: String, _ name: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) { Image(systemName: symbol).font(.title3.bold()).frame(width: 46, height: 46).background(.white.opacity(0.14), in: Circle()) }.accessibilityLabel(name)
    }

    private var denied: some View {
        VStack(spacing: 12) {
            Text(tr("الكاميرا غير مسموحة", "The camera is not allowed")).font(.title3.bold())
            Button(tr("فتح الإعدادات", "Open Settings")) {
                if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
            }
            .buttonStyle(.borderedProminent)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.black)
    }
}

/// The wrong questions' numbers in red boxes; which of them were left blank or marked twice is said under them.
private struct WrongNumbers: View {
    let list: [PaperScannerModel.Wrong]

    var body: some View {
        if list.isEmpty {
            Text(tr("✓ كل الإجابات صحيحة", "✓ Every answer is right")).font(.headline).foregroundStyle(Color(red: 0.5, green: 0.86, blue: 0.72))
        } else {
            VStack(alignment: .leading, spacing: 8) {
                Text(tr("الأسئلة الخاطئة", "Wrong answers")).font(.subheadline)
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 40, maximum: 40), spacing: 7)], alignment: .leading, spacing: 7) {
                    ForEach(list) { w in
                        Text("\(w.number)").font(.headline).monospacedDigit().frame(width: 40, height: 32).background(Color(red: 0.78, green: 0.22, blue: 0.18), in: RoundedRectangle(cornerRadius: 9))
                    }
                }
                note(.blank, tr("بلا إجابة", "Blank"))
                note(.double, tr("أكثر من إجابة", "More than one answer"))
            }
        }
    }

    @ViewBuilder private func note(_ kind: PaperScannerModel.Wrong.Kind, _ title: String) -> some View {
        let some = list.filter { $0.kind == kind }
        if !some.isEmpty { Text("\(title): " + some.map { "\($0.number)" }.joined(separator: tr("، ", ", "))).font(.footnote).opacity(0.75) }
    }
}
