import SwiftUI

/// The computer this phone works for: linking, sync, and the app's own two settings.
struct ComputerView: View {
    @EnvironmentObject private var store: Store
    @AppStorage(Lang.key) private var language = ""
    @State private var scanning = false
    @State private var typing = false
    @State private var code = ""
    @State private var linking = false
    @State private var error = ""
    @State private var unlinking = false

    var body: some View {
        NavigationStack {
            List {
                if let computer = store.db.computer { linked(computer) } else { steps }
                Section {
                    Picker(tr("اللغة", "Language"), selection: $language) {
                        Text(tr("لغة الجوال", "Phone language")).tag("")
                        Text("العربية").tag("ar")
                        Text("English").tag("en")
                    }
                    if let url = URL(string: "https://school-desktop.pages.dev") { Link(tr("موقع Gradal", "Gradal website"), destination: url) }
                    Link(destination: Support.url) { Label(tr("الدعم الفني", "Support"), systemImage: "text.bubble") }
                } footer: {
                    Text("Gradal Scan \(Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "") · Copyright (c) 2026 IbnKabed")
                }
            }
            .flat()
            .navigationTitle(tr("الكمبيوتر", "Computer"))
        }
        .sheet(isPresented: $scanning) {
            QRScanner { text in scanning = false; link(text) }.ignoresSafeArea()
                .overlay(alignment: .bottom) {
                    Text(tr("وجّه الكاميرا إلى المربع الظاهر في شاشة الكمبيوتر", "Point the camera at the square on the computer's screen"))
                        .font(.headline).foregroundStyle(.white).multilineTextAlignment(.center).padding().background(.black.opacity(0.7), in: RoundedRectangle(cornerRadius: 16)).padding(30)
                }
        }
        .alert(tr("رمز الربط", "Link code"), isPresented: $typing) {
            TextField("XXXX-XXXX-XXXX-XXXX", text: $code).textInputAutocapitalization(.characters).autocorrectionDisabled()
            Button(tr("ربط", "Link")) { link(code) }
            Button(tr("إلغاء", "Cancel"), role: .cancel) {}
        } message: { Text(tr("اكتب الحروف الظاهرة تحت المربع في الكمبيوتر.", "Type the letters shown under the square on the computer.")) }
        .alert(tr("الربط بهذا الكمبيوتر؟", "Link with this computer?"), isPresented: Binding(get: { store.offeredLink != nil }, set: { if !$0 { store.offeredLink = nil } })) {
            Button(tr("ربط", "Link")) { if let text = store.offeredLink { link(text) } }
            Button(tr("إلغاء", "Cancel"), role: .cancel) {}
        } message: { Text(tr("وافق فقط إن كنت مسحت الرمز من شاشة كمبيوترك الآن.", "Accept only if you have just scanned the code on your own computer's screen.")) }
    }

    private func link(_ text: String) {
        error = ""
        linking = true
        Task {
            do { try await store.link(text); code = "" } catch { self.error = (error as? LocalizedError)?.errorDescription ?? error.localizedDescription }
            linking = false
        }
    }

    private var steps: some View {
        Group {
            Section {
                Label(tr("افتح Gradal Desktop على Windows أو Mac.", "Open Gradal Desktop on Windows or Mac."), systemImage: "1.circle.fill")
                Label(tr("اضغط «الجوال» ثم «ربط الجوال».", "Choose “Phone”, then “Link a phone”."), systemImage: "2.circle.fill")
                Label(tr("امسح المربع الظاهر بهذا الجوال.", "Scan the square it shows with this phone."), systemImage: "3.circle.fill")
            } header: { Text(tr("ربط الكمبيوتر", "Link the computer")) }
            footer: { Text(tr("الجوال والكمبيوتر على شبكة Wi-Fi نفسها. لا تمر الدرجات بأي خادم، وكل ما بينهما مشفّر.", "Both on the same Wi-Fi. Grades pass through no server, and everything between the two is encrypted.")) }
            Section {
                Button { scanning = true } label: { Label(tr("مسح الرمز", "Scan the code"), systemImage: "qrcode.viewfinder").font(.headline) }
                Button { typing = true } label: { Label(tr("كتابة الرمز", "Type the code"), systemImage: "keyboard") }.accessibilityIdentifier("typeCode")
                if linking { HStack { ProgressView(); Text(tr("يربط الآن…", "Linking…")) } }
                if !error.isEmpty { Text(error).foregroundStyle(Color.bad) }
            }
            .disabled(linking)
        }
    }

    private func linked(_ computer: Computer) -> some View {
        Group {
            Section {
                Label { VStack(alignment: .leading) { Text(computer.name).font(.headline); Text(tr("مرتبط", "Linked")).font(.subheadline).foregroundStyle(Color.good) } }
                    icon: { Image(systemName: "desktopcomputer") }
                LabeledContent(tr("آخر مزامنة", "Last sync"), value: Stamp.shown(computer.lastSync))
                LabeledContent(tr("بانتظار الإرسال", "Waiting to be sent"), value: store.waiting == 0 ? tr("لا شيء", "Nothing") : papersWord(store.waiting)).accessibilityIdentifier("waiting")
                if !store.syncError.isEmpty { Text(store.syncError).font(.subheadline).foregroundStyle(Color.warn) }
            } footer: { Text(tr("تتزامن الدرجات وحدها كلما كان الجهازان على الشبكة نفسها وGradal Desktop يعمل.", "Grades sync by themselves whenever both are on the same network and Gradal Desktop is running.")) }
            Section {
                Button { Task { await store.sync() } } label: {
                    HStack { Label(tr("مزامنة الآن", "Sync now"), systemImage: "arrow.triangle.2.circlepath").font(.headline); if store.syncing { Spacer(); ProgressView() } }
                }
                .disabled(store.syncing).accessibilityIdentifier("sync")
                Button(tr("إلغاء الربط", "Unlink"), role: .destructive) { unlinking = true }
                    .confirmationDialog(store.waiting > 0
                                        ? tr("في الجوال \(papersWord(store.waiting)) لم تصل إلى الكمبيوتر، وستُحذف. زامن أولًا.", "\(papersWord(store.waiting)) on this phone never reached the computer and will be deleted. Sync first.")
                                        : tr("تُحذف الاختبارات والدرجات من هذا الجوال، وتبقى في الكمبيوتر.", "Tests and grades are removed from this phone and stay on the computer."),
                                        isPresented: $unlinking, titleVisibility: .visible) {
                        Button(tr("إلغاء الربط", "Unlink"), role: .destructive) { store.unlink() }
                    }
            }
        }
    }
}
