import AudioToolbox
import AVFoundation
import PhotosUI
import SwiftUI

@MainActor
final class ScannerModel: ObservableObject {
    @Published var outline: [CGPoint] = []
    @Published var status = ScannerModel.aim
    @Published var torchOn = false
    @Published var card: ResultCard?
    @Published var count = 0
    @Published var denied = false
    @Published var still: UIImage?          // a chosen picture, shown while there is no camera

    static var aim: String { tr("وجّه الكاميرا إلى الورقة كاملة. تُصحَّح وتُحفظ وحدها.", "Point the camera at the whole sheet. It is graded and saved by itself.") }
    static var next: String { tr("حُفظت. ضع الورقة التالية.", "Saved. Place the next paper.") }

    let camera: CameraController
    weak var previewLayer: AVCaptureVideoPreviewLayer?
    var onAccept: ((SheetRead, Data?) -> ResultCard?)?

    init() {
        camera = CameraController(layouts: LayoutStore.shared)
        camera.onEvent = { @Sendable [weak self] event in Task { @MainActor in self?.handle(event) } }
    }

    func start() {
        guard AVCaptureDevice.default(for: .video) != nil else { return }
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized: camera.start()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { granted in
                Task { @MainActor in if granted { self.camera.start() } else { self.denied = true } }
            }
        default: denied = true
        }
    }

    func toggleTorch() {
        torchOn.toggle()
        camera.setTorch(torchOn)
    }

    func read(_ image: UIImage, _ grids: [Int: ScanGrid]) {
        still = image
        Task.detached(priority: .userInitiated) {
            let outcome = PhotoReader.read(image, grids)
            await MainActor.run {
                switch outcome {
                case let .read(read, jpeg): self.accept(read, jpeg)
                case let .unknown(code): self.status = self.unknown(code)
                case .nothing: self.status = tr("لم أجد ورقة إجابة في الصورة. صوّر الورقة كاملة بزواياها الأربع.", "No answer sheet in this picture. Take the whole sheet with its four corners.")
                }
            }
        }
    }

    /// The codes of question papers, whose student is chosen first.
    var paperCodes = Set<Int>()

    private func unknown(_ code: Int) -> String {
        paperCodes.contains(code) ? tr("هذه ورقة أسئلة. اخرج واختر «ورقة الأسئلة» ثم الطالب.", "This is a question paper. Go back and choose “Question paper”, then the student.")
            : tr("اختبار هذه الورقة (\(code)) ليس في الجوال. زامن مع الكمبيوتر.", "This paper's test (\(code)) is not on the phone. Sync with the computer.")
    }

    private func convert(_ corners: [CGPoint], _ size: CGSize) -> [CGPoint] {
        guard let layer = previewLayer, size.width > 0, size.height > 0 else { return [] }
        return corners.map { layer.layerPointConverted(fromCaptureDevicePoint: CGPoint(x: $0.x / size.width, y: $0.y / size.height)) }
    }

    private func accept(_ read: SheetRead, _ jpeg: Data?) {
        guard let made = onAccept?(read, jpeg) else { status = self.unknown(read.quizCode); return }
        card = made
        count += 1
        status = Self.next
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        AudioServicesPlaySystemSound(1057)
    }

    private func handle(_ event: ScanEvent) {
        switch event {
        case .nothing:
            outline = []
            status = card == nil ? Self.aim : tr("ضع الورقة التالية", "Place the next paper")
        case let .blocked(code, _, corners, size):
            outline = convert(corners, size)
            status = self.unknown(code)
        case let .seen(corners, size, holding):
            outline = convert(corners, size)
            status = holding ? Self.next : tr("ثبّت الجوال…", "Hold still…")
        case let .accepted(read, jpeg, corners, size):
            outline = convert(corners, size)
            accept(read, jpeg)
        case .page, .pageDone, .otherQuiz:
            break                                    // question papers only (PaperScannerModel)
        }
    }
}

final class PreviewUIView: UIView {
    override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
    var previewLayer: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
}

struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession
    var ready: (AVCaptureVideoPreviewLayer) -> Void = { _ in }

    func makeUIView(context: Context) -> PreviewUIView {
        let view = PreviewUIView()
        view.backgroundColor = .black
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        ready(view.previewLayer)
        return view
    }

    func updateUIView(_ view: PreviewUIView, context: Context) {}
}

struct MarkerOutline: Shape {
    var points: [CGPoint]

    func path(in rect: CGRect) -> Path {
        var path = Path()
        guard points.count == 4 else { return path }
        path.addLines(points)
        path.closeSubpath()
        return path
    }
}

/// Grades any Gradal sheet: the test comes from its barcode, the student from his number.
struct ScannerView: View {
    @EnvironmentObject private var store: Store
    @Environment(\.dismiss) private var dismiss
    @StateObject private var model = ScannerModel()
    @State private var picked: PhotosPickerItem?
    @State private var review: Scan?

    var body: some View {
        ZStack {
            CameraPreview(session: model.camera.session) { model.previewLayer = $0 }
                .overlay { if let still = model.still { Image(uiImage: still).resizable().scaledToFit().padding(.vertical, 60) } }
                .overlay(MarkerOutline(points: model.outline).stroke(Color.green, lineWidth: 4))
                .environment(\.layoutDirection, .leftToRight)
                .ignoresSafeArea()
            VStack(spacing: 12) {
                HStack {
                    round("xmark", tr("إغلاق", "Close")) { dismiss() }
                    Spacer()
                    Text(papersWord(model.count)).font(.headline).padding(.horizontal, 14).padding(.vertical, 8)
                        .background(.black.opacity(0.6), in: Capsule()).opacity(model.count == 0 ? 0 : 1)
                    Spacer()
                    PhotosPicker(selection: $picked, matching: .images) {
                        Image(systemName: "photo").font(.title3.bold()).frame(width: 46, height: 46).background(.black.opacity(0.6), in: Circle())
                    }
                    .accessibilityLabel(tr("من صورة", "From a picture"))
                    round(model.torchOn ? "flashlight.on.fill" : "flashlight.off.fill", tr("الإضاءة", "Light")) { model.toggleTorch() }
                }
                .foregroundStyle(.white)
                Spacer()
                Text(model.status).font(.headline).multilineTextAlignment(.center).padding(.horizontal, 16).padding(.vertical, 10)
                    .background(.black.opacity(0.7), in: RoundedRectangle(cornerRadius: 18)).foregroundStyle(.white)
                if let card = model.card {
                    Button { review = store.scan(card.scanId) } label: { ResultCardView(card: card) }.buttonStyle(.plain)
                        .accessibilityIdentifier("result")
                }
            }
            .padding(.horizontal).padding(.top, 8).padding(.bottom, 24)
            if model.denied { denied }
        }
        .background(Color.black)
        .sheet(item: $review) { scan in NavigationStack { PaperView(scan: scan) } }
        .onChange(of: picked) { _, item in
            guard let item else { return }
            Task {
                if let data = try? await item.loadTransferable(type: Data.self), let image = UIImage(data: data) { model.read(image, store.scanGrids) }
                picked = nil
            }
        }
        .onChange(of: store.db.rev) { _, _ in model.camera.grids.set(store.scanGrids) }
        .onAppear {
            model.camera.grids.set(store.scanGrids)
            model.paperCodes = Set(store.quizzes.flatMap(\.paperSheets).map(\.code))
            model.onAccept = { [store] read, jpeg in store.addScan(read: read, jpeg: jpeg) }
            model.start()
            UIApplication.shared.isIdleTimerDisabled = true
            // `-photo <path>`: the tests read a picture where the simulator has no camera
            if let i = CommandLine.arguments.firstIndex(of: "-photo"), i + 1 < CommandLine.arguments.count,
               let image = UIImage(contentsOfFile: CommandLine.arguments[i + 1]) { model.read(image, store.scanGrids) }
        }
        .onDisappear {
            model.camera.stop()
            UIApplication.shared.isIdleTimerDisabled = false
        }
    }

    private func round(_ symbol: String, _ name: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.title3.bold()).frame(width: 46, height: 46).background(.black.opacity(0.6), in: Circle())
        }
        .accessibilityLabel(name)
    }

    private var denied: some View {
        VStack(spacing: 12) {
            Text(tr("الكاميرا غير مسموحة", "The camera is not allowed")).font(.title3.bold())
            Text(tr("اسمح لتطبيق Gradal Scan بالكاميرا من الإعدادات، ثم ارجع.", "Allow the camera for Gradal Scan in Settings, then come back.")).multilineTextAlignment(.center)
            Button(tr("فتح الإعدادات", "Open Settings")) {
                if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
            }
            .buttonStyle(.borderedProminent)
        }
        .padding(24).background(Color(.systemBackground), in: RoundedRectangle(cornerRadius: 18)).padding()
    }
}

struct ResultCardView: View {
    let card: ResultCard

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: card.known ? "checkmark.circle.fill" : "questionmark.circle.fill").font(.system(size: 34)).foregroundStyle(card.known ? Color.good : Color.warn)
            VStack(alignment: .leading, spacing: 3) {
                Text(card.name).font(.headline)
                Text(card.quizName).font(.subheadline).foregroundStyle(.secondary)
                if card.again { Text(tr("له ورقة سابقة، وتُحتسب هذه.", "He had a paper before; this one counts.")).font(.caption).foregroundStyle(Color.warn) }
            }
            Spacer()
            VStack(spacing: 2) {
                Text(card.score).font(.title3.bold())
                Text("\(card.percent)%").font(.subheadline).foregroundStyle(.secondary)
            }
            .monospacedDigit()
        }
        .padding(16).background(Color(.systemBackground).opacity(0.97), in: RoundedRectangle(cornerRadius: 18))
    }
}
