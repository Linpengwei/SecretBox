import Foundation

/// Uniformly sample 24 printable characters using the system RNG. Retry a
/// candidate if a site requiring all four common character classes would
/// reject it. Generation has no clipboard, storage or network side effects.
nonisolated enum PasswordGenerator {
    static func generate() -> String {
        let classes = ["abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "0123456789", "!@#$%*-_+=?"]
        let alphabet = Array(classes.joined())
        var random = SystemRandomNumberGenerator()
        while true {
            let candidate = String((0..<24).map { _ in alphabet.randomElement(using: &random)! })
            if classes.allSatisfy({ candidate.rangeOfCharacter(from: CharacterSet(charactersIn: $0)) != nil }) {
                return candidate
            }
        }
    }
}
