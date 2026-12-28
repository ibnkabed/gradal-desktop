import Foundation

/// The records the computer sends (shared/PROTOCOL.md). Decoders are lenient, so a newer computer never breaks the phone.
struct SchoolClass: Codable, Identifiable, Hashable {
    var id: String
    var name: String
    var prefix: Int
    var archived: String?
    var deleted: Bool

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = (try? c.decode(String.self, forKey: .name)) ?? ""
        prefix = (try? c.decode(Int.self, forKey: .prefix)) ?? 0
        archived = try? c.decode(String.self, forKey: .archived)
        deleted = (try? c.decode(Bool.self, forKey: .deleted)) ?? false
    }
}

struct Student: Codable, Identifiable, Hashable {
    var id: String
    var classIds: [String]
    var name: String
    var gradalId: String          // three digits, printed on his sheets
    var order: Int
    var active: Bool
    var archived: String?
    var archivedActive: Bool?
    var deleted: Bool

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        classIds = (try? c.decode([String].self, forKey: .classIds)) ?? []
        name = (try? c.decode(String.self, forKey: .name)) ?? ""
        gradalId = (try? c.decode(String.self, forKey: .gradalId)) ?? ""
        order = (try? c.decode(Int.self, forKey: .order)) ?? 9999
        active = (try? c.decode(Bool.self, forKey: .active)) ?? true
        archived = try? c.decode(String.self, forKey: .archived)
        archivedActive = try? c.decode(Bool.self, forKey: .archivedActive)
        deleted = (try? c.decode(Bool.self, forKey: .deleted)) ?? false
    }
}

struct QuizSection: Codable, Hashable {
    var name: String
    var from: Int                 // 1-based, inclusive
    var to: Int
}

/// Where the questions sit on the answer sheet, in millimetres on A4: questionBubbles[question][choice] = [x, y].
struct QuizSheet: Codable, Hashable {
    var questionBubbles: [[[Double]]]
}

/// One printed layout of the self-grading question paper (the computer lays it out): its own barcode code, and where
/// each question's bubbles sit on which page. A change that moves the bubbles gets a new code, so copies printed
/// before it are still read at their own places.
struct PaperSheet: Codable, Hashable {
    struct Question: Codable, Hashable {
        var page: Int                // 1-based
        var bubbles: [[Double]]      // A–D, or true / false -> [x, y] in mm
    }

    var code: Int
    var version: Int                 // of shared/paper-layout.json
    var pages: Int
    var questions: [Question]

    /// The questions (0-based) of page n (0-based, as the barcode says it).
    func indices(onPage n: Int) -> [Int] {
        questions.indices.filter { questions[$0].page == n + 1 }
    }
}

struct Quiz: Codable, Identifiable, Hashable {
    var id: String
    var code: Int                 // printed in the sheet's barcode
    var name: String
    var date: String              // yyyy-MM-dd
    var classIds: [String]
    var language: String
    var questionCount: Int
    var sheet: QuizSheet?
    var key: [String]             // accepted letters per question; "" = not counted
    var points: [Double]
    var sections: [QuizSection]
    var paperSheets: [PaperSheet] // the layouts its question paper was printed in, the current one last
    var deleted: Bool

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        code = (try? c.decode(Int.self, forKey: .code)) ?? 0
        name = (try? c.decode(String.self, forKey: .name)) ?? ""
        date = (try? c.decode(String.self, forKey: .date)) ?? ""
        classIds = (try? c.decode([String].self, forKey: .classIds)) ?? []
        language = (try? c.decode(String.self, forKey: .language)) ?? "ar"
        key = (try? c.decode([String].self, forKey: .key)) ?? []
        questionCount = (try? c.decode(Int.self, forKey: .questionCount)) ?? key.count
        sheet = try? c.decode(QuizSheet.self, forKey: .sheet)
        points = (try? c.decode([Double].self, forKey: .points)) ?? []
        sections = (try? c.decode([QuizSection].self, forKey: .sections)) ?? []
        paperSheets = (try? c.decode([PaperSheet].self, forKey: .paperSheets)) ?? []
        deleted = (try? c.decode(Bool.self, forKey: .deleted)) ?? false
    }

    var isArabic: Bool { language == "ar" }
    var sheetReady: Bool { questionCount > 0 && (sheet?.questionBubbles.count ?? 0) >= questionCount }
    var paperSheet: PaperSheet? { paperSheets.last }
    var paperReady: Bool { questionCount > 0 && paperSheet?.questions.count == questionCount }
    func point(_ i: Int) -> Double { i < points.count ? points[i] : 1 }

    /// Sections inside the questions only.
    var validSections: [QuizSection] { sections.filter { 1 <= $0.from && $0.from <= $0.to && $0.to <= questionCount } }
}

struct Scan: Codable, Identifiable, Hashable {
    var id: String
    var quizId: String
    var studentId: String?
    var gradalId: String
    var answers: [String]         // "" blank, "BD" more than one (never earns)
    var scannedAt: String
    var updatedAt: String
    var edited: Bool
    var hasImage: Bool
    var deleted = false
    var paperCode: Int?           // graded on the question paper printed in this layout; none for an answer sheet
    // the phone's own marks, never sent
    var waiting = false           // not on the computer yet
    var newImage = false          // its photo is not on the computer yet
    var orphan = false            // its test is no longer on the computer: kept here, not sent again

    enum CodingKeys: String, CodingKey {
        case id, quizId, studentId, gradalId, answers, scannedAt, updatedAt, edited, hasImage, deleted, paperCode, waiting, newImage, orphan
    }

    init(quizId: String, studentId: String?, gradalId: String, answers: [String], hasImage: Bool) {
        id = UUID().uuidString.lowercased()
        self.quizId = quizId
        self.studentId = studentId
        self.gradalId = gradalId
        self.answers = answers
        scannedAt = Stamp.now()
        updatedAt = scannedAt
        edited = false
        self.hasImage = hasImage
        waiting = true
        newImage = hasImage
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        quizId = (try? c.decode(String.self, forKey: .quizId)) ?? ""
        studentId = try? c.decode(String.self, forKey: .studentId)
        gradalId = (try? c.decode(String.self, forKey: .gradalId)) ?? ""
        answers = (try? c.decode([String].self, forKey: .answers)) ?? []
        scannedAt = (try? c.decode(String.self, forKey: .scannedAt)) ?? ""
        updatedAt = (try? c.decode(String.self, forKey: .updatedAt)) ?? ""
        edited = (try? c.decode(Bool.self, forKey: .edited)) ?? false
        hasImage = (try? c.decode(Bool.self, forKey: .hasImage)) ?? false
        deleted = (try? c.decode(Bool.self, forKey: .deleted)) ?? false
        paperCode = try? c.decode(Int.self, forKey: .paperCode)
        waiting = (try? c.decode(Bool.self, forKey: .waiting)) ?? false
        newImage = (try? c.decode(Bool.self, forKey: .newImage)) ?? false
        orphan = (try? c.decode(Bool.self, forKey: .orphan)) ?? false
    }
}

/// ISO-8601 in UTC with milliseconds, as the computer writes them: comparing the texts compares the times.
enum Stamp {
    private static func formatter(_ fraction: Bool) -> ISO8601DateFormatter {
        let f = ISO8601DateFormatter()
        f.formatOptions = fraction ? [.withInternetDateTime, .withFractionalSeconds] : [.withInternetDateTime]
        return f
    }

    static func now() -> String { formatter(true).string(from: Date()) }
    static func date(_ s: String) -> Date? { formatter(true).date(from: s) ?? formatter(false).date(from: s) }

    /// Now, and always later than the time before it.
    static func after(_ old: String) -> String {
        let next = (date(old) ?? .distantPast).addingTimeInterval(0.002)
        return formatter(true).string(from: max(Date(), next))
    }

    static func shown(_ s: String) -> String {
        guard let d = date(s) else { return "—" }
        let f = DateFormatter()
        f.locale = Locale(identifier: Lang.isArabic ? "ar@numbers=latn" : "en")
        f.calendar = Calendar(identifier: .gregorian)
        f.dateStyle = .medium
        f.timeStyle = .short
        f.doesRelativeDateFormatting = true
        return f.string(from: d)
    }
}

/// shared/sheet-layouts.json, inside the app.
enum LayoutStore {
    static let shared: SheetLayouts? = Bundle.main.url(forResource: "sheet-layouts", withExtension: "json").flatMap { try? SheetLayouts.load(from: $0) }
}

/// shared/paper-layout.json, inside the app: the frame of the question paper that is graded itself.
enum PaperLayoutStore {
    static let shared: SheetLayouts? = Bundle.main.url(forResource: "paper-layout", withExtension: "json").flatMap { try? SheetLayouts.load(from: $0) }
}

/// 8, 7.5, 6.25
func fmt(_ v: Double) -> String {
    let r = (v * 100).rounded() / 100
    return r == r.rounded() ? String(Int(r)) : String(format: "%g", r)
}

func percentOf(_ earned: Double, _ possible: Double) -> Double { possible > 0 ? earned / possible * 100 : 0 }
