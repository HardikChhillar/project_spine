// Looks at one site photo with Apple's Vision framework. It runs on this Mac; nothing is sent anywhere.
// Photo bytes on stdin, one JSON object on stdout: people and faces (to blur), text, and what the scene looks like.
// Build: swiftc -O look.swift -o kaya-look
import CoreGraphics
import Foundation
import ImageIO
import Vision

func fail(_ why: String) -> Never { fputs(why + "\n", stderr); exit(2) }
let data = FileHandle.standardInput.readDataToEndOfFile()
guard let src = CGImageSourceCreateWithData(data as CFData, nil), let photo = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("not a photo") }
let W = Double(photo.width), H = Double(photo.height)
var found: [[String: Any]] = [], labels: [[String: Any]] = []

func look(_ area: CGRect, whole: Bool) throws {
    guard let tile = photo.cropping(to: area) else { return }
    let w = Double(tile.width), h = Double(tile.height)
    func add(_ kind: String, _ conf: Float, _ r: CGRect, _ words: String? = nil) {
        var row: [String: Any] = ["kind": kind, "confidence": Double(conf),
            "box": [Int(Double(area.minX) + r.minX * w), Int(Double(area.minY) + (1 - r.maxY) * h), Int(Double(area.minX) + r.maxX * w), Int(Double(area.minY) + (1 - r.minY) * h)]]
        if let words = words { row["text"] = words }
        found.append(row)
    }
    let body = VNDetectHumanRectanglesRequest(); body.upperBodyOnly = false
    let faces = VNDetectFaceRectanglesRequest(), words = VNRecognizeTextRequest(), scene = VNClassifyImageRequest()
    words.recognitionLevel = .accurate; words.usesLanguageCorrection = false
    try VNImageRequestHandler(cgImage: tile, options: [:]).perform(whole ? [body, faces, words, scene] : [body, faces])
    for r in body.results ?? [] { add("person", r.confidence, r.boundingBox) }
    for r in faces.results ?? [] { add("face", r.confidence, r.boundingBox) }
    guard whole else { return }
    for r in words.results ?? [] { if let best = r.topCandidates(1).first { add("text", best.confidence, r.boundingBox, best.string) } }
    for r in (scene.results ?? []).prefix(400) where r.confidence > 0.12 { labels.append(["label": r.identifier, "confidence": Double(r.confidence)]) }
}
do {
    try look(CGRect(x: 0, y: 0, width: W, height: H), whole: true)
    for gy in 0..<2 { for gx in 0..<2 {  // overlapping quarters find small faces
        try look(CGRect(x: Double(gx) * W * 0.4, y: Double(gy) * H * 0.4, width: W * 0.6, height: H * 0.6).integral, whole: false)
    } }
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject: ["width": Int(W), "height": Int(H), "found": found, "labels": labels]))
} catch { fail("looking failed: \(error)") }
