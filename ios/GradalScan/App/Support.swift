import Foundation

/// The support page, told which app, version and language it is opened from. Nothing else is sent.
enum Support {
    static var url: URL {
        var page = URLComponents(string: "https://ibnkabed-support.pages.dev/")!
        page.queryItems = [
            URLQueryItem(name: "app", value: "gradal-scan"),
            URLQueryItem(name: "v", value: Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""),
            URLQueryItem(name: "os", value: "ios"),
            URLQueryItem(name: "lang", value: Lang.current),
        ]
        return page.url!
    }
}
