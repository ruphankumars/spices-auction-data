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
/// The page turned a quarter (or half) so that its text runs left to right.
func turnedBy(_ img: CGImage, _ quarters: Int) -> CGImage {
    let q = ((quarters % 4) + 4) % 4
    if q == 0 { return img }
    let i = CIImage(cgImage: img).oriented(q == 1 ? .right : q == 2 ? .down : .left)   // clockwise quarters
    return ci.createCGImage(i, from: i.extent) ?? img
}
func read(_ img: CGImage) throws -> [VNRecognizedTextObservation] {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate; req.usesLanguageCorrection = false; req.recognitionLanguages = ["en-US"]; req.minimumTextHeight = 0
    try VNImageRequestHandler(cgImage: img, options: [:]).perform([req])
    return req.results ?? []
}
/// How many clockwise quarters bring the text upright: the way most letters of the page run.
func quartersNeeded(_ obs: [VNRecognizedTextObservation], _ W: CGFloat, _ H: CGFloat) -> Int {
    var votes = [0, 0, 0, 0]
    for o in obs {
        guard let t = o.topCandidates(1).first?.string, t.count >= 4 else { continue }
        let dx = (o.topRight.x - o.topLeft.x) * W, dy = (o.topRight.y - o.topLeft.y) * H   // y grows upward
        votes[abs(dx) >= abs(dy) ? (dx >= 0 ? 0 : 2) : (dy > 0 ? 1 : 3)] += t.count
    }
    return votes.firstIndex(of: votes.max()!)!
}
// Vision mixes in letters of other alphabets that look the same.
let alike: [Character: Character] = ["\u{410}":"A","\u{412}":"B","\u{415}":"E","\u{41A}":"K","\u{41C}":"M","\u{41D}":"H","\u{41E}":"O","\u{420}":"P","\u{421}":"C","\u{422}":"T","\u{423}":"Y","\u{425}":"X","\u{418}":"N","\u{416}":"W","\u{417}":"3","\u{430}":"a","\u{435}":"e","\u{43E}":"o","\u{440}":"p","\u{441}":"c","\u{443}":"y","\u{445}":"x","\u{391}":"A","\u{392}":"B","\u{395}":"E","\u{397}":"H","\u{399}":"I","\u{39A}":"K","\u{39C}":"M","\u{39D}":"N","\u{39F}":"O","\u{3A1}":"P","\u{3A4}":"T","\u{3A5}":"Y","\u{3A7}":"X"]
var turn: [Int: Int] = [:]   // page -> quarters, found on its first reading
func lines(_ first: CGImage, page: Int) throws -> [String] {
    var img = turnedBy(first, turn[page] ?? 0)
    var obs = try read(img)
    if turn[page] == nil {
        let q = quartersNeeded(obs, CGFloat(img.width), CGFloat(img.height))
        turn[page] = q
        if q != 0 { img = turnedBy(first, q); obs = try read(img) }
    }
    let H = CGFloat(img.height), W = CGFloat(img.width)
    var items = obs.compactMap { o -> (y: CGFloat, x: CGFloat, h: CGFloat, t: String)? in
        guard let raw = o.topCandidates(1).first?.string else { return nil }
        let t = String(raw.map { alike[$0] ?? $0 })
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
        for m in modes where m == "png" {   // the upright page as a picture, for the other readers
            guard let img = render(p, dpi: 300) else { continue }
            let up = turnedBy(img, quartersNeeded((try? read(img)) ?? [], CGFloat(img.width), CGFloat(img.height)))
            try? ci.writePNGRepresentation(of: CIImage(cgImage: up), to: URL(fileURLWithPath: "\(out)/png/\(stem)/p-\(n).png"), format: .L8, colorSpace: CGColorSpaceCreateDeviceGray())
        }
        for m in modes where m != "png" {
            let dpi: CGFloat = m == "b" ? 400 : m == "d" ? 220 : 300
            guard let img = cache[dpi] ?? render(p, dpi: dpi) else { continue }
            cache[dpi] = img
            let t = (try? lines(filtered(img, m), page: n)) ?? []
            try? (t.joined(separator: "\n") + "\n").write(toFile: "\(out)/\(m)/\(stem)/p-\(n).txt", atomically: true, encoding: .utf8)
        }
    }
}
print(stem, doc.numberOfPages, "pages")
