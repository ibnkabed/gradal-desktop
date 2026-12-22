import SwiftUI

@main
struct GradalScanApp: App {
    @StateObject private var store = Store()
    @AppStorage(Lang.key) private var language = ""
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(store)
                .environment(\.layoutDirection, Lang.isArabic ? .rightToLeft : .leftToRight)
                .environment(\.locale, Locale(identifier: Lang.isArabic ? "ar@numbers=latn" : "en"))
                .id(language)
                .onChange(of: phase) { _, now in
                    if now == .active { store.syncSoon(after: 0.3) }
                }
        }
    }
}

/// Three tabs: the tests, the students, the computer.
struct RootView: View {
    @EnvironmentObject private var store: Store
    @SceneStorage("tab") private var tab = 0

    var body: some View {
        TabView(selection: $tab) {
            TestsView(openComputer: { tab = 2 })
                .tabItem { Label(tr("الاختبارات", "Tests"), systemImage: "checklist") }.tag(0)
            StudentsView()
                .tabItem { Label(tr("الطلاب", "Students"), systemImage: "person.3") }.tag(1)
            ComputerView()
                .tabItem { Label(tr("الكمبيوتر", "Computer"), systemImage: "desktopcomputer") }.tag(2)
                .badge(store.waiting)
        }
        .onOpenURL { url in
            store.offeredLink = url.absoluteString
            tab = 2
        }
    }
}
