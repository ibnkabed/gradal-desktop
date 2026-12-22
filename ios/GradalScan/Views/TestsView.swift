import SwiftUI

struct TestsView: View {
    @EnvironmentObject private var store: Store
    let openComputer: () -> Void
    @State private var search = ""
    @State private var scanning = false

    private var shown: [Quiz] { search.isEmpty ? store.quizzes : store.quizzes.filter { $0.name.localizedCaseInsensitiveContains(search) } }

    var body: some View {
        NavigationStack {
            Group {
                if store.quizzes.isEmpty { empty } else { list }
            }
            .navigationTitle(tr("الاختبارات", "Tests"))
            .navigationDestination(for: Quiz.self) { TestView(quizId: $0.id) }
        }
        .fullScreenCover(isPresented: $scanning) { ScannerView() }
    }

    private var list: some View {
        List {
            if !store.syncError.isEmpty, store.waiting > 0 {
                Label(tr("\(papersWord(store.waiting)) بانتظار الكمبيوتر، ومحفوظة في الجوال.", "\(papersWord(store.waiting)) waiting for the computer, safe on this phone."), systemImage: "wifi.slash")
                    .font(.subheadline).foregroundStyle(.orange)
            }
            ForEach(shown) { quiz in NavigationLink(value: quiz) { TestRow(quiz: quiz) } }
        }
        .searchable(text: $search, prompt: tr("بحث", "Search"))
        .refreshable { await store.sync() }
        .safeAreaInset(edge: .bottom) {
            Button { scanning = true } label: {
                Label(tr("تصحيح الأوراق", "Grade papers"), systemImage: "camera.viewfinder").font(.title3.bold()).frame(maxWidth: .infinity).padding(.vertical, 8)
            }
            .buttonStyle(.borderedProminent).buttonBorderShape(.roundedRectangle(radius: 16)).padding(.horizontal).padding(.vertical, 8).background(.bar)
            .accessibilityIdentifier("scan")
        }
    }

    private var empty: some View {
        ContentUnavailableView {
            Label(store.linked ? tr("لا اختبارات بعد", "No tests yet") : tr("اربط كمبيوترك أولًا", "Link your computer first"), systemImage: store.linked ? "checklist" : "desktopcomputer")
        } description: {
            Text(store.linked ? tr("أعدّ اختبارك في Gradal Desktop، فيظهر هنا وحده.", "Make your test in Gradal Desktop; it appears here by itself.")
                 : tr("تُعدّ الاختبارات في Gradal Desktop على Windows أو Mac، وتُصحَّح هنا بالكاميرا.", "Tests are made in Gradal Desktop on Windows or Mac, and graded here with the camera."))
        } actions: {
            if store.linked {
                Button(tr("مزامنة", "Sync")) { Task { await store.sync() } }.buttonStyle(.borderedProminent)
            } else {
                Button(tr("ربط الكمبيوتر", "Link the computer"), action: openComputer).buttonStyle(.borderedProminent)
            }
        }
    }
}

struct TestRow: View {
    @EnvironmentObject private var store: Store
    let quiz: Quiz

    var body: some View {
        let classes = store.classes(of: quiz), total = classes.reduce(0) { $0 + store.students(in: $1).count }, done = store.countedScans(quiz).count
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text(quiz.name).font(.headline)
                Text(([classes.map(\.name).joined(separator: tr("، ", ", ")), quiz.date, questionsWord(quiz.questionCount)]).filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.subheadline).foregroundStyle(.secondary)
            }
            Spacer()
            if done > 0 {
                Text(ratio("\(done)", "\(max(total, done))")).font(.subheadline.bold()).monospacedDigit().foregroundStyle(Color.accentColor)
                    .padding(.horizontal, 10).padding(.vertical, 5).background(Color.accentColor.opacity(0.13), in: Capsule())
            }
        }
        .padding(.vertical, 3)
    }
}

/// One test: its numbers, every student's grade, and the way to its grade record.
struct TestView: View {
    @EnvironmentObject private var store: Store
    let quizId: String
    @State private var classId = ""
    @State private var scanning = false
    @State private var paper: Scan?

    var body: some View {
        Group {
            if let quiz = store.quiz(quizId) { content(quiz) } else {
                ContentUnavailableView(tr("حُذف هذا الاختبار من الكمبيوتر", "This test was deleted on the computer"), systemImage: "trash")
            }
        }
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $paper) { scan in NavigationStack { PaperView(scan: scan) } }
        .fullScreenCover(isPresented: $scanning) { ScannerView() }
    }

    private func content(_ quiz: Quiz) -> some View {
        let papers = store.countedScans(quiz), classes = store.classes(of: quiz)
        let by = Dictionary(papers.compactMap { s in s.studentId.map { ($0, s) } }, uniquingKeysWith: { a, _ in a })
        let listed = Set(classes.flatMap { store.students(in: $0) }.map(\.id))
        let strangers = papers.filter { !listed.contains($0.studentId ?? "") }
        let percents = papers.map { s -> Double in let g = store.grade(s, quiz); return percentOf(g.earned, g.possible) }
        return List {
            Section {
                HStack {
                    stat("\(papers.count)", tr("الأوراق", "Papers"))
                    stat(percents.isEmpty ? "—" : "\(Int((percents.reduce(0, +) / Double(percents.count)).rounded()))%", tr("المتوسط", "Average"))
                    stat(percents.max().map { "\(Int($0.rounded()))%" } ?? "—", tr("الأعلى", "Highest"))
                    stat(percents.min().map { "\(Int($0.rounded()))%" } ?? "—", tr("الأدنى", "Lowest"))
                }
                NavigationLink {
                    RecordView(name: quiz.name, kinds: quiz.validSections.isEmpty ? [.total, .questions] : RecordKind.allCases, table: { store.record(quiz, $0) },
                               papers: papers.isEmpty ? nil : { store.gradedPapers(quiz) })
                } label: { Label(tr("سجل الدرجات", "Grade record"), systemImage: "tablecells").font(.headline) }
                    .accessibilityIdentifier("record")
            }
            if !strangers.isEmpty {
                Section(tr("بلا طالب معروف: اضغط لتختاره", "No known student: tap to choose")) { ForEach(strangers) { s in paperRow(store.displayName(s), s, quiz) } }
            }
            if classes.count > 1 {
                Picker(tr("الفصل", "Class"), selection: $classId) {
                    Text(tr("كل الفصول", "All classes")).tag("")
                    ForEach(classes) { Text($0.name).tag($0.id) }
                }
            }
            ForEach(classes.filter { classId.isEmpty || $0.id == classId }) { cls in
                Section(cls.name) {
                    ForEach(store.students(in: cls)) { st in
                        if let scan = by[st.id] { paperRow(st.name, scan, quiz) } else {
                            Button { paper = store.newScan(quiz, st) } label: {
                                HStack {
                                    Text(st.name).foregroundStyle(.primary)
                                    Spacer()
                                    Text(tr("لم تُصحح", "Not graded")).font(.subheadline).foregroundStyle(.secondary)
                                }
                            }
                            .tint(Color.primary)
                        }
                    }
                }
            }
        }
        .navigationTitle(quiz.name)
        .refreshable { await store.sync() }
        .safeAreaInset(edge: .bottom) {
            Button { scanning = true } label: {
                Label(tr("تصحيح الأوراق", "Grade papers"), systemImage: "camera.viewfinder").font(.headline).frame(maxWidth: .infinity).padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent).buttonBorderShape(.roundedRectangle(radius: 16)).padding(.horizontal).padding(.vertical, 8).background(.bar)
        }
    }

    private func stat(_ value: String, _ label: String) -> some View {
        VStack(spacing: 2) {
            Text(value).font(.title3.bold()).monospacedDigit()
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity)
    }

    private func paperRow(_ name: String, _ scan: Scan, _ quiz: Quiz) -> some View {
        let g = store.grade(scan, quiz), p = percentOf(g.earned, g.possible)
        return Button { paper = scan } label: {
            HStack {
                Text(name).foregroundStyle(.primary)
                if scan.waiting { Image(systemName: "clock").font(.caption).foregroundStyle(.orange).accessibilityLabel(tr("بانتظار الكمبيوتر", "Waiting for the computer")) }
                Spacer()
                Text(ratio(fmt(g.earned), fmt(g.possible))).bold().monospacedDigit().foregroundStyle(p >= 60 ? Color.green : Color.red)
            }
        }
        .tint(Color.primary)
    }
}
