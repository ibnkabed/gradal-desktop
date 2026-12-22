import SwiftUI

/// Every word of the app in Arabic and English. The teacher can choose; otherwise the phone's language decides.
enum Lang {
    static let key = "language"

    static var current: String {
        let chosen = UserDefaults.standard.string(forKey: key) ?? ""
        if chosen == "ar" || chosen == "en" { return chosen }
        return (Locale.preferredLanguages.first ?? "en").hasPrefix("ar") ? "ar" : "en"
    }

    static var isArabic: Bool { current == "ar" }
}

func tr(_ ar: String, _ en: String) -> String { Lang.isArabic ? ar : en }

/// Counted nouns: Arabic has four forms (1, 2, 3–10, the rest), English two.
func counted(_ n: Int, _ ar: (String, String, String, String), _ en: (String, String)) -> String {
    guard Lang.isArabic else { return "\(n) \(n == 1 ? en.0 : en.1)" }
    if n == 1 { return ar.0 }
    if n == 2 { return ar.1 }
    return (3...10).contains(n % 100) ? "\(n) \(ar.2)" : "\(n) \(ar.3)"
}

func papersWord(_ n: Int) -> String { counted(n, ("ورقة واحدة", "ورقتان", "أوراق", "ورقة"), ("paper", "papers")) }
func studentsWord(_ n: Int) -> String { counted(n, ("طالب واحد", "طالبان", "طلاب", "طالبًا"), ("student", "students")) }
func questionsWord(_ n: Int) -> String { counted(n, ("سؤال واحد", "سؤالان", "أسئلة", "سؤالًا"), ("question", "questions")) }

/// A number and its total in reading order whatever the direction: ‎8 / 10‎
func ratio(_ a: String, _ b: String) -> String { "\u{2066}\(a) / \(b)\u{2069}" }
