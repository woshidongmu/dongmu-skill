// 离线样图生成器：用于验证本机 Apple Vision 中文 OCR、日期识别与缩略图几何检测。
import Foundation
import CoreGraphics
import CoreText
import ImageIO
import UniformTypeIdentifiers

let width = 800, height = 780
let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                    space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
ctx.setFillColor(gray: 1, alpha: 1)
ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))

func label(_ text: String, _ x: Int, _ top: Int, _ size: CGFloat) {
    let attrs = [kCTFontAttributeName: CTFontCreateWithName("PingFangSC-Regular" as CFString, size, nil),
                 kCTForegroundColorAttributeName: CGColor(gray: 0.10, alpha: 1)] as CFDictionary
    let line = CTLineCreateWithAttributedString(CFAttributedStringCreate(nil, text as CFString, attrs))
    ctx.textPosition = CGPoint(x: x, y: height - top)
    CTLineDraw(line, ctx)
}

label("朋友圈", 310, 40, 27)
label("昨天", 38, 130, 34)
label("今天在公园散步。", 220, 132, 33)
for (i, color) in [CGColor(red: 0.19, green: 0.5, blue: 0.7, alpha: 1),
                   CGColor(red: 0.7, green: 0.31, blue: 0.16, alpha: 1)].enumerated() {
    ctx.setFillColor(color)
    ctx.fill(CGRect(x: 220 + i * 161, y: height - 330, width: 152, height: 152))
}
if CommandLine.arguments.dropFirst(2).contains("--video") {
    ctx.setFillColor(gray: 1, alpha: 1)
    ctx.move(to: CGPoint(x: 287, y: height - 238))
    ctx.addLine(to: CGPoint(x: 287, y: height - 270))
    ctx.addLine(to: CGPoint(x: 313, y: height - 254))
    ctx.closePath()
    ctx.fillPath()
}
label("12月1日", 32, 456, 32)
label("读书笔记", 222, 455, 34)

let target = URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL
let out = CGImageDestinationCreateWithURL(target, UTType.png.identifier as CFString, 1, nil)!
CGImageDestinationAddImage(out, ctx.makeImage()!, nil)
if !CGImageDestinationFinalize(out) { exit(1) }
