import AppKit
import Sparkle

/// Only the native app menu can start an update. The web editor has no update bridge.
@MainActor
final class Updates: NSObject, SPUUpdaterDelegate, NSMenuItemValidation {
  private let canRestart: () -> Bool
  private lazy var controller = SPUStandardUpdaterController(
    startingUpdater: true, updaterDelegate: self, userDriverDelegate: nil)
  private var checking = false
  private let releases = URL(string: "https://github.com/gerin98/kittiwake/releases/latest")!

  init(menu: NSMenu, canRestart: @escaping () -> Bool) {
    self.canRestart = canRestart
    super.init()
    let check = menu.addItem(withTitle: "Check for Updates…", action: #selector(checkNow), keyEquivalent: "")
    check.target = self
    let auto = menu.addItem(
      withTitle: "Automatically Check for Updates", action: #selector(toggleAutomatic), keyEquivalent: "")
    auto.target = self
    _ = controller
  }

  func validateMenuItem(_ item: NSMenuItem) -> Bool {
    if item.action == #selector(toggleAutomatic) {
      item.state = controller.updater.automaticallyChecksForUpdates ? .on : .off
      return !checking
    }
    return !checking && controller.updater.canCheckForUpdates
  }

  @objc private func toggleAutomatic(_ sender: NSMenuItem) {
    controller.updater.automaticallyChecksForUpdates.toggle()
  }

  @objc private func checkNow(_ sender: NSMenuItem) {
    guard !checking, controller.updater.canCheckForUpdates,
      let feed = controller.updater.feedURL else { return }
    checking = true
    sender.title = "Checking for Updates…"
    Task {
      defer {
        checking = false
        sender.title = "Check for Updates…"
      }
      // A private release returns 404 outside the user's browser. No GitHub credentials
      // are read here. Sparkle itself fetches and verifies the signed feed and DMG.
      var request = URLRequest(url: feed, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
      request.httpMethod = "HEAD"
      let session = URLSession(configuration: .ephemeral)
      defer { session.invalidateAndCancel() }
      do {
        let (_, response) = try await session.data(for: request)
        if let http = response as? HTTPURLResponse, [401, 403, 404].contains(http.statusCode) {
          let alert = NSAlert()
          alert.messageText = "Check GitHub for updates"
          let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? ""
          alert.informativeText = "You’re running Kittiwake \(version). The update feed isn’t publicly available. Open the latest release in your browser and sign in to GitHub if needed."
          alert.addButton(withTitle: "Open GitHub")
          alert.addButton(withTitle: "Cancel")
          if alert.runModal() == .alertFirstButtonReturn { NSWorkspace.shared.open(releases) }
          return
        }
      } catch {
        let alert = NSAlert()
        alert.messageText = "Couldn’t check for updates"
        alert.informativeText = "Check your internet connection and try again."
        alert.runModal()
        return
      }
      controller.checkForUpdates(sender)
    }
  }

  func updaterShouldRelaunchApplication(_ updater: SPUUpdater) -> Bool {
    // A draft may have changed during the download. Veto the install before handing
    // off to Sparkle. Normal Quit still uses the editor's own close confirmation.
    if canRestart() { return true }
    let alert = NSAlert()
    alert.messageText = "Finish editing before updating"
    alert.informativeText = "Wait for any save to finish, then save or discard your changes and check for updates again."
    alert.runModal()
    return false
  }
}
