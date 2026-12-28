import SwiftUI

struct StudentsView: View {
    @EnvironmentObject private var store: Store
    @State private var search = ""

    var body: some View {
        NavigationStack {
            Group {
                if store.classes.isEmpty {
                    ContentUnavailableView(tr("لا فصول بعد", "No classes yet"), systemImage: "person.3",
                                           description: Text(tr("تأتي الفصول وأسماء الطلاب من الكمبيوتر.", "Classes and students come from the computer.")))
                } else {
                    List {
                        ForEach(store.classes) { cls in
                            let found = store.students(in: cls).filter { search.isEmpty || $0.name.localizedCaseInsensitiveContains(search) || $0.gradalId == search }
                            if !found.isEmpty {
                                Section {
                                    if search.isEmpty {
                                        NavigationLink {
                                            RecordView(name: cls.name, kinds: [], table: { _ in store.record(cls) })
                                        } label: { Label(tr("سجل درجات الفصل", "The class's grade record"), systemImage: "tablecells").font(.headline) }
                                    }
                                    ForEach(found) { st in
                                        NavigationLink { StudentView(student: st) } label: {
                                            HStack {
                                                Text(st.name)
                                                Spacer()
                                                Text(st.gradalId).monospacedDigit().foregroundStyle(.secondary)
                                            }
                                        }
                                    }
                                } header: { Text("\(cls.name) · \(studentsWord(store.students(in: cls).count))") }
                            }
                        }
                    }
                    .flat()
                    .searchable(text: $search, prompt: tr("بحث باسم الطالب أو رقمه", "Search by name or number"))
                    .refreshable { await store.sync() }
                }
            }
            .navigationTitle(tr("الطلاب", "Students"))
        }
    }
}

/// One student in every test.
struct StudentView: View {
    @EnvironmentObject private var store: Store
    let student: Student
    @State private var paper: Scan?

    var body: some View {
        let rows = store.quizzes.compactMap { q in store.countedScans(q).first { $0.studentId == student.id }.map { (q, $0) } }
        let percents = rows.map { q, s -> Double in let g = store.grade(s, q); return percentOf(g.earned, g.possible) }
        List {
            Section {
                LabeledContent(tr("الفصل", "Class"), value: student.classIds.map(store.className).joined(separator: tr("، ", ", ")))
                LabeledContent(tr("رقمه في الورقة", "Number on the sheet"), value: student.gradalId)
                LabeledContent(tr("المتوسط", "Average"), value: percents.isEmpty ? "—" : "\(Int((percents.reduce(0, +) / Double(percents.count)).rounded()))%")
            }
            Section(tr("الاختبارات", "Tests")) {
                if rows.isEmpty { Text(tr("لا أوراق بعد", "No papers yet")).foregroundStyle(.secondary) }
                ForEach(rows, id: \.1.id) { q, s in
                    let g = store.grade(s, q)
                    Button { paper = s } label: {
                        HStack {
                            VStack(alignment: .leading) {
                                Text(q.name).foregroundStyle(.primary)
                                Text(q.date).font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Text(ratio(fmt(g.earned), fmt(g.possible))).bold().monospacedDigit()
                                .foregroundStyle(percentOf(g.earned, g.possible) >= 60 ? Color.good : Color.bad)
                        }
                    }
                    .tint(Color.primary)
                }
            }
        }
        .flat()
        .navigationTitle(student.name).navigationBarTitleDisplayMode(.inline)
        .sheet(item: $paper) { scan in NavigationStack { PaperView(scan: scan) } }
    }
}
