import SwiftUI
import UIKit

/// Gradal's own colours: flat, light and dark. The accent is in the asset catalogue.
extension Color {
    private static func pair(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(UIColor { traits in
            let v = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat(v >> 16 & 255) / 255, green: CGFloat(v >> 8 & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1)
        })
    }

    static let page = pair(0xF3F5F4, 0x0C1210)
    static let card = pair(0xFFFFFF, 0x17201D)
    static let accentSoft = pair(0xE0F2EA, 0x143528)
    static let accentInk = pair(0x0D6446, 0x7FDCB8)
    static let good = pair(0x14875F, 0x7FDCB8)
    static let bad = pair(0xC8372D, 0xFF8A80)
    static let warn = pair(0x9A6206, 0xF2C063)
}

extension View {
    /// A list on Gradal's page colour.
    func flat() -> some View { scrollContentBackground(.hidden).background(Color.page) }
}
