import PDFKit
import SwiftUI

/// The grade record as it will be printed, and the phone's own ways to send, save and print it.
struct RecordView: View {
    @EnvironmentObject private var store: Store
    let name: String
    let kinds: [RecordKind]                    // empty: a class's record, which has one kind
    let table: (RecordKind) -> GradeTable
    var papers: (() -> Data)?
    @State private var kind = RecordKind.total
    @State private var pdf = Data()
    @State private var file: SharedFile?

    private var fileName: String { "\(name) - \(tr("سجل الدرجات", "Grade record"))" + (kinds.isEmpty ? "" : " - \(kind.title)") }

    var body: some View {
        VStack(spacing: 0) {
            if !kinds.isEmpty {
                Picker("", selection: $kind) { ForEach(kinds) { Text($0.title).tag($0) } }.pickerStyle(.segmented).padding()
            }
            PDFPreview(data: pdf).accessibilityIdentifier("preview")
            HStack(spacing: 10) {
                action(tr("إرسال PDF", "Send PDF"), "square.and.arrow.up", "sendPDF") { share(fileName, "pdf", pdf) }
                action("Excel", "tablecells", "sendExcel") { share(fileName, "xlsx", table(kind).workbook()) }
                action(tr("طباعة", "Print"), "printer", "print") { Printing.print(pdf, title: name) }
            }
            .padding()
        }
        .navigationTitle(tr("سجل الدرجات", "Grade record")).navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if let papers {
                Menu {
                    Button { share("\(name) - \(tr("الأوراق المصححة", "Graded papers"))", "pdf", papers()) } label: {
                        Label(tr("إرسال الأوراق المصححة PDF", "Send the graded papers as PDF"), systemImage: "doc.richtext")
                    }
                } label: { Image(systemName: "ellipsis.circle") }
            }
        }
        .onAppear(perform: draw)
        .onChange(of: kind) { _, _ in draw() }
        .onChange(of: store.db.rev) { _, _ in draw() }
        .sheet(item: $file) { ShareSheet(items: [$0.url]).presentationDetents([.medium, .large]) }
    }

    private func draw() { pdf = table(kind).pdf() }

    private func share(_ name: String, _ ext: String, _ data: Data) { file = try? store.shared(name, ext, data) }

    private func action(_ title: String, _ symbol: String, _ id: String, _ run: @escaping () -> Void) -> some View {
        Button(action: run) {
            VStack(spacing: 5) {
                Image(systemName: symbol).font(.title3)
                Text(title).font(.subheadline.bold()).lineLimit(1).minimumScaleFactor(0.7)
            }
            .frame(maxWidth: .infinity).padding(.vertical, 4)
        }
        .buttonStyle(.bordered).buttonBorderShape(.roundedRectangle(radius: 14)).accessibilityIdentifier(id)
    }
}

struct PDFPreview: UIViewRepresentable {
    let data: Data

    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        view.autoScales = true
        view.backgroundColor = .secondarySystemBackground
        return view
    }

    func updateUIView(_ view: PDFView, context: Context) {
        guard view.document?.dataRepresentation()?.count != data.count || context.coordinator.shown != data else { return }
        context.coordinator.shown = data
        view.document = PDFDocument(data: data)
        view.autoScales = true
    }

    final class Coordinator { var shown = Data() }
    func makeCoordinator() -> Coordinator { Coordinator() }
}

/// The system's print dialog, always on A4.
final class Printing: NSObject, UIPrintInteractionControllerDelegate {
    private static let paper = Printing()

    static func print(_ data: Data, title: String) {
        let info = UIPrintInfo(dictionary: nil)
        info.outputType = .general
        info.jobName = title
        let controller = UIPrintInteractionController.shared
        controller.printInfo = info
        controller.delegate = paper
        controller.printingItem = data
        controller.present(animated: true)
    }

    func printInteractionController(_ controller: UIPrintInteractionController, choosePaper list: [UIPrintPaper]) -> UIPrintPaper {
        UIPrintPaper.bestPaper(forPageSize: CGSize(width: 595.276, height: 841.89), withPapersFrom: list)
    }
}
