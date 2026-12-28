import CoreGraphics
import CoreText
import Foundation

/// One grade record: a table per class, written as a PDF to view, print and send, or as an Excel file.
struct GradeTable {
    struct Page {
        var name: String                 // the class
        var header: [String]
        var rows: [[XLSXCell]]           // number, name, then the grades; a student with no paper has none, never a zero
    }

    var title: String
    var subtitle: String
    var footer: String
    var pages: [Page]
    var wide: Bool                       // on its side: one column per question, or many tests
    var rtl: Bool

    func workbook() -> Data {
        XLSXWriter.workbook(pages.map { p in
            let middle = max(0, p.header.count - 3)
            return XLSXSheet(name: p.name, rightToLeft: rtl, columnWidths: [8, 34] + Array(repeating: middle > 8 ? 6 : 16, count: middle) + [14], defaultWidth: 13,
                             rows: [p.header.map { Int($0).map { .number(Double($0)) } ?? .text($0) }] + p.rows, boldFirstRow: true)
        })
    }

    private static let line = CGColor(srgbRed: 0.72, green: 0.75, blue: 0.8, alpha: 1)
    private static let head = CGColor(srgbRed: 0.878, green: 0.949, blue: 0.918, alpha: 1)
    private static let band = CGColor(srgbRed: 0.975, green: 0.978, blue: 0.985, alpha: 1)
    private static let ink = CGColor(srgbRed: 0.07, green: 0.09, blue: 0.16, alpha: 1)
    private static let soft = CGColor(srgbRed: 0.38, green: 0.42, blue: 0.5, alpha: 1)

    /// A4, each class on its own page or pages.
    func pdf() -> Data {
        var box = wide ? CGRect(x: 0, y: 0, width: 841.89, height: 595.276) : CGRect(x: 0, y: 0, width: 595.276, height: 841.89)
        let out = NSMutableData()
        guard let consumer = CGDataConsumer(data: out as CFMutableData), let ctx = CGContext(consumer: consumer, mediaBox: &box, nil) else { return Data() }
        let margin: CGFloat = 34, headHeight: CGFloat = 26, top: CGFloat = 54, bottom: CGFloat = 20
        let area = box.width - 2 * margin
        for p in pages {
            let middle = max(0, p.header.count - 3)
            let idWidth: CGFloat = wide ? 32 : 46, last: CGFloat = wide ? 60 : 92
            let name = middle == 0 ? area - idWidth - last : wide ? 150 : max(130, min(210, area - idWidth - last - CGFloat(middle) * 78))
            let cell = middle == 0 ? 0 : (area - idWidth - last - name) / CGFloat(middle)
            let widths = [idWidth, name] + Array(repeating: cell, count: middle) + [last]
            let room = box.height - 2 * margin - top - headHeight - bottom
            let rowHeight = min(wide ? 19 : 23, max(wide ? 14 : 18, room / CGFloat(max(1, p.rows.count))))
            let perPage = max(1, Int(room / rowHeight)), count = max(1, (p.rows.count + perPage - 1) / perPage)
            let size: CGFloat = wide ? 8.5 : 11
            for n in 0..<count {
                ctx.beginPDFPage(nil)
                let y0 = box.height - margin
                draw(ctx, title, CGRect(x: margin, y: y0 - 22, width: area, height: 22), 16, true, Self.ink)
                draw(ctx, "\(p.name) — \(subtitle)", CGRect(x: margin, y: y0 - 42, width: area, height: 16), 11, false, Self.soft)
                func row(_ texts: [String], _ y: CGFloat, _ h: CGFloat, _ fill: CGColor?, bold: Bool) {
                    var x = rtl ? box.width - margin : margin
                    for (i, w) in widths.enumerated() {
                        if rtl { x -= w }
                        let r = CGRect(x: x, y: y, width: w, height: h)
                        if let fill { ctx.setFillColor(fill); ctx.fill(r) }
                        ctx.setStrokeColor(Self.line)
                        ctx.setLineWidth(0.5)
                        ctx.stroke(r)
                        let text = i < texts.count ? texts[i] : "", inside = r.insetBy(dx: 3, dy: 0)
                        if bold, i > 1, i < widths.count - 1, let cut = text.range(of: " (", options: .backwards) {      // a test's name over its points
                            draw(ctx, String(text[..<cut.lowerBound]), inside.offsetBy(dx: 0, dy: h * 0.22), size, true, Self.ink)
                            draw(ctx, String(text[text.index(after: cut.lowerBound)...]), inside.offsetBy(dx: 0, dy: -h * 0.24), size * 0.85, true, Self.ink)
                        } else {
                            draw(ctx, text, inside, size, bold || i == widths.count - 1, Self.ink)
                        }
                        if !rtl { x += w }
                    }
                }
                var y = y0 - top - headHeight
                row(p.header, y, headHeight, Self.head, bold: true)
                for (k, cells) in p.rows.dropFirst(n * perPage).prefix(perPage).enumerated() {
                    y -= rowHeight
                    row(cells.enumerated().map { i, c in
                        switch c {
                        case .number(let v): return fmt(v)
                        case .text(let s), .formula(let s): return s
                        case .empty: return i == cells.count - 1 ? "—" : ""
                        }
                    }, y, rowHeight, k % 2 == 1 ? Self.band : nil, bold: false)
                }
                draw(ctx, footer + (count > 1 ? "  ·  \(n + 1) / \(count)" : ""), CGRect(x: margin, y: margin - 8, width: area, height: 14), 8.5, false, Self.soft)
                ctx.endPDFPage()
            }
        }
        ctx.closePDF()
        return out as Data
    }

    /// One line centred in its box: made smaller when it is long, then cut with «…».
    private func draw(_ ctx: CGContext, _ s: String, _ r: CGRect, _ size: CGFloat, _ bold: Bool, _ color: CGColor) {
        guard !s.isEmpty else { return }
        func make(_ size: CGFloat) -> CTLine {
            let font = CTFontCreateUIFontForLanguage(bold ? .emphasizedSystem : .system, size, nil) ?? CTFontCreateWithName("Helvetica" as CFString, size, nil)
            return CTLineCreateWithAttributedString(NSAttributedString(string: s, attributes: [
                NSAttributedString.Key(kCTFontAttributeName as String): font, NSAttributedString.Key(kCTForegroundColorAttributeName as String): color,
            ]) as CFAttributedString)
        }
        func width(_ line: CTLine) -> CGFloat { CGFloat(CTLineGetTypographicBounds(line, nil, nil, nil)) }
        var used = size, shown = make(size)
        if width(shown) > r.width {
            used = max(size * 0.62, size * r.width / width(shown))
            shown = make(used)
            if width(shown) > r.width + 0.5 {
                let dots = CTLineCreateWithAttributedString(NSAttributedString(string: "…", attributes: [
                    NSAttributedString.Key(kCTFontAttributeName as String): CTFontCreateWithName("Helvetica" as CFString, used, nil),
                ]) as CFAttributedString)
                shown = CTLineCreateTruncatedLine(shown, Double(r.width), .end, dots) ?? shown
            }
        }
        ctx.textMatrix = .identity
        ctx.textPosition = CGPoint(x: r.midX - width(shown) / 2, y: r.midY - used * 0.35)
        CTLineDraw(shown, ctx)
    }
}

enum RecordKind: String, CaseIterable, Identifiable {
    case total, sections, questions
    var id: String { rawValue }
    var title: String {
        switch self {
        case .total: return tr("المجموع", "Totals")
        case .sections: return tr("الأقسام", "Sections")
        case .questions: return tr("الأسئلة", "Questions")
        }
    }
}

extension Store {
    private var footer: String { [db.schoolName, db.teacher].filter { !$0.isEmpty }.joined(separator: "  ·  ") }

    private func number(_ s: Student) -> XLSXCell { Int(s.gradalId).map { .number(Double($0)) } ?? .text(s.gradalId) }

    /// One test: the totals, each section, or each question.
    func record(_ quiz: Quiz, _ kind: RecordKind) -> GradeTable {
        let n = quiz.questionCount, sections = quiz.validSections
        let top = Grading.perQuestionMax(quiz)
        func part(_ v: [Double], _ s: QuizSection) -> Double { v[(s.from - 1)..<s.to].reduce(0, +) }
        let papers = Dictionary(countedScans(quiz).compactMap { s in s.studentId.map { ($0, s) } }, uniquingKeysWith: { a, _ in a })
        let middle: [String]
        switch kind {
        case .total: middle = []
        case .sections: middle = sections.map { "\($0.name) (\(fmt(part(top, $0))))" }
        case .questions: middle = (0..<n).map { String($0 + 1) }
        }
        let header = [tr("الرقم", "ID"), tr("اسم الطالب", "Student")] + middle + [tr("المجموع", "Total") + " (\(fmt(top.reduce(0, +))))"]
        let pages = classes(of: quiz).map { cls in
            GradeTable.Page(name: cls.name, header: header, rows: students(in: cls).map { st in
                guard let scan = papers[st.id] else { return [number(st), .text(st.name)] + Array(repeating: .empty, count: middle.count + 1) }
                let points = Grading.perQuestion(quiz, answers: scan.answers)
                let cells: [Double]
                switch kind {
                case .total: cells = []
                case .sections: cells = sections.map { part(points, $0) }
                case .questions: cells = points
                }
                return [number(st), .text(st.name)] + (cells + [points.reduce(0, +)]).map { .number($0) }
            })
        }
        return GradeTable(title: quiz.name, subtitle: kind.title + "  ·  " + quiz.date, footer: footer, pages: pages, wide: kind == .questions, rtl: Lang.isArabic)
    }

    /// One class: every test it has papers in, oldest first, and each student's average out of 100.
    func record(_ cls: SchoolClass) -> GradeTable {
        let list = students(in: cls), ids = Set(list.map(\.id))
        let tests = db.quizzes.sorted { ($0.date, $0.code) < ($1.date, $1.code) }.map { q in
            (q, Dictionary(countedScans(q).compactMap { s in s.studentId.map { ($0, s) } }, uniquingKeysWith: { a, _ in a }))
        }.filter { !ids.isDisjoint(with: $0.1.keys) }
        let header = [tr("الرقم", "ID"), tr("اسم الطالب", "Student")]
            + tests.map { "\($0.0.name) (\(fmt(Grading.perQuestionMax($0.0).reduce(0, +))))" } + [tr("المتوسط ٪", "Average %")]
        let rows: [[XLSXCell]] = list.map { st in
            var cells: [XLSXCell] = [number(st), .text(st.name)], percents: [Double] = []
            for (q, papers) in tests {
                guard let scan = papers[st.id] else { cells.append(.empty); continue }
                let g = grade(scan, q)
                cells.append(.number(g.earned))
                percents.append(percentOf(g.earned, g.possible))
            }
            return cells + [percents.isEmpty ? .empty : .number((percents.reduce(0, +) / Double(percents.count)).rounded())]
        }
        return GradeTable(title: tr("سجل الدرجات", "Grade record"), subtitle: tr("كل الاختبارات", "All tests"), footer: footer,
                          pages: [GradeTable.Page(name: cls.name, header: header, rows: rows)], wide: tests.count > 4, rtl: Lang.isArabic)
    }

    /// Every counted paper with its marks, one page each, in the class lists' order.
    func gradedPapers(_ quiz: Quiz) -> Data {
        let order = Dictionary(classes(of: quiz).flatMap { students(in: $0) }.enumerated().map { ($1.id, $0) }, uniquingKeysWith: { a, _ in a })
        let scans = countedScans(quiz).sorted { (order[$0.studentId ?? ""] ?? .max, $0.gradalId) < (order[$1.studentId ?? ""] ?? .max, $1.gradalId) }
        return GradedPage.pdf(scans.flatMap { gradedPages($0, quiz) }, bubbleRadiusMm: bubbleRadius)
    }

    /// Writes a file to send, named for the teacher.
    func shared(_ name: String, _ ext: String, _ data: Data) throws -> SharedFile {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("share", isDirectory: true)
        try? FileManager.default.removeItem(at: folder)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let safe = String(name.filter { !"/\\:?*\"<>|".contains($0) }).trimmingCharacters(in: .whitespaces)
        let url = folder.appendingPathComponent("\(safe.isEmpty ? "Gradal" : safe).\(ext)")
        try data.write(to: url, options: .atomic)
        return SharedFile(url: url)
    }
}
