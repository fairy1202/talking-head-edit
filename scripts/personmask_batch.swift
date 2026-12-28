import Foundation
import Vision
import CoreImage
import CoreVideo
import AppKit

// 批量人像分割 + 人脸框：macOS Vision
// 用法：personmask_batch <frames_dir> <masks_dir> <faces.json>
// 输入帧命名 f_00000.png …；输出 m_00000.png（8 位灰度蒙版）与 faces.json（{ "0": [x,y,w,h] | null }，左上原点像素）

let args = CommandLine.arguments
guard args.count >= 4 else {
    print("usage: personmask_batch <frames_dir> <masks_dir> <faces.json>")
    exit(1)
}
let inDir = URL(fileURLWithPath: args[1])
let outDir = URL(fileURLWithPath: args[2])
let facesURL = URL(fileURLWithPath: args[3])
try? FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)

let files = ((try? FileManager.default.contentsOfDirectory(at: inDir, includingPropertiesForKeys: nil)) ?? [])
    .filter { $0.pathExtension.lowercased() == "png" }
    .sorted { $0.lastPathComponent < $1.lastPathComponent }
if files.isEmpty {
    print("no frames in \(args[1])")
    exit(2)
}

let ctx = CIContext(options: [.workingColorSpace: NSNull()])
let cs = CGColorSpaceCreateDeviceGray()
var facesMap: [String: Any] = [:]
var done = 0
var failed = 0

for f in files {
    let stem = f.deletingPathExtension().lastPathComponent
    guard let numStr = stem.split(separator: "_").last, let idx = Int(numStr) else { continue }
    guard let nsImage = NSImage(contentsOf: f),
          let tiff = nsImage.tiffRepresentation,
          let bitmap = NSBitmapImageRep(data: tiff),
          let cg = bitmap.cgImage else {
        failed += 1
        facesMap[String(idx)] = NSNull()
        continue
    }
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    let seg = VNGeneratePersonSegmentationRequest()
    seg.qualityLevel = .accurate
    seg.outputPixelFormat = kCVPixelFormatType_OneComponent8
    let face = VNDetectFaceRectanglesRequest()
    do {
        try handler.perform([seg, face])
    } catch {
        failed += 1
        facesMap[String(idx)] = NSNull()
        continue
    }
    if let obs = seg.results?.first {
        let maskCI = CIImage(cvPixelBuffer: obs.pixelBuffer)
        if let cgMask = ctx.createCGImage(maskCI, from: maskCI.extent, format: .L8, colorSpace: cs) {
            let rep = NSBitmapImageRep(cgImage: cgMask)
            if let data = rep.representation(using: .png, properties: [:]) {
                try? data.write(to: outDir.appendingPathComponent("m_\(String(format: "%05d", idx)).png"))
            }
        }
    }
    if let faces = face.results, let best = faces.max(by: { $0.confidence < $1.confidence }),
       best.confidence > 0.4 {
        let b = best.boundingBox
        let W = Double(cg.width), H = Double(cg.height)
        let x = b.origin.x * W
        let y = (1.0 - b.origin.y - b.size.height) * H
        facesMap[String(idx)] = [x, y, b.size.width * W, b.size.height * H]
    } else {
        facesMap[String(idx)] = NSNull()
    }
    done += 1
    if done % 15 == 0 || done == files.count {
        print("  masks \(done)/\(files.count)")
        fflush(stdout)
    }
}

if let data = try? JSONSerialization.data(withJSONObject: facesMap, options: []) {
    try? data.write(to: facesURL)
}
print("done \(done) frames, failed \(failed)")
