// A disposable test host. Ask the real Sparkle parser about an update without installing it.
import AppKit
import Sparkle

final class Probe: NSObject, SPUUpdaterDelegate {
  func updater(_ updater: SPUUpdater, didFindValidUpdate item: SUAppcastItem) {
    print("update", item.versionString, item.fileURL?.lastPathComponent ?? "missing")
    exit(0)
  }

  func updater(_ updater: SPUUpdater, didAbortWithError error: Error) {
    let failure = error as NSError
    print("rejected", failure.code, failure, failure.userInfo[NSUnderlyingErrorKey] ?? "")
    exit(1)
  }

  func updaterDidNotFindUpdate(_ updater: SPUUpdater, error: Error) {
    print("current")
    exit(0)
  }
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let probe = Probe()
let controller = SPUStandardUpdaterController(
  startingUpdater: false, updaterDelegate: probe, userDriverDelegate: nil)
try controller.updater.start()
controller.updater.checkForUpdateInformation()
app.run()
