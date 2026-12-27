#if canImport(AppKit)
import AppKit
import SwiftUI
import XCTest

/// Render at a fixed scale, locale and appearance even with a different
/// active desktop theme. Compare to reviewed images under __Snapshots__.
/// Failures write candidates beside the baseline for visual review.
enum SnapshotLite {
    static var precision: Double { 0.98 }

    static func render<V: View>(
        _ view: V, size: CGSize, appearance: NSAppearance? = nil
    ) -> (image: NSImage, backingScale: CGFloat) {
        let appearance = appearance ?? NSAppearance(named: .darkAqua)!
        let light = appearance.bestMatch(from: [.aqua, .darkAqua]) == .aqua
        let root = view
            .environment(\.colorScheme, light ? .light : .dark)
            .environment(\.locale, Locale(identifier: "en_US"))
            .environment(\.displayScale, 2)
            .frame(width: size.width, height: size.height)
        // AppKit-backed text fields and switches need a window to inherit
        // the requested appearance and draw their values. Never show it.
        let window = NSWindow(
            contentRect: NSRect(origin: .zero, size: size), styleMask: .borderless,
            backing: .buffered, defer: false
        )
        window.appearance = appearance
        let hosting = NSHostingView(rootView: root)
        hosting.appearance = appearance
        window.contentView = hosting
        defer { window.contentView = nil }
        let representation = NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: Int(size.width * 2), pixelsHigh: Int(size.height * 2),
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .calibratedRGB, bytesPerRow: 0, bitsPerPixel: 0
        )!
        representation.size = size
        appearance.performAsCurrentDrawingAppearance {
            window.layoutIfNeeded()
            hosting.layoutSubtreeIfNeeded()
            hosting.cacheDisplay(in: hosting.bounds, to: representation)
        }
        let image = NSImage(size: size)
        image.addRepresentation(representation)
        return (image, window.backingScaleFactor)
    }

    static func pngData(_ image: NSImage) -> Data? {
        guard let tiff = image.tiffRepresentation,
              let rep = NSBitmapImageRep(data: tiff) else { return nil }
        return rep.representation(using: .png, properties: [:])
    }

    static func baselineURL(testName: String, named: String, backingScale: CGFloat) -> URL {
        let directory = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("__Snapshots__")
            .appendingPathComponent(testName)
        // AppKit rasterizes native text and controls at the window's backing
        // scale even when the output bitmap is 2×. Pick one reference before
        // comparison. Views that match on both displays share the same file.
        let standard = directory.appendingPathComponent("\(named)-1x.png")
        if backingScale == 1, FileManager.default.fileExists(atPath: standard.path) {
            return standard
        }
        return directory.appendingPathComponent("\(named).png")
    }

    /// Returns fraction (0...1) of pixels that differ beyond a small tolerance.
    static func fractionOfDifferingPixels(_ lhs: NSImage, _ rhs: NSImage) -> Double? {
        guard let lhsRep = lhs.tiffRepresentation.flatMap(NSBitmapImageRep.init(data:)),
              let rhsRep = rhs.tiffRepresentation.flatMap(NSBitmapImageRep.init(data:)),
              lhsRep.pixelsWide == rhsRep.pixelsWide,
              lhsRep.pixelsHigh == rhsRep.pixelsHigh else { return nil }

        var differing = 0
        let total = lhsRep.pixelsWide * lhsRep.pixelsHigh
        for y in 0..<lhsRep.pixelsHigh {
            for x in 0..<lhsRep.pixelsWide {
                guard let a = lhsRep.colorAt(x: x, y: y), let b = rhsRep.colorAt(x: x, y: y) else {
                    differing += 1
                    continue
                }
                if abs(a.redComponent - b.redComponent) > 0.02
                    || abs(a.greenComponent - b.greenComponent) > 0.02
                    || abs(a.blueComponent - b.blueComponent) > 0.02
                    || abs(a.alphaComponent - b.alphaComponent) > 0.02 {
                    differing += 1
                }
            }
        }
        return Double(differing) / Double(total)
    }
}

extension XCTestCase {
    func assertViewSnapshot<V: View>(
        of view: V,
        size: CGSize,
        appearance: NSAppearance? = nil,
        named: String,
        file: StaticString = #filePath,
        line: UInt = #line
    ) {
        let testName = String(describing: type(of: self))
        let (rendered, scale) = SnapshotLite.render(view, size: size, appearance: appearance)
        let baselineURL = SnapshotLite.baselineURL(testName: testName, named: named, backingScale: scale)

        let reference = baselineURL.deletingPathExtension().lastPathComponent
        let failureURL = baselineURL.deletingLastPathComponent().appendingPathComponent("\(reference)-failed.png")
        guard let baseline = NSImage(contentsOf: baselineURL),
              let differing = SnapshotLite.fractionOfDifferingPixels(rendered, baseline) else {
            try? SnapshotLite.pngData(rendered)?.write(to: failureURL)
            XCTFail("Missing or incompatible baseline. Review \(failureURL.path).", file: file, line: line)
            return
        }

        let tolerance = 1 - SnapshotLite.precision
        if differing > tolerance {
            let data = SnapshotLite.pngData(rendered)
            try? data?.write(to: failureURL)
            XCTFail(
                "Snapshot \"\(reference)\" at \(scale)× backing scale does not match baseline (\(String(format: "%.2f", differing * 100))% pixels differ). Rendered image saved to \(failureURL.path).",
                file: file,
                line: line
            )
        }
    }
}
#endif
