import CryptoKit
import Foundation

/// AES-256-GCM as on the computer (app/gd/sync.py): nonce, ciphertext, tag; the purpose is authenticated with them.
enum Sealed {
    static func seal(_ body: [String: Any], _ key: SymmetricKey, _ purpose: String) throws -> Data {
        let box = try AES.GCM.seal(JSONSerialization.data(withJSONObject: body), using: key, authenticating: Data(purpose.utf8))
        guard let all = box.combined else { throw LinkError.server }
        return all
    }

    static func open(_ data: Data, _ key: SymmetricKey, _ purpose: String) throws -> Data {
        try AES.GCM.open(AES.GCM.SealedBox(combined: data), using: key, authenticating: Data(purpose.utf8))
    }

    static let alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

    static func clean(_ code: String) -> String { code.uppercased().filter { alphabet.contains($0) } }

    static func codeKey(_ code: String) -> SymmetricKey {
        SymmetricKey(data: SHA256.hash(data: Data("gradal-desktop-pair:\(clean(code))".utf8)))
    }
}
