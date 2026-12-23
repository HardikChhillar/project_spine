// Turns one page of a PDF, or a picture, into a PNG and reads the text on it, using only macOS itself
// (PDFKit and Vision). Nothing is sent anywhere. File on stdin, page number as the argument, JSON on stdout.
// Build: swiftc -O read_plan.swift -o spine-read
import AppKit
import CoreGraphics
import Foundation
import ImageIO
import PDFKit
import Vision

func fail(_ why: String) -> Never { fputs(why + "\n", stderr); exit(2) }
let longest = 2400.0
let data = FileHandle.standardInput.readDataToEndOfFile()
let page = CommandLine.arguments.count > 1 ? Int(CommandLine.arguments[1]) ?? 1 : 1

func canvas(_ w: Int, _ h: Int) -> CGContext {
    guard let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                            space: CGColorSpace(name: CGColorSpace.sRGB)!,
                            bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { fail("no memory") }
    c.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    c.fill(CGRect(x: 0, y: 0, width: w, height: h))
    c.interpolationQuality = .high
    return c
}

var image: CGImage
if data.starts(with: Array("%PDF-".utf8)) {
    guard let doc = PDFDocument(data: data), let p = doc.page(at: page - 1) else { fail("no such page") }
    let box = p.bounds(for: .cropBox)
    let turned = abs(p.rotation) % 180 == 90
    let w = Double(turned ? box.height : box.width), h = Double(turned ? box.width : box.height)
    guard w > 1, h > 1 else { fail("empty page") }
    let k = longest / max(w, h)
    let c = canvas(Int((w * k).rounded()), Int((h * k).rounded()))
    c.scaleBy(x: CGFloat(k), y: CGFloat(k))
    p.draw(with: .cropBox, to: c)
    guard let made = c.makeImage() else { fail("no picture") }
    image = made
} else {
    guard let src = CGImageSourceCreateWithData(data as CFData, nil),
          let made = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("not a picture") }
    image = made
}
let W = image.width, H = image.height
var found: [[String: Any]] = []

func words(_ img: CGImage, _ put: (CGRect) -> CGRect) throws {
    let ask = VNRecognizeTextRequest()
    ask.recognitionLevel = .accurate
    ask.usesLanguageCorrection = false
    ask.minimumTextHeight = 0
    try VNImageRequestHandler(cgImage: img, options: [:]).perform([ask])
    let w = Double(img.width), h = Double(img.height)
    for r in ask.results ?? [] {
        guard let best = r.topCandidates(1).first else { continue }
        let b = r.boundingBox  // pixels from the top left of `img`
        let px = put(CGRect(x: b.minX * w, y: (1 - b.maxY) * h, width: b.width * w, height: b.height * h))
        found.append(["text": best.string, "confidence": Double(best.confidence),
                      "box": [Double(px.minX), Double(px.minY), Double(px.maxX), Double(px.maxY)]])
    }
}

/// The picture turned a quarter clockwise, for text up the page that the first pass missed.
func turned(_ img: CGImage) -> CGImage {
    let c = canvas(img.height, img.width)
    c.translateBy(x: 0, y: CGFloat(img.width))
    c.rotate(by: -.pi / 2)
    c.draw(img, in: CGRect(x: 0, y: 0, width: img.width, height: img.height))
    guard let out = c.makeImage() else { fail("no memory") }
    return out
}

func tiles(_ w: Int, _ h: Int) -> [CGRect] {
    var out = [CGRect(x: 0, y: 0, width: w, height: h)]
    for gy in 0..<2 { for gx in 0..<2 {
        out.append(CGRect(x: Double(gx) * 0.45 * Double(w), y: Double(gy) * 0.45 * Double(h),
                          width: 0.55 * Double(w), height: 0.55 * Double(h)).integral)
    } }
    return out
}

do {
    for t in tiles(W, H) {
        if let part = image.cropping(to: t) { try words(part, { $0.offsetBy(dx: t.minX, dy: t.minY) }) }
    }
    let side = turned(image)
    for t in tiles(side.width, side.height) {
        guard let part = side.cropping(to: t) else { continue }
        try words(part, { r in
            let q = r.offsetBy(dx: t.minX, dy: t.minY)  // turned x is H - y, turned y is x
            return CGRect(x: q.minY, y: CGFloat(H) - q.maxX, width: q.height, height: q.width)
        })
    }
    guard let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) else { fail("no PNG") }
    let out = try JSONSerialization.data(withJSONObject: ["width": W, "height": H, "found": found,
                                                          "png": png.base64EncodedString()])
    FileHandle.standardOutput.write(out)
} catch { fail("reading failed: \(error)") }
