// 圖片文字辨識（macOS 內建 Vision）。
// 用法：ocr <語言,語言> <清單檔>   清單檔每行一個圖片路徑
// 輸出：每張圖一行 JSON：{"file":…, "w":…, "h":…, "lines":[{"text":…, "conf":…, "box":[x,y,w,h]}]}
// box 是以圖片左上角為原點的像素座標。
import Foundation
import Vision
import ImageIO

let args = CommandLine.arguments
if args.count < 3 {
    FileHandle.standardError.write("用法：ocr <語言,語言> <清單檔>\n".data(using: .utf8)!)
    exit(2)
}
let langs = args[1].split(separator: ",").map(String.init)
let list = (try? String(contentsOfFile: args[2], encoding: .utf8)) ?? ""

func esc(_ s: String) -> String {
    let d = try! JSONSerialization.data(withJSONObject: [s])
    let t = String(data: d, encoding: .utf8)!
    return String(t.dropFirst().dropLast())
}

for path in list.split(separator: "\n").map(String.init) where !path.isEmpty {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        print("{\"file\":\(esc(path)),\"error\":\"無法讀取圖片\"}")
        continue
    }
    let w = img.width, h = img.height
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    req.recognitionLanguages = langs
    let handler = VNImageRequestHandler(cgImage: img, options: [:])
    var lines: [String] = []
    do {
        try handler.perform([req])
        for o in (req.results ?? []) {
            guard let c = o.topCandidates(1).first else { continue }
            let b = o.boundingBox
            let x = Int(b.minX * CGFloat(w)), y = Int((1 - b.maxY) * CGFloat(h))
            let bw = Int(b.width * CGFloat(w)), bh = Int(b.height * CGFloat(h))
            lines.append("{\"text\":\(esc(c.string)),\"conf\":\(String(format: "%.2f", c.confidence)),\"box\":[\(x),\(y),\(bw),\(bh)]}")
        }
        print("{\"file\":\(esc(path)),\"w\":\(w),\"h\":\(h),\"lines\":[\(lines.joined(separator: ","))]}")
    } catch {
        print("{\"file\":\(esc(path)),\"error\":\(esc(error.localizedDescription))}")
    }
    fflush(stdout)
}
