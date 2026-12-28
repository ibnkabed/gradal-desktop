import CoreGraphics
import Foundation
import ImageIO
import SwiftUI

/// Everything the phone keeps, in one JSON file. The tests, classes and students come from the computer; the phone's own
/// work is the graded papers, which stay `waiting` until the computer says it has them.
struct StoreFile: Codable {
    var classes: [SchoolClass] = []
    var students: [Student] = []
    var quizzes: [Quiz] = []
    var scans: [Scan] = []
    var schoolName = ""
    var teacher = ""
    var rev = 0
    var epoch = ""
    var computer: Computer?
}

struct ScanGrid {
    let questionCount: Int
    let bubbles: [[[Double]]]?
}

/// What the scanner shows after a paper is saved.
struct ResultCard: Equatable {
    let scanId: String
    let quizName: String
    let name: String
    let known: Bool
    let score: String
    let percent: Int
    let again: Bool               // he already had a paper in this test: the newest counts
}

/// The computer's reply to a sync.
private struct SyncReply: Decodable {
    struct Records: Decodable {
        var classes: [SchoolClass]
        var students: [Student]
        var quizzes: [Quiz]
        var scans: [Scan]
    }
    struct School: Decodable {
        var schoolName: String?
        var teacher: String?
    }
    var accepted: [String]
    var refused: [String]
    var rev: Int
    var epoch: String
    var full: Bool
    var records: Records
    var school: School?
}

@MainActor
final class Store: ObservableObject {
    @Published private(set) var db = StoreFile()
    @Published private(set) var syncing = false
    @Published var syncError = ""
    @Published var offeredLink: String?

    private let folder: URL
    private var file: URL { folder.appendingPathComponent("scan.json") }
    private var soon: Task<Void, Never>?

    init() {
        folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("GradalScan", isDirectory: true)
        if CommandLine.arguments.contains("-reset") { try? FileManager.default.removeItem(at: folder) }
        try? FileManager.default.createDirectory(at: folder.appendingPathComponent("images"), withIntermediateDirectories: true)
        if let data = try? Data(contentsOf: file), let saved = try? JSONDecoder().decode(StoreFile.self, from: data) { db = saved }
    }

    private func save() {
        guard let data = try? JSONEncoder().encode(db) else { return }
        try? data.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    func imageURL(_ id: String) -> URL { folder.appendingPathComponent("images/\(id).jpg") }
    func imageHere(_ id: String) -> Bool { FileManager.default.fileExists(atPath: imageURL(id).path) }

    // MARK: - Reading

    var linked: Bool { db.computer != nil }
    var waiting: Int { db.scans.filter { $0.waiting && !$0.orphan }.count }
    var classes: [SchoolClass] { db.classes.filter { $0.archived == nil }.sorted { ($0.prefix, $0.name) < ($1.prefix, $1.name) } }
    var quizzes: [Quiz] { db.quizzes.sorted { ($0.date, $0.code) > ($1.date, $1.code) } }

    func quiz(_ id: String) -> Quiz? { db.quizzes.first { $0.id == id } }
    func scan(_ id: String) -> Scan? { db.scans.first { $0.id == id && !$0.deleted } }
    func student(_ id: String?) -> Student? { id.flatMap { id in db.students.first { $0.id == id } } }
    func className(_ id: String) -> String { db.classes.first { $0.id == id }?.name ?? "" }

    func students(in cls: SchoolClass) -> [Student] {
        db.students.filter { s in
            s.classIds.contains(cls.id) && (cls.archived != nil ? (s.archivedActive ?? false) : (s.archived == nil && s.active))
        }.sorted { ($0.order, $0.name) < ($1.order, $1.name) }
    }

    /// The test's classes; when none was chosen, every class with a student who has a paper.
    func classes(of quiz: Quiz) -> [SchoolClass] {
        var out = db.classes.filter { quiz.classIds.contains($0.id) }
        if out.isEmpty {
            let ids = Set(countedScans(quiz).compactMap { student($0.studentId) }.flatMap(\.classIds))
            out = db.classes.filter { ids.contains($0.id) }
        }
        return out.sorted { ($0.prefix, $0.name) < ($1.prefix, $1.name) }
    }

    /// Everyone a paper may belong to: the test's classes first.
    func studentsFor(_ quiz: Quiz) -> [Student] {
        let all = db.students.filter { $0.archived == nil && $0.active }.sorted { $0.name < $1.name }
        let mine = Set(quiz.classIds)
        return all.filter { !mine.isDisjoint(with: $0.classIds) } + all.filter { mine.isDisjoint(with: $0.classIds) }
    }

    /// The test's own classes first (this year's or not), then this year's lists.
    func studentFor(number: String, _ quiz: Quiz) -> Student? {
        guard !number.isEmpty, !number.contains("?") else { return nil }
        let same = db.students.filter { $0.gradalId == number }, mine = Set(quiz.classIds)
        let near = same.filter { !mine.isDisjoint(with: $0.classIds) }
        let pool = near.isEmpty ? same.filter { $0.archived == nil } : near
        return pool.first { $0.active } ?? pool.first
    }

    /// The newest paper of each student, and every paper whose student is not known.
    func countedScans(_ quiz: Quiz) -> [Scan] {
        var seen = Set<String>()
        return db.scans.filter { $0.quizId == quiz.id && !$0.deleted }.sorted { $0.scannedAt > $1.scannedAt }
            .filter { $0.studentId == nil || seen.insert($0.studentId ?? "").inserted }
    }

    func grade(_ scan: Scan, _ quiz: Quiz) -> (earned: Double, possible: Double) { Grading.grade(quiz, answers: scan.answers) }

    func displayName(_ scan: Scan) -> String {
        if let s = student(scan.studentId) { return s.name }
        return scan.gradalId.isEmpty ? tr("بلا رقم", "No number") : tr("رقم غير معروف \(scan.gradalId)", "Unknown number \(scan.gradalId)")
    }

    var scanGrids: [Int: ScanGrid] {
        Dictionary(db.quizzes.map { ($0.code, ScanGrid(questionCount: $0.questionCount, bubbles: $0.sheetReady ? $0.sheet?.questionBubbles : nil)) },
                   uniquingKeysWith: { a, _ in a })
    }

    // MARK: - Papers

    func addScan(read: SheetRead, jpeg: Data?) -> ResultCard? {
        guard let quiz = db.quizzes.first(where: { $0.code == read.quizCode }) else { return nil }
        let student = studentFor(number: read.studentId, quiz)
        let again = student.map { s in db.scans.contains { $0.quizId == quiz.id && $0.studentId == s.id && !$0.deleted } } ?? false
        var scan = Scan(quizId: quiz.id, studentId: student?.id, gradalId: read.studentId.filter(\.isNumber),
                        answers: (0..<quiz.questionCount).map { $0 < read.answers.count ? read.answers[$0] : "" }, hasImage: false)
        if let jpeg, (try? jpeg.write(to: imageURL(scan.id), options: .atomic)) != nil {
            scan.hasImage = true
            scan.newImage = true
        }
        db.scans.append(scan)
        save()
        syncSoon(after: 3)
        let g = grade(scan, quiz)
        return ResultCard(scanId: scan.id, quizName: quiz.name, name: displayName(scan), known: student != nil, score: ratio(fmt(g.earned), fmt(g.possible)),
                          percent: Int(percentOf(g.earned, g.possible).rounded()), again: again)
    }

    /// The tests whose question paper can be graded.
    var paperQuizzes: [Quiz] { quizzes.filter(\.paperReady) }

    /// The test's students in the order of their classes: whoever a question paper may belong to.
    func paperStudents(_ quiz: Quiz) -> [Student] {
        let of = classes(of: quiz)
        var seen = Set<String>()
        return (of.isEmpty ? classes : of).flatMap { students(in: $0) }.filter { seen.insert($0.id).inserted }
    }

    /// A question paper, saved once all its pages are read; the teacher chose the student first.
    func addPaperScan(_ quiz: Quiz, _ student: Student, _ answers: [String], _ code: Int, _ jpeg: Data?) -> Scan {
        var scan = Scan(quizId: quiz.id, studentId: student.id, gradalId: student.gradalId, answers: answers, hasImage: false)
        scan.paperCode = code
        if let jpeg, (try? jpeg.write(to: imageURL(scan.id), options: .atomic)) != nil {
            scan.hasImage = true
            scan.newImage = true
        }
        db.scans.append(scan)
        save()
        syncSoon(after: 3)
        return scan
    }

    /// A paper entered by hand, saved with its first answers.
    func newScan(_ quiz: Quiz, _ student: Student) -> Scan {
        Scan(quizId: quiz.id, studentId: student.id, gradalId: student.gradalId, answers: Array(repeating: "", count: quiz.questionCount), hasImage: false)
    }

    func saveScan(_ changed: Scan) {
        var s = changed
        s.edited = true
        s.updatedAt = Stamp.after(s.updatedAt)
        s.waiting = true
        if let i = db.scans.firstIndex(where: { $0.id == s.id }) {
            s.newImage = db.scans[i].newImage
            db.scans[i] = s
        } else {
            db.scans.append(s)
        }
        save()
        syncSoon(after: 1)
    }

    func deleteScan(_ id: String) {
        guard let i = db.scans.firstIndex(where: { $0.id == id }) else { return }
        try? FileManager.default.removeItem(at: imageURL(id))
        db.scans[i].deleted = true
        db.scans[i].newImage = false
        db.scans[i].waiting = true
        db.scans[i].updatedAt = Stamp.after(db.scans[i].updatedAt)
        save()
        syncSoon(after: 1)
    }

    // MARK: - The computer

    func link(_ text: String) async throws {
        let computer = try await Computer.link(Invitation(text))
        if db.computer?.id != computer.id {             // another computer: its records replace the old one's
            let kept = db.computer == nil ? db.scans : []
            for s in db.scans where !kept.contains(s) { try? FileManager.default.removeItem(at: imageURL(s.id)) }
            db = StoreFile()
            db.scans = kept
        }
        db.computer = computer
        db.rev = 0
        db.epoch = ""
        save()
        await sync()
    }

    /// Forgets the computer and everything that came from it.
    func unlink() {
        for s in db.scans { try? FileManager.default.removeItem(at: imageURL(s.id)) }
        db = StoreFile()
        syncError = ""
        save()
    }

    func syncSoon(after seconds: Double) {
        guard linked else { return }
        soon?.cancel()
        soon = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
            if !Task.isCancelled { await self?.sync() }
        }
    }

    func sync() async {
        guard var computer = db.computer, !syncing else { return }
        syncing = true
        defer { syncing = false }
        do {
            guard let host = await Network.find(computer.hosts, port: computer.port, id: computer.id) else { throw LinkError.notFound }
            repeat {
                let batch = Array(db.scans.filter { $0.waiting && !$0.orphan }.prefix(8))
                let body: [String: Any] = ["op": "sync", "since": db.rev, "epoch": db.epoch, "now": Stamp.now(), "scans": batch.map(outgoing)]
                let reply = try JSONDecoder().decode(SyncReply.self, from: await computer.ask(host, body))
                guard db.computer?.deviceId == computer.deviceId else { return }     // unlinked meanwhile
                apply(reply, sent: batch)
                if !batch.isEmpty, reply.accepted.isEmpty, reply.refused.isEmpty { throw LinkError.server }
            } while waiting > 0
            computer.hosts = Array(([host] + computer.hosts.filter { $0 != host }).prefix(4))
            computer.lastSync = Stamp.now()
            db.computer = computer
            syncError = ""
            save()
        } catch {
            syncError = (error as? LocalizedError)?.errorDescription ?? LinkError.server.errorDescription ?? ""
        }
    }

    private func outgoing(_ s: Scan) -> [String: Any] {
        var out: [String: Any] = ["id": s.id, "quizId": s.quizId, "gradalId": s.gradalId, "answers": s.answers, "scannedAt": s.scannedAt,
                                  "updatedAt": s.updatedAt, "edited": s.edited, "deleted": s.deleted]
        if let id = s.studentId { out["studentId"] = id }
        if let code = s.paperCode { out["paperCode"] = code }
        if s.newImage, let data = try? Data(contentsOf: imageURL(s.id)) { out["image"] = data.base64EncodedString() }
        return out
    }

    private func apply(_ r: SyncReply, sent: [Scan]) {
        for s in sent {
            guard let i = db.scans.firstIndex(where: { $0.id == s.id }) else { continue }
            if r.refused.contains(s.id) {
                db.scans[i].orphan = true
            } else if r.accepted.contains(s.id) {
                db.scans[i].newImage = false
                if db.scans[i].updatedAt == s.updatedAt { db.scans[i].waiting = false }    // unless changed while it travelled
            }
        }
        if r.full {
            let mine = db.scans.filter { $0.waiting || $0.orphan }
            let needed = Set(mine.map(\.quizId))
            db.classes = []
            db.students = []
            db.quizzes = db.quizzes.filter { needed.contains($0.id) }
            db.scans = mine
        }
        func merge<T: Identifiable>(_ list: inout [T], _ new: [T], gone: (T) -> Bool) where T.ID == String {
            var at = Dictionary(uniqueKeysWithValues: list.enumerated().map { ($1.id, $0) })
            for x in new {
                if let i = at[x.id] { list[i] = x } else { at[x.id] = list.count; list.append(x) }
            }
            list.removeAll(where: gone)
        }
        let busy = Set(db.scans.filter(\.waiting).map(\.id))
        merge(&db.classes, r.records.classes) { $0.deleted }
        merge(&db.students, r.records.students) { $0.deleted }
        merge(&db.quizzes, r.records.quizzes) { $0.deleted }
        merge(&db.scans, r.records.scans.filter { !busy.contains($0.id) }) { $0.deleted && !$0.waiting }
        db.rev = r.rev
        db.epoch = r.epoch
        db.schoolName = r.school?.schoolName ?? db.schoolName
        db.teacher = r.school?.teacher ?? db.teacher
        save()
    }

    /// The photo of a paper graded on another phone, kept once fetched.
    func fetchImage(_ id: String) async {
        guard let computer = db.computer, !imageHere(id),
              let host = await Network.find(computer.hosts, port: computer.port, id: computer.id),
              let data = try? await computer.ask(host, ["op": "image", "scanId": id]),
              let reply = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let jpeg = (reply["image"] as? String).flatMap({ Data(base64Encoded: $0) }), !jpeg.isEmpty else { return }
        try? jpeg.write(to: imageURL(id), options: .atomic)
    }

    // MARK: - Corrected papers

    private func photo(_ id: String) -> CGImage? {
        guard let source = CGImageSourceCreateWithURL(imageURL(id) as CFURL, nil) else { return nil }
        return CGImageSourceCreateImageAtIndex(source, 0, nil)
    }

    private func gradedPage(_ scan: Scan, _ quiz: Quiz) -> GradedPage.Page {
        let bubbles = quiz.sheet?.questionBubbles ?? [], earned = Grading.perQuestion(quiz, answers: scan.answers), g = grade(scan, quiz)
        return GradedPage.Page(
            image: photo(scan.id),
            questions: (0..<quiz.questionCount).map { i in
                GradedPage.Question(bubbles: i < bubbles.count ? bubbles[i] : [], answer: i < scan.answers.count ? scan.answers[i] : "",
                                    key: i < quiz.key.count ? quiz.key[i] : "", earned: earned[i])
            },
            earned: g.earned, possible: g.possible, scoreLabel: quiz.isArabic ? "الدرجة" : "Score",
            noImage: quiz.isArabic ? "أُدخلت هذه الورقة يدويًا" : "This paper was entered by hand")
    }

    /// The pages of the paper's correction copy: one, or a question paper's own pages.
    func gradedPages(_ scan: Scan, _ quiz: Quiz) -> [GradedPage.Page] {
        let whole = gradedPage(scan, quiz)
        guard let sheet = quiz.paperSheets.first(where: { $0.code == scan.paperCode }) else { return [whole] }
        return (0..<max(sheet.pages, 1)).map { n in
            var page = whole
            page.image = whole.image.flatMap { ReviewImage.part($0, n, of: max(sheet.pages, 1)) }
            page.noImage = quiz.isArabic ? "صورة هذه الورقة غير متاحة" : "No photo of this paper"
            page.questions = sheet.indices(onPage: n).filter { $0 < whole.questions.count }.map { i in
                var q = whole.questions[i]
                q.bubbles = sheet.questions[i].bubbles
                return q
            }
            page.place = n == 0 ? .questionPaperFirst : .questionPaperNext
            return page
        }
    }

    /// The correction copy for the screen, a question paper's pages under each other.
    func gradedImage(_ scan: Scan, _ quiz: Quiz) -> CGImage? {
        GradedPage.column(gradedPages(scan, quiz).compactMap { GradedPage.image($0, bubbleRadiusMm: bubbleRadius) })
    }

    var bubbleRadius: Double { (LayoutStore.shared?.bubbleDiameterMm ?? 3.6) / 2 }
}
