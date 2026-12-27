import SwiftUI

struct AppTheme {
    // Follow the system accent on both platforms, including increased contrast.
    static var brand: Color { .accentColor }

    static func pageBackground(_ scheme: ColorScheme) -> Color {
        #if os(macOS)
        Color(nsColor: .windowBackgroundColor)
        #else
        Color(uiColor: .systemBackground)
        #endif
    }

    static func underPageBackground(_ scheme: ColorScheme) -> Color {
        #if os(macOS)
        Color(nsColor: .underPageBackgroundColor)
        #else
        Color(uiColor: .systemGroupedBackground)
        #endif
    }

    static func controlBackground(_ scheme: ColorScheme) -> Color {
        #if os(macOS)
        Color(nsColor: .controlBackgroundColor)
        #else
        Color(uiColor: .secondarySystemGroupedBackground)
        #endif
    }

    static func cardBackground(_ scheme: ColorScheme) -> Color {
        switch scheme {
        case .light:
            return Color.white.opacity(0.9)
        case .dark:
            return Color.black.opacity(0.2)
        @unknown default:
            return Color.white.opacity(0.9)
        }
    }

    static func surfaceBackground(_ scheme: ColorScheme) -> Color {
        switch scheme {
        case .light:
            #if os(macOS)
            return Color(nsColor: .windowBackgroundColor)
            #else
            return Color(uiColor: .systemBackground)
            #endif
        case .dark:
            #if os(macOS)
            return Color(nsColor: .underPageBackgroundColor)
            #else
            return Color(uiColor: .secondarySystemBackground)
            #endif
        @unknown default:
            #if os(macOS)
            return Color(nsColor: .windowBackgroundColor)
            #else
            return Color(uiColor: .systemBackground)
            #endif
        }
    }

    static func border(_ scheme: ColorScheme) -> Color {
        switch scheme {
        case .light:
            return Color.black.opacity(0.12)
        case .dark:
            return Color.white.opacity(0.12)
        @unknown default:
            return Color.black.opacity(0.12)
        }
    }
}
