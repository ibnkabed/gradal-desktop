import XCTest

/// Gradal Scan with a real Gradal Desktop server beside it (tools/phone_check.py): link by the typed code, grade a photo of
/// a paper, correct it, enter another by hand, open the records, sync. The computer then checks what reached it.
/// Every screen is kept as a picture.
final class GradalScanUITests: XCTestCase {
    struct Case: Decodable {
        let language, code, photo, quiz, className, student, hand, fix: String
        let handTaps: [String]
        let right: Int
        let long: Long

        struct Long: Decodable {
            let quiz, quizId, student: String
            let photos: [String]
            let right: Int
        }
    }

    private let app = XCUIApplication()
    private var step = 0

    override func setUp() { continueAfterFailure = false }

    private func shot(_ name: String) {
        Thread.sleep(forTimeInterval: 0.7)
        step += 1
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = String(format: "%02d-%@", step, name)
        a.lifetime = .keepAlways
        add(a)
    }

    @discardableResult
    private func wait(_ e: XCUIElement, _ seconds: TimeInterval = 20, _ line: UInt = #line) -> XCUIElement {
        if !e.waitForExistence(timeout: seconds) {
            shot("missing")
            let seen = app.staticTexts.allElementsBoundByIndex.map(\.label).joined(separator: " | ")
            XCTFail("missing: \(e); on the screen: \(seen)", line: line)
        }
        return e
    }

    private func reach(_ e: XCUIElement, _ line: UInt = #line) -> XCUIElement {
        for _ in 0..<12 where !(e.exists && e.isHittable) { app.swipeUp(velocity: .slow) }
        return wait(e, 3, line)
    }

    private func tab(_ i: Int) { wait(app.tabBars.buttons.element(boundBy: i)).tap() }
    private func text(_ s: String) -> XCUIElement { app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", s)).firstMatch }
    private func button(_ s: String) -> XCUIElement { app.buttons.matching(NSPredicate(format: "label CONTAINS %@", s)).firstMatch }

    private func typeCode(_ c: Case) {
        wait(app.buttons["typeCode"]).tap()
        let field = wait(app.alerts.textFields.firstMatch)
        field.tap()
        _ = app.keyboards.firstMatch.waitForExistence(timeout: 20)
        field.typeText(c.code)
        app.alerts.buttons[c.language == "ar" ? "ربط" : "Link"].tap()
    }

    /// Links fifteen times in a row, each from a fresh start: linking must never depend on luck.
    func testLinkingAgain() throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["GRADAL_CASE"], "TEST_RUNNER_GRADAL_CASE")
        let c = try JSONDecoder().decode(Case.self, from: Data(contentsOf: URL(fileURLWithPath: path)))
        var lost: [String] = []
        for i in 1...15 {
            app.launchArguments = ["-reset", "-language", c.language, "-AppleLanguages", "(\(c.language))"]
            app.launch()
            tab(2)
            typeCode(c)
            let start = Date.now
            if !app.buttons["sync"].waitForExistence(timeout: 60) {
                shot("lost\(i)")
                lost.append("\(i) at \(start): " + app.staticTexts.allElementsBoundByIndex.map(\.label).joined(separator: " | "))
            }
            app.terminate()
        }
        XCTAssert(lost.isEmpty, "not linked: \(lost)")
    }

    func testWholeDay() throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["GRADAL_CASE"], "TEST_RUNNER_GRADAL_CASE")
        let c = try JSONDecoder().decode(Case.self, from: Data(contentsOf: URL(fileURLWithPath: path)))
        let ar = c.language == "ar"
        app.launchArguments = ["-reset", "-language", c.language, "-photo", c.photo, "-pages", c.long.photos.joined(separator: ","), "-AppleLanguages", "(\(c.language))"]
        app.launch()
        shot("start")

        // link with the computer
        tab(2)
        shot("link")
        typeCode(c)
        wait(app.buttons["sync"], 60)
        shot("linked")

        // grade a paper
        tab(0)
        wait(text(c.quiz))
        shot("tests")
        wait(app.buttons["scan"]).tap()
        wait(app.buttons["waySheet"])
        shot("which-paper")
        app.buttons["waySheet"].tap()
        let result = wait(app.buttons["result"], 40)
        XCTAssertTrue(result.label.contains(c.student), result.label)
        shot("graded")

        // the paper with its marks: the double mark is corrected by the teacher
        result.tap()
        let grade = wait(app.staticTexts["grade"])
        XCTAssertTrue(grade.label.contains("\(c.right)"), grade.label)
        shot("paper")
        reach(app.buttons[c.fix]).tap()
        shot("answers")
        app.buttons[ar ? "حفظ" : "Save"].tap()
        wait(app.buttons[ar ? "إغلاق" : "Close"].firstMatch).tap()

        // a question paper: the test, the student, then its pages
        wait(app.buttons["scan"]).tap()
        wait(app.buttons["wayPaper"]).tap()
        let long = wait(app.buttons["test-\(c.long.quizId)"])
        Thread.sleep(forTimeInterval: 1)
        shot("which-test")
        long.tap()
        let pupil = button(c.long.student)
        wait(pupil)
        shot("whose-paper")
        reach(pupil).tap()
        let mark = wait(app.staticTexts["paperMark"], 60)
        XCTAssertTrue(mark.label.contains("\(c.long.right) / "), mark.label)
        shot("question-paper")
        app.buttons["review"].tap()
        let reviewed = wait(app.staticTexts["grade"])
        XCTAssertTrue(reviewed.label.contains("\(c.long.right) / "), reviewed.label)
        Thread.sleep(forTimeInterval: 1.5)
        shot("question-paper-marks")
        app.navigationBars.buttons[ar ? "إغلاق" : "Close"].firstMatch.tap()
        wait(app.buttons["closePick"])
        shot("whose-next")
        app.buttons["closePick"].tap()

        // the test: a paper entered by hand
        wait(text(c.quiz)).tap()
        wait(app.buttons["record"])
        shot("test")
        reach(button(c.hand)).tap()
        for tap in c.handTaps { reach(app.buttons[tap]).tap() }
        shot("byhand")
        app.buttons[ar ? "حفظ" : "Save"].tap()

        // the grade record
        let record = app.buttons["record"]
        _ = record.waitForExistence(timeout: 3)
        for _ in 0..<8 where !(record.exists && record.isHittable) { app.swipeDown() }
        record.tap()
        wait(app.buttons["sendPDF"])
        shot("record")
        app.segmentedControls.buttons.element(boundBy: app.segmentedControls.buttons.count - 1).tap()
        shot("record-questions")
        app.buttons["sendPDF"].tap()
        wait(app.otherElements["ActivityListView"], 25)
        Thread.sleep(forTimeInterval: 6)
        shot("send")
        app.terminate()

        // everything is still there after the app is opened again
        app.launchArguments = ["-language", c.language, "-AppleLanguages", "(\(c.language))"]
        app.launch()
        tab(1)
        wait(text(c.className))
        shot("students")
        button(c.student).tap()
        wait(text(c.quiz))
        shot("student")
        app.navigationBars.buttons.element(boundBy: 0).tap()
        wait(button(ar ? "سجل درجات الفصل" : "class's grade record")).tap()
        wait(app.buttons["sendPDF"])
        shot("class-record")
        app.navigationBars.buttons.element(boundBy: 0).tap()

        tab(2)
        wait(app.buttons["sync"]).tap()
        wait(text(ar ? "لا شيء" : "Nothing"), 40)
        shot("synced")
        let support = app.descendants(matching: .any).matching(NSPredicate(format: "label == %@", ar ? "الدعم الفني" : "Support")).firstMatch
        for _ in 0..<6 where !support.exists { app.swipeUp() }
        XCTAssertTrue(support.exists, "the support row")
        shot("support")
    }
}
