import AppKit
import ApplicationServices
import Foundation
import ImageIO
import Vision

typealias Object = [String: Any]

struct Failure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

func emit(_ value: Object) throws {
    let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([10]))
}

struct Window {
    let id: CGWindowID
    let pid: pid_t
    let rect: CGRect
    let title: String
    let layer: Int
    let alpha: Double
    // 新版微信本人相册窗口标题为「微信 (窗口)」，顶部多出一条 46 点高的「朋友圈」工具栏
    // （含窗口置顶钉等按钮）。扣除这条顶栏后，内容区与好友独立相册窗口的版式坐标一致。
    let top: CGFloat

    init?(_ entry: Object) {
        guard let number = entry[kCGWindowNumber as String] as? NSNumber,
              let owner = entry[kCGWindowOwnerPID as String] as? NSNumber,
              let box = entry[kCGWindowBounds as String] as? [String: CGFloat],
              let x = box["X"], let y = box["Y"], let w = box["Width"], let h = box["Height"],
              w > 0, h > 0 else { return nil }
        id = number.uint32Value
        pid = owner.int32Value
        title = entry[kCGWindowName as String] as? String ?? ""
        top = (title == "微信 (窗口)" && h > 300) ? 46 : 0
        rect = CGRect(x: x, y: y + top, width: w, height: h - top)
        layer = entry[kCGWindowLayer as String] as? Int ?? 0
        alpha = entry[kCGWindowAlpha as String] as? Double ?? 1
    }

    var info: Object {
        ["id": id, "pid": pid, "title": title,
         "bounds": [rect.minX, rect.minY, rect.width, rect.height]]
    }
}

func windows() -> [Window]? {
    let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [Object]
    else { return nil }
    return list.compactMap(Window.init).filter { $0.alpha > 0 && $0.layer >= 0 }
}

func wechatPIDs() -> Set<pid_t> {
    Set(NSWorkspace.shared.runningApplications.compactMap {
        $0.bundleIdentifier?.lowercased() == "com.tencent.xinwechat" ? $0.processIdentifier : nil
    })
}

func candidates(_ list: [Window]) -> [Window] {
    let owners = wechatPIDs()
    return list.filter { owners.contains($0.pid) && $0.layer == 0 && $0.rect.width > 130 && $0.rect.height > 120 }
}

func check() throws {
    let list = windows()
    try emit(["screen_recording": CGPreflightScreenCaptureAccess(), "accessibility": AXIsProcessTrusted(),
              "window_server": list != nil, "windows": candidates(list ?? []).map { $0.info }])
}

// 每次截图或滚轮前实时复核公开窗口栈，确认微信在前台且未被遮挡。
func target(_ id: String, _ owner: String) throws -> Window {
    guard CGPreflightScreenCaptureAccess(), AXIsProcessTrusted() else {
        throw Failure("请在系统设置的「隐私与安全性」中给当前终端开启「屏幕录制」和「辅助功能」，再重新打开终端。")
    }
    guard let list = windows(), let window = candidates(list).first(where: {
        $0.id == UInt32(id) && $0.pid == Int32(owner)
    }) else { throw Failure("选定的微信窗口已关闭、最小化或移至其他桌面。请重新运行 check。") }
    let center = CGPoint(x: window.rect.midX, y: window.rect.midY)
    guard NSWorkspace.shared.frontmostApplication?.processIdentifier == window.pid,
          list.first(where: { $0.layer == 0 && $0.rect.contains(center) })?.id == window.id else {
        throw Failure("微信未在前台，或选定窗口的中心被遮挡。请将目标朋友圈窗口置前后续抓。")
    }
    return window
}

func boundTarget(_ args: [String]) throws -> Window {
    let win = try target(args[1], args[2])
    guard Double(args[3]) == win.rect.width, Double(args[4]) == win.rect.height,
          win.title == args[5] else {
        throw Failure("选定窗口的标题或大小已变化，请恢复朋友圈窗口后续抓。")
    }
    return win
}

func capture(_ args: [String]) throws {
    let win = try boundTarget(args)
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    task.arguments = win.top > 0
        ? ["-x", "-t", "png", "-R\(Int(win.rect.minX)),\(Int(win.rect.minY)),\(Int(win.rect.width)),\(Int(win.rect.height))", args[6]]
        : ["-x", "-o", "-a", "-t", "png", "-l\(win.id)", args[6]]
    try task.run()
    task.waitUntilExit()
    guard task.terminationStatus == 0 else { throw Failure("窗口截图失败，请运行 check 检查终端权限。") }
    let after = try target(args[1], args[2])
    guard after.rect == win.rect && after.title == win.title else {
        throw Failure("截图过程中窗口发生变化，请恢复位置后续抓。")
    }
    try emit(win.info)
}

func scroll(_ args: [String]) throws {
    let win = try boundTarget(args)
    let step = Int32(min(390, win.rect.height * 0.42))
    guard let wheel = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1,
                              wheel1: -step, wheel2: 0, wheel3: 0) else {
        throw Failure("无法创建滚轮事件。")
    }
    let center = CGPoint(x: win.rect.midX, y: win.rect.midY)
    CGWarpMouseCursorPosition(center)
    usleep(150_000)
    wheel.location = center
    wheel.post(tap: .cghidEventTap)
}

struct Raster {
    let width: Int
    let height: Int
    let rgba: [UInt8]

    init(_ image: CGImage, width w: Int, height h: Int) throws {
        width = w
        height = h
        var bytes = [UInt8](repeating: 0, count: w * h * 4)
        try bytes.withUnsafeMutableBytes { buffer in
            guard let ctx = CGContext(data: buffer.baseAddress, width: w, height: h,
                                      bitsPerComponent: 8, bytesPerRow: 4 * w,
                                      space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue)
            else { throw Failure("无法读取截图像素。") }
            ctx.interpolationQuality = .medium
            ctx.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        }
        rgba = bytes
    }

    // 量化左右两侧边缘色作为每行底色，兼容浅色和深色模式。
    func backdrop(_ y: Int) -> [Int] {
        var histogram: [Int: Int] = [:]
        for x in stride(from: 2, to: width - 2, by: 3) where x < width / 7 || x > 8 * width / 9 {
            let p = (y * width + x) * 4
            let key = (Int(rgba[p]) / 16) << 8 | (Int(rgba[p + 1]) / 16) << 4 | (Int(rgba[p + 2]) / 16)
            histogram[key, default: 0] += 1
        }
        let key = histogram.max(by: { $0.value == $1.value ? $0.key < $1.key : $0.value < $1.value })?.key ?? 0xfff
        return [((key >> 8) & 15) * 16 + 8, ((key >> 4) & 15) * 16 + 8, (key & 15) * 16 + 8]
    }

    // 稳定的连续横向色块代表可见缩略图；文字笔画、细分割线与窗口边框不计入。
    func mediaBoxes(recoverGrid: Bool) -> [[Double]] {
        var active: [CGRect] = []
        var done: [CGRect] = []
        // 四周留一圈空像素，便于四邻域连通扫描处理贴边色块。
        let pitch = width + 2
        var faint = [UInt8](repeating: 0, count: recoverGrid ? pitch * (height + 2) : 0)
        for y in 0..<height {
            let bg = backdrop(y)
            var runs: [Range<Int>] = []
            var ink = [Bool](repeating: false, count: width)
            var left = 0, last = -5
            for x in 0..<width {
                let p = 4 * (y * width + x)
                let contrast = (0..<3).map { abs(Int(rgba[p + $0]) - bg[$0]) }.max()!
                // 背景量化步长为 16，单通道误差最多 8。
                if recoverGrid && contrast > 9 { faint[(y + 1) * pitch + x + 1] = 1 }
                if contrast > 28 {
                    ink[x] = true
                    if x - last > 2 { left = x }
                    last = x
                }
                if x - last == 2 || (x == width - 1 && x - last < 2) {
                    if last - left >= width / 12, last - left < width * 4 / 5, left > width / 14 {
                        runs.append(left..<(last + 1))
                    }
                }
            }
            var next: [CGRect] = []
            // 白色播放图标或图内浅色文字可能打断中间像素；只要两侧外缘与整体填充延续，视为同一图块。
            for i in active.indices.reversed() {
                let rect = active[i], lo = Int(rect.minX), hi = Int(rect.maxX)
                guard lo >= 3, hi + 2 < width,
                      !ink[lo - 3], !ink[hi + 2],
                      ink[lo..<(lo + 3)].contains(true), ink[(hi - 3)..<hi].contains(true),
                      ink[lo..<hi].filter({ $0 }).count * 2 > hi - lo else { continue }
                next.append(CGRect(x: rect.minX, y: rect.minY, width: rect.width, height: rect.height + 1))
                active.remove(at: i)
                runs.removeAll { $0.lowerBound >= lo - 3 && $0.upperBound <= hi + 3 }
            }
            for run in runs {
                if let i = active.firstIndex(where: {
                    abs(Int($0.minX) - run.lowerBound) <= 3 && abs(Int($0.maxX) - run.upperBound) <= 3
                }) {
                    var r = active.remove(at: i)
                    r.size.height += 1
                    next.append(r)
                } else {
                    next.append(CGRect(x: run.lowerBound, y: y, width: run.count, height: 1))
                }
            }
            done.append(contentsOf: active)
            active = next
        }
        done.append(contentsOf: active)
        let strong = done.filter { r in
            let ratio = r.width / r.height
            return r.height >= CGFloat(width) * 0.066 && ratio >= 0.40 && ratio <= 3.5
        }
        let squares = recoverGrid ? enclosedSquares(&faint, pitch: pitch) : []
        let measured = strong + squares
        let missing = squares.filter { square in
            !strong.contains { $0.insetBy(dx: -2, dy: -2).contains(square) } &&
            measured.contains { gridNeighbors(square, $0) }
        }
        // 浅色海报可能只留下内部横幅的强对比框，用实测外框取代被其包住的碎块。
        let boxes = strong.filter { box in !missing.contains { $0.insetBy(dx: -1, dy: -1).contains(box) } }
        return (boxes + missing).map { [$0.minX / Double(width), $0.minY / Double(height),
                 $0.width / Double(width), $0.height / Double(height)] }
    }

    // 按连通分量实测方形网格外框，要求足够着色面积且四条外边存在连续前背景分界。
    private func enclosedSquares(_ ink: inout [UInt8], pitch: Int) -> [CGRect] {
        func hasEdge(_ start: Int, along: Int, inward: Int, length: Int) -> Bool {
            var supported = 0
            for i in 0..<length {
                let p = start + i * along
                if ink[p - inward] == 0 && (ink[p] != 0 || ink[p + inward] != 0) { supported += 1 }
            }
            return supported * 4 >= length * 3
        }
        var squares: [CGRect] = []
        var stack: [Int] = []
        let steps = [-1, 1, -pitch, pitch]
        for start in ink.indices where ink[start] == 1 {
            var left = start % pitch, right = left, top = start / pitch, bottom = top
            stack.append(start)
            ink[start] = 2
            var area = 0
            while let p = stack.popLast() {
                let x = p % pitch, y = p / pitch
                left = min(left, x); right = max(right, x)
                top = min(top, y); bottom = max(bottom, y)
                area += 1
                for step in steps where ink[p + step] == 1 {
                    ink[p + step] = 2
                    stack.append(p + step)
                }
            }
            let w = right - left + 1, h = bottom - top + 1
            guard left > 1, right < width, top > 1, bottom < height,
                  w >= width / 10, abs(w - h) <= max(2, w / 20), area * 3 >= w * h,
                  hasEdge(top * pitch + left, along: 1, inward: pitch, length: w),
                  hasEdge(bottom * pitch + left, along: 1, inward: -pitch, length: w),
                  hasEdge(top * pitch + left, along: pitch, inward: 1, length: h),
                  hasEdge(top * pitch + right, along: pitch, inward: -1, length: h)
            else { continue }
            squares.append(CGRect(x: left - 1, y: top - 1, width: w, height: h))
        }
        return squares
    }

    private func gridNeighbors(_ a: CGRect, _ b: CGRect) -> Bool {
        guard abs(a.width - b.width) <= 3, abs(a.height - b.height) <= 3 else { return false }
        let gutter = 1...max(2, a.width * 0.17)
        let dx = max(a.minX - b.maxX, b.minX - a.maxX)
        let dy = max(a.minY - b.maxY, b.minY - a.maxY)
        return (abs(a.minY - b.minY) <= 3 && gutter.contains(dx)) ||
               (abs(a.minX - b.minX) <= 3 && gutter.contains(dy))
    }

    func hasPlaySymbol(_ box: [Double]) -> Bool {
        let cx = (box[0] + box[2] / 2) * Double(width)
        let cy = (box[1] + box[3] / 2) * Double(height)
        let size = min(box[2] * Double(width), box[3] * Double(height))
        let inside = [(-0.32, -0.48), (-0.32, 0.48), (0, 0), (0.45, 0), (0.10, -0.22), (0.10, 0.22)]
        let outside = [(-0.85, 0.0), (0.48, -0.68), (0.48, 0.68), (-0.20, -1.12), (-0.20, 1.12)]
        for scale in [0.065, 0.10, 0.14] {
            let radius = size * scale
            guard radius >= 3 else { continue }
            func light(_ point: (Double, Double)) -> Int {
                let x = min(width - 1, max(0, Int((cx + radius * point.0).rounded())))
                let y = min(height - 1, max(0, Int((cy + radius * point.1).rounded())))
                let i = (y * width + x) * 4
                return min(Int(rgba[i]), Int(rgba[i + 1]), Int(rgba[i + 2]))
            }
            if inside.allSatisfy({ light($0) > 214 }) && outside.filter({ light($0) < 168 }).count >= 4 {
                return true
            }
        }
        return false
    }

    func rgbBase64() -> String {
        var rgb = Data(capacity: width * height * 3)
        for i in stride(from: 0, to: rgba.count, by: 4) { rgb.append(contentsOf: rgba[i..<(i + 3)]) }
        return rgb.base64EncodedString()
    }
}

func readImage(_ path: String) throws -> CGImage {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let image = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        throw Failure("无法解码截图文件：\(path)")
    }
    return image
}

func visualEvidence(_ image: CGImage, recoverGrid: Bool = true) throws -> Object {
    let preview = try Raster(image, width: 24, height: 160)
    let w = min(480, image.width)
    let h = max(1, min(1800, Int(Double(image.height) * Double(w) / Double(image.width))))
    let media = try Raster(image, width: w, height: h)
    let boxes = media.mediaBoxes(recoverGrid: recoverGrid)
    return ["width": image.width, "height": image.height, "box_space": "normalized_top_left_xywh",
            "tiles": boxes, "play_symbols": boxes.filter(media.hasPlaySymbol),
            "preview_rgb24x160": preview.rgbBase64()]
}

func topLeftBox(_ b: CGRect) -> [CGFloat] { [b.minX, 1 - b.maxY, b.width, b.height] }

// 若 Vision 将左侧日期栏与正文连成一行，仅在存在可见列间距时拆回两列。
func columns(_ candidate: VNRecognizedText) -> [Object]? {
    let text = candidate.string
    var bestGap: CGFloat = 0.045
    var result: [Object]?
    for i in text.indices.prefix(26) where text[i].isWhitespace {
        guard i > text.startIndex, !text[text.index(before: i)].isWhitespace,
              let j = text[i...].firstIndex(where: { !$0.isWhitespace }) else { continue }
        let left = text.startIndex..<i, right = j..<text.endIndex
        guard let a = try? candidate.boundingBox(for: left)?.boundingBox,
              let b = try? candidate.boundingBox(for: right)?.boundingBox,
              a.minX < 0.18, b.minX > 0.20, b.minX - a.maxX > bestGap else { continue }
        bestGap = b.minX - a.maxX
        result = [["text": String(text[left]), "box": topLeftBox(a)],
                  ["text": String(text[right]), "box": topLeftBox(b)]]
    }
    return result
}

func ocr(_ path: String, recoverGrid: Bool = true) throws {
    let image = try readImage(path)
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["zh-Hans", "en-US"]
    request.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        throw Failure("本机 Vision 未能识别此图。请在已登录桌面的终端运行 selftest 核对本地推理服务。系统返回 \(error.localizedDescription)")
    }
    let rows: [Object] = (request.results ?? []).compactMap { observation in
        guard let best = observation.topCandidates(1).first else { return nil }
        let b = observation.boundingBox
        var row: Object = ["text": best.string, "confidence": best.confidence, "box": topLeftBox(b)]
        if b.minX < 0.18 && b.width > 0.30, let parts = columns(best) { row["columns"] = parts }
        return row
    }
    var page = try visualEvidence(image, recoverGrid: recoverGrid)
    page["lines"] = rows
    page["vision"] = ["request": "VNRecognizeTextRequest", "revision": request.revision,
                      "recognition_level": "accurate", "languages": request.recognitionLanguages] as Object
    try emit(page)
}

// deep 模式的每次输入必须绑定刚识别过的截图、窗口栈和证据框。
func deepState() throws {
    guard CGPreflightScreenCaptureAccess(), AXIsProcessTrusted(), let list = windows() else {
        throw Failure("请用已获「屏幕录制」和「辅助功能」权限的终端启动。")
    }
    let normal = list.filter { $0.layer == 0 }
    try emit(["ids": normal.map { $0.id }, "windows": candidates(normal).map { $0.info },
              "front_pid": NSWorkspace.shared.frontmostApplication?.processIdentifier ?? -1])
}

func axValue(_ element: AXUIElement, _ key: String) -> CFTypeRef? {
    var value: CFTypeRef?
    return AXUIElementCopyAttributeValue(element, key as CFString, &value) == .success ? value : nil
}

func axElement(_ value: CFTypeRef?) -> AXUIElement? {
    guard let value = value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
    return (value as! AXUIElement)
}

func deepWindow(_ req: Object) throws -> Window {
    guard let expected = req["window"] as? Object, let id = expected["id"] as? NSNumber,
          let pid = expected["pid"] as? NSNumber, let bounds = expected["bounds"] as? [Double],
          let ids = req["ids"] as? [UInt32], let list = windows() else { throw Failure("缺少窗口绑定。") }
    let win = try target(id.stringValue, pid.stringValue)
    let normal = list.filter { $0.layer == 0 }
    guard Set(ids) == Set(normal.map({ $0.id })), normal.first(where: { $0.pid == win.pid })?.id == win.id,
          bounds == [win.rect.minX, win.rect.minY, win.rect.width, win.rect.height],
          win.title == expected["title"] as? String else { throw Failure("窗口栈、位置或前置窗口发生变化。") }
    let app = AXUIElementCreateApplication(win.pid)
    if let focused = axElement(axValue(app, kAXFocusedWindowAttribute)) {
        let sub = axValue(focused, kAXSubroleAttribute) as? String ?? ""
        let sheets = axValue(focused, "AXSheets") as? [AXUIElement] ?? []
        if (axValue(focused, kAXModalAttribute) as? Bool) == true || !sheets.isEmpty ||
            ["AXDialog", "AXSystemDialog", "AXSheet"].contains(sub) { throw Failure("检测到微信弹窗。") }
        if let pos = axValue(focused, kAXPositionAttribute), CFGetTypeID(pos) == AXValueGetTypeID(),
           let size = axValue(focused, kAXSizeAttribute), CFGetTypeID(size) == AXValueGetTypeID() {
            var pt = CGPoint.zero, sz = CGSize.zero
            if AXValueGetValue(pos as! AXValue, .cgPoint, &pt), AXValueGetValue(size as! AXValue, .cgSize, &sz),
               abs(pt.x - win.rect.minX) > 3 || abs(pt.y - (win.rect.minY - win.top)) > 3 ||
               abs(sz.width - win.rect.width) > 3 || abs(sz.height - (win.rect.height + win.top)) > 3 {
                throw Failure("微信焦点与截图窗口不一致。")
            }
        }
    }
    return win
}

func screenFile(_ win: Window, _ path: String) throws {
    let task = Process()
    task.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    // 带顶部工具栏的窗口仅截取内容区（-R），使截图坐标与点击坐标完全对齐。
    task.arguments = win.top > 0
        ? ["-x", "-t", "png", "-R\(Int(win.rect.minX)),\(Int(win.rect.minY)),\(Int(win.rect.width)),\(Int(win.rect.height))", path]
        : ["-x", "-o", "-a", "-t", "png", "-l" + String(win.id), path]
    try task.run()
    task.waitUntilExit()
    if task.terminationStatus != 0 { throw Failure("未能截取绑定的微信窗口。") }
}

func guardedPoint(_ win: Window, _ pt: CGPoint, _ role: String) throws {
    guard let stack = windows(), stack.first(where: { $0.layer == 0 && $0.rect.contains(pt) })?.id == win.id else {
        throw Failure("目标点被其他窗口遮挡。")
    }
    var item: AXUIElement?
    let sys = AXUIElementCreateSystemWide()
    let axErr = AXUIElementCopyElementAtPosition(sys, Float(pt.x), Float(pt.y), &item)
    guard axErr == .success, let hit = item else {
        // 微信 4.x 不提供 AX 命中测试时，点击点已限定在 OCR 识别框内并做过像素复核，此处仅记录后放行。
        // 权限未授予（apiDisabled）时仍暂停。
        if axErr == .apiDisabled { throw Failure("辅助功能未授权，无法核对点击目标。") }
        FileHandle.standardError.write("AX 命中测试不可用（\(axErr.rawValue)），按 OCR 框与像素复核放行。\n".data(using: .utf8)!)
        return
    }
    var owner: pid_t = 0
    guard AXUIElementGetPid(hit, &owner) == .success && owner == win.pid else { throw Failure("目标不在微信内。") }
    var node: AXUIElement? = hit
    for _ in 0..<24 {
        guard let el = node else { break }
        let type = axValue(el, kAXRoleAttribute) as? String ?? ""
        if type == "AXWindow" || type == "AXApplication" { break }
        let labels = [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute, kAXIdentifierAttribute].compactMap {
            axValue(el, $0) as? String
        }
        if ["AXLink", "AXMenu", "AXMenuItem", "AXMenuBar", "AXTextField", "AXTextArea", "AXSheet", "AXDialog",
            "AXToolbar", "AXPopUpButton", "AXCheckBox"].contains(type) || axValue(el, kAXURLAttribute) != nil ||
            labels.contains(where: { value in
                ["头像", "转发", "点赞", "写评论", "发表评论", "分享给", "打开链接", "小程序", "设为私密"].contains(where: value.contains) ||
                ["评论", "赞", "分享", "回复", "更多", "收藏", "删除"].contains(value)
            }) { throw Failure("目标处有链接、头像或操作控件。") }
        if type == "AXButton" && !(role == "全文" && labels.contains(where: { ["全文", "展开全文", "展开"].contains($0) })) {
            throw Failure("目标处有未授权按钮。")
        }
        node = axElement(axValue(el, kAXParentAttribute))
    }
}

func agrees(_ reference: CGImage, _ current: CGImage, _ box: [Double]?) throws -> Bool {
    guard reference.width == current.width && reference.height == current.height else { return false }
    let w = 220, h = max(1, min(900, reference.height * w / reference.width))
    let a = try Raster(reference, width: w, height: h), b = try Raster(current, width: w, height: h)
    var changed = 0
    for y in 0..<h {
        for x in 0..<w {
            let i = 4 * (y * w + x)
            if (0..<3).contains(where: { abs(Int(a.rgba[i + $0]) - Int(b.rgba[i + $0])) > 15 }) {
                changed += 1
                if let r = box, Double(x) / Double(w) >= r[0], Double(x) / Double(w) <= r[0] + r[2],
                   Double(y) / Double(h) >= r[1], Double(y) / Double(h) <= r[1] + r[3] { return false }
            }
        }
    }
    return changed <= max(5, w * h / 1500)
}

// 大图查看器闲置数秒后，顶部按钮和底部工具条可能自动隐藏；若主体画面未变，仍视为同一张大图。
func agreesIgnoringViewerChrome(_ reference: CGImage, _ current: CGImage) throws -> Bool {
    guard reference.width == current.width && reference.height == current.height else { return false }
    let w = 220, h = max(1, min(900, reference.height * w / reference.width))
    let a = try Raster(reference, width: w, height: h), b = try Raster(current, width: w, height: h)
    var changed = 0
    for y in 0..<h {
        let fy = Double(y) / Double(h)
        if fy < 0.09 || fy > 0.90 { continue }
        for x in 0..<w {
            let i = 4 * (y * w + x)
            if (0..<3).contains(where: { abs(Int(a.rgba[i + $0]) - Int(b.rgba[i + $0])) > 15 }) { changed += 1 }
        }
    }
    return changed <= max(5, w * h / 1500)
}

func deepIO(_ str: String, capture: Bool) throws {
    guard let req = try JSONSerialization.jsonObject(with: Data(str.utf8)) as? Object,
          let path = req["path"] as? String else { throw Failure("缺少截图路径。") }
    let win = try deepWindow(req)
    if capture {
        try screenFile(win, path)
        _ = try deepWindow(req)
        try emit(win.info)
        return
    }
    let action = req["action"] as? String ?? ""
    let allowed = ["朋友圈", "微信 (窗口)", "朋友圈详情", "朋友圈动态详情", "详情", "动态详情",
                   "图片", "图片查看", "图片查看器", "图片预览", "图片和视频", ""]
    guard allowed.contains(win.title), ["click", "up", "down", "esc", "back", "close"].contains(action) else {
        throw Failure("未授权的窗口或操作。")
    }
    let fresh = URL(fileURLWithPath: path).deletingLastPathComponent().appendingPathComponent("verify-" + UUID().uuidString + ".png")
    defer { try? FileManager.default.removeItem(at: fresh) }
    try screenFile(win, fresh.path)
    let box = req["box"] as? [Double]
    if let r = box, r.count != 4 || r.contains(where: { !$0.isFinite }) { throw Failure("无效证据框。") }
    var unchanged = try agrees(readImage(path), readImage(fresh.path), box)
    if !unchanged && action == "close" {
        unchanged = try agreesIgnoringViewerChrome(readImage(path), readImage(fresh.path))
    }
    guard unchanged else { throw Failure("OCR 后画面发生变化，已取消输入。") }
    _ = try deepWindow(req)
    let middle = CGPoint(x: win.rect.midX, y: win.rect.midY)
    if action == "click" {
        let role = req["role"] as? String ?? ""
        guard ["配文", "缩略图", "全文", "图片"].contains(role), let r = box,
              let p = req["point"] as? [Double], p.count == 2, r[0] < p[0], p[0] < r[0] + r[2],
              r[1] < p[1], p[1] < r[1] + r[3], (0.105...0.966).contains(p[0]), (0.056...0.98).contains(p[1]) else {
            throw Failure("点击点不在已识别内容框内。")
        }
        let point = CGPoint(x: win.rect.minX + p[0] * win.rect.width, y: win.rect.minY + p[1] * win.rect.height)
        try guardedPoint(win, point, role)
        guard let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: point, mouseButton: .left),
              let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: point, mouseButton: .left) else {
            throw Failure("无法创建单击事件。")
        }
        CGWarpMouseCursorPosition(point)
        usleep(200_000)
        _ = try deepWindow(req)
        down.setIntegerValueField(.mouseEventClickState, value: 1)
        up.setIntegerValueField(.mouseEventClickState, value: 1)
        down.post(tap: .cghidEventTap)
        usleep(60_000)
        up.post(tap: .cghidEventTap)
    } else if action == "close" || action == "back" {
        // 微信 4.x 详情页与大图查看器均不响应 Esc，分别点击详情返回箭头与大图右上角关闭叉。
        // 带顶部工具栏的窗口（win.top > 0）：详情「<」位于内容区 (31, 25)；大图关闭叉位于顶栏右侧（距右 29、距真顶 28）。
        // 无顶部工具栏的独立相册窗口：详情「<」位于 (76, 24)（远离窗口关闭红点）；大图关闭叉位于距右 28、距顶 28。
        // 绝不点击详情右上角的「…」菜单按钮。
        let point = win.top > 0
            ? (action == "back" ? CGPoint(x: win.rect.minX + 31, y: win.rect.minY + 25)
                                : CGPoint(x: win.rect.maxX - 29, y: win.rect.minY - win.top + 28))
            : (action == "back" ? CGPoint(x: win.rect.minX + 76, y: win.rect.minY + 24)
                                : CGPoint(x: win.rect.maxX - 28, y: win.rect.minY + 28))
        let full = CGRect(x: win.rect.minX, y: win.rect.minY - win.top, width: win.rect.width, height: win.rect.height + win.top)
        guard let stack = windows(), stack.first(where: { $0.layer == 0 && ($0.id == win.id ? full : $0.rect).contains(point) })?.id == win.id else {
            throw Failure("返回箭头或关闭按钮被其他窗口遮挡。")
        }
        guard let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: point, mouseButton: .left),
              let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: point, mouseButton: .left) else {
            throw Failure("无法创建返回点击。")
        }
        CGWarpMouseCursorPosition(point)
        usleep(150_000)
        _ = try deepWindow(req)
        down.setIntegerValueField(.mouseEventClickState, value: 1)
        up.setIntegerValueField(.mouseEventClickState, value: 1)
        down.post(tap: .cghidEventTap)
        usleep(60_000)
        up.post(tap: .cghidEventTap)
    } else if action == "esc" {
        guard let down = CGEvent(keyboardEventSource: nil, virtualKey: 53, keyDown: true),
              let up = CGEvent(keyboardEventSource: nil, virtualKey: 53, keyDown: false) else {
            throw Failure("无法创建返回事件。")
        }
        down.flags = []; up.flags = []
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
    } else {
        let step = Int32(min(390, win.rect.height * 0.42))
        guard let wheel = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1,
                                  wheel1: action == "down" ? -step : step, wheel2: 0, wheel3: 0) else {
            throw Failure("无法创建滚轮事件。")
        }
        // 指针停在窗口中心时连续滚轮可能被微信忽略，先轻微移开再移回并发送 mouseMoved 激活滚动区。
        CGWarpMouseCursorPosition(CGPoint(x: middle.x + 24, y: middle.y + 24))
        usleep(80_000)
        CGWarpMouseCursorPosition(middle)
        if let moved = CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: middle, mouseButton: .left) {
            moved.post(tap: .cghidEventTap)
        }
        usleep(150_000)
        _ = try deepWindow(req)
        wheel.location = middle
        wheel.post(tap: .cghidEventTap)
    }
}

do {
    let args = Array(CommandLine.arguments.dropFirst())
    switch (args.first, args.count) {
    case ("deep-state", 1): try deepState()
    case ("deep-capture", 2): try deepIO(args[1], capture: true)
    case ("deep-act", 2): try deepIO(args[1], capture: false)
    case ("check", 1): try check()
    case ("capture", 7): try capture(args)
    case ("scroll", 6): try scroll(args)
    case ("ocr", 2): try ocr(args[1])
    case ("ocr", 3) where args[2] == "--list": try ocr(args[1], recoverGrid: false)
    case ("pixels", 2): try emit(visualEvidence(readImage(args[1])))
    case ("pixels", 3) where args[2] == "--list": try emit(visualEvidence(readImage(args[1]), recoverGrid: false))
    default: throw Failure("支持 check、capture、scroll、ocr 与 deep 子命令。请通过 moments.py 或 deep.py 调用。")
    }
} catch {
    FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
    exit(1)
}
