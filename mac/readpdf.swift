// Reads report PDFs with the Mac's own text recognition (Vision, on the Neural Engine) and writes one text file a page,
// lines rebuilt from the boxes, as scripts/rapid_ocr.py does. Several renderings make independent mistakes; the
// checksum decoder (extract/build_db.py) merges them.
//   readpdf <pdf> <out dir> <rendering> ...   -> <out dir>/<rendering>/<stem>/p-N.txt
// renderings: a = 300 dpi, b = 400 dpi, c = 300 dpi dark and sharp, d = 220 dpi, e = 300 dpi light
import Foundation
import Vision
import PDFKit
import CoreImage

let args = CommandLine.arguments, pdfURL = URL(fileURLWithPath: args[1]), out = args[2], modes = Array(args[3...])
guard let doc = CGPDFDocument(pdfURL as CFURL) else { print("cannot open"); exit(2) }
let stem = pdfURL.deletingPathExtension().lastPathComponent
let ci = CIContext(options: [.cacheIntermediates: false])

func render(_ page: CGPDFPage, dpi: CGFloat) -> CGImage? {
    let box = page.getBoxRect(.cropBox), rot = ((page.rotationAngle % 360) + 360) % 360, turned = rot % 180 != 0
    var k = dpi / 72
    let longest = max(box.width, box.height) * k
    if longest > 8000 { k *= 8000 / longest }
    let w = Int((turned ? box.height : box.width) * k), h = Int((turned ? box.width : box.height) * k)
    guard let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return nil }
    c.setFillColor(gray: 1, alpha: 1); c.fill(CGRect(x: 0, y: 0, width: w, height: h)); c.interpolationQuality = .high
    c.scaleBy(x: k, y: k)
    // the page's own turn, then its box to the origin
    switch rot {
    case 90: c.translateBy(x: 0, y: box.width); c.rotate(by: -.pi / 2)
    case 180: c.translateBy(x: box.width, y: box.height); c.rotate(by: .pi)
    case 270: c.translateBy(x: box.height, y: 0); c.rotate(by: .pi / 2)
    default: break
    }
    c.translateBy(x: -box.minX, y: -box.minY)
    c.drawPDFPage(page)
    return c.makeImage()
}
func filtered(_ img: CGImage, _ mode: String) -> CGImage {
    var i = CIImage(cgImage: img)
    if mode == "c" { i = i.applyingFilter("CIColorControls", parameters: [kCIInputContrastKey: 1.6, kCIInputBrightnessKey: -0.08]).applyingFilter("CIUnsharpMask", parameters: [kCIInputRadiusKey: 2.0, kCIInputIntensityKey: 0.9]) }
    else if mode == "e" { i = i.applyingFilter("CIGaussianBlur", parameters: [kCIInputRadiusKey: 0.8]).applyingFilter("CIColorControls", parameters: [kCIInputContrastKey: 1.3, kCIInputBrightnessKey: 0.05]) }
    else { return img }
    return ci.createCGImage(i, from: CGRect(x: 0, y: 0, width: img.width, height: img.height)) ?? img
}
func lines(_ img: CGImage) throws -> [String] {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate; req.usesLanguageCorrection = false; req.recognitionLanguages = ["en-US"]; req.minimumTextHeight = 0
    try VNImageRequestHandler(cgImage: img, options: [:]).perform([req])
    let H = CGFloat(img.height), W = CGFloat(img.width)
    var items = (req.results ?? []).compactMap { o -> (y: CGFloat, x: CGFloat, h: CGFloat, t: String)? in
        guard let t = o.topCandidates(1).first?.string else { return nil }
        // a line that leans: its height at the left edge
        return ((1 - (o.topLeft.y + o.bottomLeft.y) / 2) * H, o.topLeft.x * W, (o.topLeft.y - o.bottomLeft.y) * H, t)
    }
    items.sort { $0.y < $1.y }
    var all: [[(CGFloat, String)]] = [], cur: [(CGFloat, String)] = [], cy: CGFloat = -1e9
    for i in items {
        if cur.isEmpty || abs(i.y - cy) <= max(6, 0.55 * i.h) { cur.append((i.x, i.t)); cy = cur.count == 1 ? i.y : (cy * CGFloat(cur.count - 1) + i.y) / CGFloat(cur.count) }
        else { all.append(cur); cur = [(i.x, i.t)]; cy = i.y }
    }
    if !cur.isEmpty { all.append(cur) }
    return all.map { $0.sorted { $0.0 < $1.0 }.map { $0.1 }.joined(separator: "   ") }
}
for m in modes { try? FileManager.default.createDirectory(atPath: "\(out)/\(m)/\(stem)", withIntermediateDirectories: true) }
for n in 1...max(1, doc.numberOfPages) {
    autoreleasepool {
        guard let p = doc.page(at: n) else { return }
        var cache: [CGFloat: CGImage] = [:]
        for m in modes {
            let dpi: CGFloat = m == "b" ? 400 : m == "d" ? 220 : 300
            guard let img = cache[dpi] ?? render(p, dpi: dpi) else { continue }
            cache[dpi] = img
            let t = (try? lines(filtered(img, m))) ?? []
            try? (t.joined(separator: "\n") + "\n").write(toFile: "\(out)/\(m)/\(stem)/p-\(n).txt", atomically: true, encoding: .utf8)
        }
    }
}
print(stem, doc.numberOfPages, "pages")
