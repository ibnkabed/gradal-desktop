import UIKit

/// Reads a sheet from a picture the teacher already took, with the same reader as the camera.
enum PhotoReader {
    static func gray(_ image: UIImage, longSide: CGFloat = 3000) -> GrayImage? {
        let scale = min(1, longSide / max(image.size.width * image.scale, image.size.height * image.scale))
        let size = CGSize(width: (image.size.width * image.scale * scale).rounded(), height: (image.size.height * image.scale * scale).rounded())
        let w = Int(size.width), h = Int(size.height)
        guard w > 200, h > 200 else { return nil }
        var pixels = [UInt8](repeating: 255, count: w * h)
        let drawn = pixels.withUnsafeMutableBytes { raw -> Bool in
            guard let ctx = CGContext(data: raw.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                                      space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
            ctx.translateBy(x: 0, y: CGFloat(h))
            ctx.scaleBy(x: 1, y: -1)
            UIGraphicsPushContext(ctx)
            image.draw(in: CGRect(origin: .zero, size: size))       // turned upright by UIImage
            UIGraphicsPopContext()
            return true
        }
        return drawn ? GrayImage(width: w, height: h, pixels: pixels) : nil
    }

    /// One page of a question paper: its questions' marks and its review copy; nil when it is no page of `target`.
    static func page(_ image: UIImage, _ target: PaperTarget) -> (SheetRead, GrayImage)? {
        guard let layouts = PaperLayoutStore.shared, let gray = gray(image), let found = SheetReader.locate(gray, layouts),
              let pages = target.layouts[found.code], found.version < pages.count else { return nil }
        let rows = pages[found.version]
        return (SheetReader.readBubbles(gray, layouts, found, questionCount: rows.count, questionBubbles: rows),
                ReviewImage.warp(gray, found.h, widthMm: layouts.page.widthMm, heightMm: layouts.page.heightMm))
    }

    enum Outcome { case read(SheetRead, Data?), unknown(Int), nothing }

    static func read(_ image: UIImage, _ grids: [Int: ScanGrid]) -> Outcome {
        guard let layouts = LayoutStore.shared, let gray = gray(image), let found = SheetReader.locate(gray, layouts) else { return .nothing }
        guard let grid = grids[found.code], let bubbles = grid.bubbles else { return .unknown(found.code) }
        let read = SheetReader.readBubbles(gray, layouts, found, questionCount: grid.questionCount, questionBubbles: bubbles)
        let page = ReviewImage.warp(gray, found.h, widthMm: layouts.page.widthMm, heightMm: layouts.page.heightMm)
        return .read(read, GrayJPEG.encode(page))
    }
}
