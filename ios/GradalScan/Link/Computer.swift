import CryptoKit
import Foundation
import os
import UIKit

enum LinkError: LocalizedError {
    case notFound, badCode, removed, badText, server

    var errorDescription: String? {
        switch self {
        case .notFound: return tr("لم أجد الكمبيوتر. افتح Gradal Desktop فيه، وتأكد أن الجوال والكمبيوتر على شبكة Wi-Fi نفسها.",
                                  "Computer not found. Open Gradal Desktop on it, and make sure both are on the same Wi-Fi.")
        case .badCode: return tr("الرمز غير صحيح أو انتهى وقته. اطلب رمزًا جديدًا من الكمبيوتر.",
                                 "The code is wrong or has expired. Ask the computer for a new one.")
        case .removed: return tr("أُلغي ربط هذا الجوال من الكمبيوتر. اربطه من جديد.",
                                 "This phone was removed on the computer. Link it again.")
        case .badText: return tr("هذا ليس رمز ربط من Gradal Desktop.", "This is not a link code from Gradal Desktop.")
        case .server: return tr("رد الكمبيوتر غير مفهوم. حدّث التطبيقين ثم حاول من جديد.",
                                "The computer's reply was not understood. Update both apps and try again.")
        }
    }
}

/// The computer this phone is linked with, and the key only the two of them know.
struct Computer: Codable, Equatable {
    var deviceId: String
    var key: Data
    var id: String
    var name: String
    var hosts: [String]
    var port: Int
    var lastSync = ""
}

/// What the QR code says: gradal://link?h=<addresses>&p=<port>&c=<code>
struct Invitation {
    var hosts: [String] = []
    var port = 47815
    var code: String

    init(_ text: String) throws {
        if let u = URLComponents(string: text), u.scheme == "gradal", u.host == "link" {
            func value(_ name: String) -> String { u.queryItems?.first { $0.name == name }?.value ?? "" }
            hosts = value("h").split(separator: ",").map(String.init).filter(Network.isPrivate)
            port = Int(value("p")) ?? 47815
            code = Sealed.clean(value("c"))
        } else {
            // typed by hand: the code, with or without the computer's address before it
            let address = /\d{1,3}(\.\d{1,3}){3}/
            hosts = text.matches(of: address).map { String($0.output.0) }.filter(Network.isPrivate)
            code = Sealed.clean(text.replacing(address, with: " "))
        }
        guard code.count == 16, (1024...65535).contains(port) else { throw LinkError.badText }
    }
}

enum Network {
    #if DEBUG
    private static let trace = Logger(subsystem: "gradal-net", category: "link")
    #endif
    private static let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.waitsForConnectivity = false
        c.timeoutIntervalForRequest = 60
        c.httpMaximumConnectionsPerHost = 2
        c.connectionProxyDictionary = [:]
        return URLSession(configuration: c)
    }()

    static func isPrivate(_ host: String) -> Bool {
        let p = host.split(separator: ".").compactMap { Int($0) }
        guard p.count == 4, p.allSatisfy({ (0...255).contains($0) }) else { return false }
        return p[0] == 10 || (p[0] == 192 && p[1] == 168) || (p[0] == 172 && (16...31).contains(p[1])) || p[0] == 127
    }

    /// The phone's own addresses on its networks.
    static func own() -> [String] {
        var out: [String] = [], list: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&list) == 0 else { return [] }
        defer { freeifaddrs(list) }
        var next = list
        while let item = next {
            next = item.pointee.ifa_next
            guard let address = item.pointee.ifa_addr, address.pointee.sa_family == UInt8(AF_INET) else { continue }
            var name = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            guard getnameinfo(address, socklen_t(address.pointee.sa_len), &name, socklen_t(name.count), nil, 0, NI_NUMERICHOST) == 0 else { continue }
            let host = String(cString: name)
            if isPrivate(host), !host.hasPrefix("127."), String(cString: item.pointee.ifa_name).hasPrefix("en") { out.append(host) }
        }
        return out
    }

    private static func isGradal(_ host: String, _ port: Int, _ id: String?, _ seconds: Double) async -> Bool {
        guard let url = URL(string: "http://\(host):\(port)/hello") else { return false }
        let began = Date.now, data: Data
        do { (data, _) = try await session.data(for: URLRequest(url: url, timeoutInterval: seconds)) } catch {
            #if DEBUG
            if host == "127.0.0.1" { trace.log("\(host, privacy: .public) after \(Date.now.timeIntervalSince(began)) s of \(seconds): \((error as NSError).code)") }
            #endif
            return false
        }
        guard let hello = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              hello["app"] as? String == "gradal-desktop" else { return false }
        return id == nil || hello["id"] as? String == id
    }

    private static func first(_ hosts: [String], _ port: Int, _ id: String?, _ seconds: Double) async -> String? {
        await withTaskGroup(of: String?.self) { group in
            for h in hosts { group.addTask { await isGradal(h, port, id, seconds) ? h : nil } }
            for await found in group where found != nil {
                group.cancelAll()
                return found
            }
            return nil
        }
    }

    /// The computer's address. While linking, the phone keeps looking for `patience` seconds and three rounds: the computer may be busy, and
    /// the teacher may still be reading iOS's question about the local network.
    static func find(_ known: [String], port: Int, id: String?, patience: Double = 0) async -> String? {
        let end = Date.now.addingTimeInterval(patience)
        var seconds = 3.0, rounds = patience > 0 ? 3 : 1
        while true {
            #if DEBUG
            trace.log("looking, own addresses \(own().joined(separator: ","), privacy: .public)")
            #endif
            if let host = await look(known, port, id, seconds) { return host }
            rounds -= 1
            guard Date.now < end || rounds > 0, !Task.isCancelled else { return nil }
            seconds = 8
            try? await Task.sleep(for: .seconds(1))
        }
    }

    /// The known addresses first, then every address of the phone's own network.
    private static func look(_ known: [String], _ port: Int, _ id: String?, _ seconds: Double) async -> String? {
        var start = known
        #if targetEnvironment(simulator)
        start.append("127.0.0.1")
        #endif
        if let host = await first(start, port, id, seconds) { return host }
        for mine in own() {
            let base = mine.split(separator: ".").prefix(3).joined(separator: ".")
            let all = (1...254).map { "\(base).\($0)" }.filter { $0 != mine }
            for i in stride(from: 0, to: all.count, by: 64) {
                if let host = await first(Array(all[i..<min(i + 64, all.count)]), port, id, 1.5) { return host }
            }
        }
        return nil
    }

    static func post(_ host: String, _ port: Int, _ path: String, _ body: Data, device: String? = nil) async throws -> Data {
        guard let url = URL(string: "http://\(host):\(port)/\(path)") else { throw LinkError.notFound }
        var request = URLRequest(url: url, timeoutInterval: 60)
        request.httpMethod = "POST"
        request.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        if let device { request.setValue(device, forHTTPHeaderField: "x-device") }
        guard let (data, reply) = try? await session.upload(for: request, from: body) else { throw LinkError.notFound }
        let status = (reply as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 { throw path == "pair" ? LinkError.badCode : LinkError.removed }
        guard status == 200 else { throw LinkError.server }
        return data
    }
}

extension Computer {
    /// Links this phone: the code from the computer's screen seals the request, and the reply brings this phone's own key.
    @MainActor
    static func link(_ invitation: Invitation) async throws -> Computer {
        guard let host = await Network.find(invitation.hosts, port: invitation.port, id: nil, patience: 25) else { throw LinkError.notFound }
        let device = UUID().uuidString.lowercased(), secret = Sealed.codeKey(invitation.code)
        let body = try Sealed.seal(["deviceId": device, "name": UIDevice.current.name], secret, "pair")
        let sealed = try await Network.post(host, invitation.port, "pair", body)
        guard let plain = try? Sealed.open(sealed, secret, "pair-reply"),
              let reply = try? JSONSerialization.jsonObject(with: plain) as? [String: Any],
              let key = (reply["key"] as? String).flatMap({ Data(base64Encoded: $0) }), key.count == 32,
              let id = reply["id"] as? String else { throw LinkError.server }
        return Computer(deviceId: device, key: key, id: id, name: reply["name"] as? String ?? "", hosts: [host] + invitation.hosts.filter { $0 != host },
                        port: invitation.port)
    }

    /// One sealed question to the computer. `host` is found once per sync.
    func ask(_ host: String, _ body: [String: Any]) async throws -> Data {
        let secret = SymmetricKey(data: key)
        let reply = try await Network.post(host, port, "m", Sealed.seal(body, secret, "\(deviceId):request"), device: deviceId)
        guard let plain = try? Sealed.open(reply, secret, "\(deviceId):reply") else { throw LinkError.server }
        return plain
    }
}
