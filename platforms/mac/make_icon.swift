// Draws the app icon (a small link graph on a dark tile) at every size macOS wants.
import Cocoa
let out = CommandLine.arguments[1]
func draw(_ px: Int) -> Data {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: px, pixelsHigh: px, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let s = CGFloat(px), inset = s * 0.09
    let tile = NSBezierPath(roundedRect: NSRect(x: inset, y: inset, width: s - inset * 2, height: s - inset * 2), xRadius: s * 0.19, yRadius: s * 0.19)
    NSGradient(colors: [NSColor(red: 0.07, green: 0.08, blue: 0.14, alpha: 1), NSColor(red: 0.02, green: 0.025, blue: 0.045, alpha: 1)])!.draw(in: tile, angle: -90)
    let nodes: [(CGFloat, CGFloat, CGFloat, NSColor)] = [
        (0.50, 0.52, 0.075, NSColor(red: 1.0, green: 0.81, blue: 0.36, alpha: 1)),
        (0.29, 0.69, 0.050, NSColor(red: 0.35, green: 0.62, blue: 1.0, alpha: 1)),
        (0.72, 0.71, 0.055, NSColor(red: 0.20, green: 0.85, blue: 0.72, alpha: 1)),
        (0.27, 0.36, 0.045, NSColor(red: 0.72, green: 0.55, blue: 1.0, alpha: 1)),
        (0.70, 0.30, 0.050, NSColor(red: 0.35, green: 0.62, blue: 1.0, alpha: 1)),
        (0.50, 0.22, 0.032, NSColor(red: 1.0, green: 0.45, blue: 0.55, alpha: 1)),
        (0.80, 0.50, 0.030, NSColor(red: 0.72, green: 0.55, blue: 1.0, alpha: 1)),
    ]
    let links = [(0, 1), (0, 2), (0, 3), (0, 4), (4, 5), (3, 5), (2, 6), (4, 6), (1, 3)]
    for (a, b) in links {
        let p = NSBezierPath()
        p.move(to: NSPoint(x: nodes[a].0 * s, y: nodes[a].1 * s)); p.line(to: NSPoint(x: nodes[b].0 * s, y: nodes[b].1 * s))
        p.lineWidth = max(1, s * 0.012)
        NSColor(white: 1, alpha: 0.28).setStroke(); p.stroke()
    }
    for (x, y, r, c) in nodes {
        c.withAlphaComponent(0.22).setFill()
        NSBezierPath(ovalIn: NSRect(x: (x - r * 1.7) * s, y: (y - r * 1.7) * s, width: r * 3.4 * s, height: r * 3.4 * s)).fill()
        c.setFill()
        NSBezierPath(ovalIn: NSRect(x: (x - r) * s, y: (y - r) * s, width: r * 2 * s, height: r * 2 * s)).fill()
    }
    NSGraphicsContext.restoreGraphicsState()
    return rep.representation(using: .png, properties: [:])!
}
for (name, px) in [("16x16", 16), ("16x16@2x", 32), ("32x32", 32), ("32x32@2x", 64), ("128x128", 128), ("128x128@2x", 256), ("256x256", 256), ("256x256@2x", 512), ("512x512", 512), ("512x512@2x", 1024)] {
    try! draw(px).write(to: URL(fileURLWithPath: "\(out)/icon_\(name).png"))
}
