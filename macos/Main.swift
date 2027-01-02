import AppKit
import CryptoKit
import WebKit

private let checkUI = CommandLine.arguments.contains("--check-ui")
private let checkProfileTools = checkUI && CommandLine.arguments.contains("--check-profile-tools")
private let inventoryKinds = ["mcps", "skills", "plugins"]
private let inventoryChecks = inventoryKinds.filter {
  checkUI && CommandLine.arguments.contains("--check-" + $0)
}

private let resources = Bundle.main.resourceURL!
private let page = resources.appendingPathComponent("web/index.html").absoluteURL
private let backendDirectory = resources.appendingPathComponent("backend")
private let editorPath = backendDirectory.appendingPathComponent("editor.py").path

// A role path or MCP key can exist in multiple Codex homes. Keep the default preference
// keys stable and give alternate homes separate keys without storing their paths.
private let codexHomePath: String = {
  let environment = ProcessInfo.processInfo.environment
  let configured = environment["CODEX_HOME"] ?? ""
  let fallback = (environment["HOME"] ?? FileManager.default.homeDirectoryForCurrentUser.path) + "/.codex"
  let path = ((configured.isEmpty ? fallback : configured) as NSString).expandingTildeInPath
  return URL(fileURLWithPath: path).resolvingSymlinksInPath().standardizedFileURL.path
}()
private let homeID = "." + Data(SHA256.hash(data: Data(codexHomePath.utf8))).base64EncodedString()
private let delegationSetupKey = "delegationSetup" + homeID
private let homeSuffix: String = {
  let standard = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".codex")
  return codexHomePath == standard.resolvingSymlinksInPath().standardizedFileURL.path ? "" : homeID
}()

private enum Theme: String {
  case system, light, dark

  var appearance: NSAppearance? {
    switch self {
    case .system: return nil
    case .light: return NSAppearance(named: .aqua)
    case .dark: return NSAppearance(named: .darkAqua)
    }
  }
}

final class Editor: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate,
  NSWindowDelegate
{
  private var window: NSWindow!
  private var windowClosed = false
  private var updates: Updates?
  private var view: WKWebView?
  private var dirty = false
  private var pending: String?
  private var loadingInventories = [String: Int]()
  private let inventoryQueue: OperationQueue = {
    let queue = OperationQueue()
    queue.maxConcurrentOperationCount = 4
    queue.qualityOfService = .userInitiated
    return queue
  }()
  private var personalSkillFiles = [String: String]()
  private var serverIdentities = [String: String]()
  private var skillIdentities = [String: (preference: String, source: String)]()
  private let skillGroupNames: Set<String> = ["personal", "custom", "plugins", "builtin", "other"]
  private var serverFiles = [String: Set<String>]()
  private var specialistSources = Set<String>()
  private var profileNames = Set<String>()
  private var profileOptions: [String: [String: String]] {
    get { UserDefaults.standard.dictionary(forKey: "profileOptions" + homeSuffix) as? [String: [String: String]] ?? [:] }
    set { UserDefaults.standard.set(newValue, forKey: "profileOptions" + homeSuffix) }
  }
  private var roleBadges: [String: [String: String]] {
    get {
      (UserDefaults.standard.dictionary(forKey: "roleBadges" + homeSuffix) ?? [:]).compactMapValues {
        $0 as? [String: String]
      }
    }
    set { UserDefaults.standard.set(newValue, forKey: "roleBadges" + homeSuffix) }
  }
  // Groups are app preferences. Server keys stay stable across updates and enabled changes.
  // WebKit checks can round-trip confirmed moves without writing macOS preferences.
  private var testMcpKeys = Set<String>()
  private var testSkillGroups = [String: String]()
  private var customMcpKeys: Set<String> {
    get {
      if checkUI { return testMcpKeys }
      return Set(UserDefaults.standard.stringArray(forKey: "customMcpKeys" + homeSuffix) ?? [])
    }
    set {
      if checkUI { testMcpKeys = newValue }
      else { UserDefaults.standard.set(newValue.sorted(), forKey: "customMcpKeys" + homeSuffix) }
    }
  }
  private var skillGroups: [String: String] {
    get {
      if checkUI { return testSkillGroups }
      return UserDefaults.standard.dictionary(forKey: "skillGroups" + homeSuffix) as? [String: String] ?? [:]
    }
    set {
      if checkUI { testSkillGroups = newValue }
      else { UserDefaults.standard.set(newValue, forKey: "skillGroups" + homeSuffix) }
    }
  }
  private var startupTimeout: Timer?
  private var theme =
    Theme(rawValue: UserDefaults.standard.string(forKey: "appearance") ?? "") ?? .system
  private let queue = DispatchQueue(label: "profiles.backend")

  func applicationDidFinishLaunching(_ notification: Notification) {
    NSApp.appearance = theme.appearance
    let menu = NSMenu()
    let appMenu = NSMenu()
    appMenu.addItem(
      withTitle: "About Kittiwake", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)),
      keyEquivalent: "")
    if !checkUI {
      updates = Updates(menu: appMenu) { [weak self] in
        guard let self else { return false }
        return !self.dirty && !self.writingSettings
      }
    }
    appMenu.addItem(.separator())
    let settings = appMenu.addItem(
      withTitle: "Settings…", action: #selector(showSettings), keyEquivalent: ",")
    settings.target = self
    appMenu.addItem(.separator())
    let source = appMenu.addItem(
      withTitle: "Show Source in Finder", action: #selector(showSource), keyEquivalent: "")
    source.target = self
    appMenu.addItem(.separator())
    appMenu.addItem(
      withTitle: "Quit Kittiwake", action: #selector(NSApplication.terminate(_:)),
      keyEquivalent: "q")
    let appItem = NSMenuItem()
    menu.addItem(appItem)
    appItem.submenu = appMenu
    let edit = NSMenu(title: "Edit")
    for (title, key, selector) in [
      ("Cut", "x", "cut:"), ("Copy", "c", "copy:"), ("Paste", "v", "paste:"),
      ("Select All", "a", "selectAll:"),
    ] {
      edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key)
    }
    let editItem = NSMenuItem()
    menu.addItem(editItem)
    editItem.submenu = edit
    NSApp.mainMenu = menu
    window = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 1070, height: 800),
      styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false
    )
    // Swift owns this window through shutdown. AppKit must not also release it on close.
    window.isReleasedWhenClosed = false
    window.title = "Kittiwake"
    window.minSize = NSSize(width: 900, height: 600)
    if checkUI { window.setFrame(NSRect(origin: .zero, size: window.minSize), display: false) }
    window.delegate = self
    window.center()
    loadEditor()
    if !checkUI {
      window.makeKeyAndOrderFront(nil)
      NSApp.activate(ignoringOtherApps: true)
    }
  }

  @objc private func showSettings() {
    guard startupTimeout == nil, pending == nil else { return }
    view?.evaluateJavaScript("window.showSettings()")
  }

  @objc private func showSource() {
    let manager = FileManager.default
    var folders = [Bundle.main.bundleURL.deletingLastPathComponent()]
    if let support = manager.urls(for: .applicationSupportDirectory, in: .userDomainMask).first,
      let installedFrom = try? String(
        contentsOf: support.appendingPathComponent("Kittiwake/Source.txt"), encoding: .utf8),
      installedFrom.hasPrefix("/") {
      folders.append(URL(fileURLWithPath: installedFrom, isDirectory: true))
    }
    let project = folders.first { folder in
      ["macos/Main.swift", "backend/editor.py", "web/index.html", "build"].allSatisfy {
        manager.isReadableFile(atPath: folder.appendingPathComponent($0).path)
      }
    }
    NSWorkspace.shared.open(project ?? resources)
  }

  @objc private func loadEditor() {
    let config = WKWebViewConfiguration()
    config.userContentController.add(self, name: "profiles")
    config.userContentController.addUserScript(
      WKUserScript(
        source: "window.initialTheme = '\(theme.rawValue)'",
        injectionTime: .atDocumentStart, forMainFrameOnly: true))
    config.websiteDataStore = .nonPersistent()
    let web = WKWebView(frame: .zero, configuration: config)
    web.navigationDelegate = self
    view = web
    window.contentView = web
    window.isDocumentEdited = false
    dirty = false
    pending = nil
    loadingInventories.removeAll()
    serverIdentities.removeAll()
    personalSkillFiles.removeAll()
    skillIdentities.removeAll()
    serverFiles.removeAll()
    specialistSources.removeAll()
    guard FileManager.default.isReadableFile(atPath: page.path) else {
      return fail("The app is missing its index.html file. Rebuild the app from source.")
    }
    startupTimeout = Timer.scheduledTimer(withTimeInterval: 15, repeats: false) { [weak self] _ in
      self?.fail("The editor did not finish loading. Check that Codex is installed and try again.")
    }
    web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
  }

  private func fail(_ reason: String) {
    if checkUI {
      fputs("Editor check failed. \(reason)\n", stderr)
      exit(1)
    }
    startupTimeout?.invalidate()
    startupTimeout = nil
    view?.navigationDelegate = nil
    view?.configuration.userContentController.removeScriptMessageHandler(forName: "profiles")
    view = nil
    let container = NSView()
    let heading = NSTextField(labelWithString: "Couldn’t load Kittiwake")
    heading.font = .systemFont(ofSize: 20, weight: .semibold)
    let detail = NSTextField(wrappingLabelWithString: reason)
    detail.alignment = .center
    detail.textColor = .secondaryLabelColor
    detail.preferredMaxLayoutWidth = 480
    let retry = NSButton(title: "Try again", target: self, action: #selector(loadEditor))
    retry.keyEquivalent = "\r"
    let stack = NSStackView(views: [heading, detail, retry])
    stack.orientation = .vertical
    stack.alignment = .centerX
    stack.spacing = 14
    stack.translatesAutoresizingMaskIntoConstraints = false
    container.addSubview(stack)
    NSLayoutConstraint.activate([
      stack.centerXAnchor.constraint(equalTo: container.centerXAnchor),
      stack.centerYAnchor.constraint(equalTo: container.centerYAnchor),
      detail.widthAnchor.constraint(lessThanOrEqualToConstant: 480),
    ])
    window.contentView = container
  }

  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    // Bundle URLs may retain a base URL. WebKit sends a fully resolved URL for the same file.
    let allowed =
      action.targetFrame?.isMainFrame == true
      && action.request.url?.absoluteString == page.absoluteString
    decisionHandler(allowed ? .allow : .cancel)
    if !allowed && webView === view && startupTimeout != nil {
      fail("WebKit could not open the bundled editor page.")
    }
  }

  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) {
    if webView === view { fail("WebKit couldn’t open the bundled editor page. Try reopening the app.") }
  }

  func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
    if webView === view { fail("WebKit couldn’t load the editor. Try reopening the app.") }
  }

  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
    if webView === view {
      fail("WebKit stopped unexpectedly. Reload the editor to see the saved settings.")
    }
  }

  private var writingSettings: Bool {
    pending == "firstLaunch" || pending == "save" || pending == "undo" || pending == "clearUndo"
  }

  private func canClose() -> Bool {
    if writingSettings { return false }
    guard dirty else { return true }
    let alert = NSAlert()
    alert.messageText = "Discard unsaved changes?"
    alert.addButton(withTitle: "Keep editing")
    alert.addButton(withTitle: "Discard")
    return alert.runModal() == .alertSecondButtonReturn
  }

  func windowShouldClose(_ sender: NSWindow) -> Bool { canClose() }

  func windowWillClose(_ notification: Notification) {
    windowClosed = true
    startupTimeout?.invalidate()
  }

  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    // A last-window close already checked for edits. Direct Quit must check even when hidden.
    if windowClosed { return .terminateNow }
    return canClose() ? .terminateNow : .terminateCancel
  }

  // AppKit can also ask when the last window is just ordered offscreen.
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { windowClosed }

  private func finishUICheck() {
    guard pending == nil, !dirty else { return fail("The editor still has pending changes.") }
    guard !window.isReleasedWhenClosed else { return fail("Closing would over-release the window.") }
    window.performClose(nil)
    Timer.scheduledTimer(withTimeInterval: 4, repeats: false) { _ in
      self.fail("AppKit did not complete the termination check.")
    }
    // An offscreen window doesn't trigger automatic quit. Let the close event drain first.
    Timer.scheduledTimer(withTimeInterval: 0.1, repeats: false) { [weak window] _ in
      guard self.windowClosed, window != nil else { return self.fail("The window did not close safely.") }
      print("Window closed cleanly. Checking normal app termination.")
      NSApp.terminate(nil)
    }
  }

  func userContentController(
    _ userContentController: WKUserContentController, didReceive message: WKScriptMessage
  ) {
    guard let web = view, message.webView === web, message.frameInfo.isMainFrame,
      let body = message.body as? [String: Any],
      let action = body["action"] as? String
    else { return }
    if action == "dirty" {
      dirty = body["value"] as? Bool ?? false
      window.isDocumentEdited = dirty
      return
    }
    if action == "theme" {
      guard let value = body["value"] as? String, let choice = Theme(rawValue: value) else {
        return
      }
      theme = choice
      NSApp.appearance = choice.appearance
      if !checkUI { UserDefaults.standard.set(value, forKey: "appearance") }
      return
    }
    if inventoryKinds.contains(action) || action == "catalog" {
      let catalog = action == "catalog"
      guard let id = body["id"] as? Int,
        let kind = (catalog ? body["kind"] as? String : action), inventoryKinds.contains(kind)
      else { return }
      loadInventory(id, kind: kind, catalog: catalog, scope: body["scope"] as? String ?? "", in: web)
      return
    }
    if action == "overview" {
      guard let id = body["id"] as? Int, let scope = body["scope"] as? String,
        let kind = body["kind"] as? String, inventoryKinds.contains(kind)
      else { return }
      loadOverview(id, kind: kind, scope: scope, in: web)
      return
    }
    if action == "skillGroup" {
      guard loadingInventories["catalog.skills"] == nil,
        let key = body["key"] as? String, let identity = skillIdentities[key],
        let group = body["group"] as? String, skillGroupNames.contains(group)
      else { return }
      // Moving back to the original source restores automatic grouping.
      skillGroups[identity.preference] = group == identity.source ? nil : group
      return
    }
    if action == "mcpGroup" {
      guard loadingInventories["catalog.mcps"] == nil,
        let key = body["key"] as? String, let preference = serverIdentities[key],
        let group = body["group"] as? String, group == "custom" || group == "installed"
      else { return }
      if group == "custom" { customMcpKeys.insert(preference) }
      else { customMcpKeys.remove(preference) }
      return
    }
    if checkUI && action != "load" { return fail("Unexpected action during the read-only check.") }
    if action == "subagentGuide" {
      NSWorkspace.shared.open(URL(string: "https://learn.chatgpt.com/docs/agent-configuration/subagents?surface=cli")!)
      return
    }
    if action == "profileOptions" {
      guard let name = body["name"] as? String, profileNames.contains(name),
        let options = body["options"] as? [String: String],
        Set(options.keys).isSubset(of: ["icon", "color", "flags"]),
        options["flags"].map({ $0.utf16.count <= 1024 && $0.rangeOfCharacter(from: .controlCharacters) == nil }) ?? true,
        [options["icon"], options["color"]].compactMap({ $0 }).allSatisfy({
          $0.range(of: "^[a-z]{1,24}$", options: .regularExpression) != nil
        })
      else { return }
      profileOptions[name] = options.isEmpty ? nil : options
      return
    }
    if action == "roleBadge" {
      guard let source = body["source"] as? String, specialistSources.contains(source),
        let icon = body["icon"] as? String, let color = body["color"] as? String,
        [icon, color].allSatisfy({ $0.range(of: "^[a-z]{1,24}$", options: .regularExpression) != nil })
      else { return }
      roleBadges[source] = ["icon": icon, "color": color]
      return
    }
    if action == "revealSkill" || action == "revealMcp" {
      let skill = action == "revealSkill"
      let key = body["key"] as? String ?? ""
      guard let path = body["path"] as? String,
        skill ? personalSkillFiles[key] == path : serverFiles[key]?.contains(path) == true,
        (try? URL(fileURLWithPath: path).resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
      else {
        web.evaluateJavaScript(skill
          ? "notify('Skill file unavailable. Refresh Skills and try again.')"
          : "notify('File unavailable. Refresh MCPs and try again.')")
        return
      }
      NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
      return
    }
    if action == "copy", let command = body["text"] as? String {
      NSPasteboard.general.clearContents()
      NSPasteboard.general.setString(command, forType: .string)
      return
    }
    guard pending == nil, action != "firstLaunch" else { return }
    // Only a normal app startup can install the rule. Reload and the installer's
    // read-only WebKit checks must never restore a rule someone removed.
    let setup = action == "load" && startupTimeout != nil && !checkUI
      && !UserDefaults.standard.bool(forKey: delegationSetupKey)
    let request = setup ? ["action": "firstLaunch"] : body
    guard let input = try? JSONSerialization.data(withJSONObject: request) else { return }
    pending = setup ? "firstLaunch" : action
    queue.async {
      let response = backend(input, path: editorPath)
      DispatchQueue.main.async {
        // A failed WebKit view may be gone by the time its file operation finishes.
        guard let current = self.view else {
          self.pending = nil
          return
        }
        guard current === web else { return }
        self.pending = nil
        self.display(response, in: web)
      }
    }
  }

  // A comparison must never replace an editing tab's list, grouping keys or Finder permissions.
  private func loadOverview(_ id: Int, kind: String, scope: String, in web: WKWebView) {
    let input = try? JSONSerialization.data(withJSONObject: ["action": kind, "scope": scope, "details": false])
    DispatchQueue.global(qos: .userInitiated).async {
      let response = backend(input ?? Data(), path: editorPath)
      DispatchQueue.main.async {
        guard self.view === web else { return }
        web.callAsyncJavaScript(
          "window.receiveOverview(id, JSON.parse(response))",
          arguments: ["id": id, "response": response], in: nil, in: .page
        ) { result in
          if case .failure = result, self.view === web {
            web.evaluateJavaScript("window.receiveOverview(\(id), {error:'Couldn’t display the list. Try again.'})")
          }
        }
      }
    }
  }

  private func loadInventory(_ id: Int, kind: String, catalog: Bool, scope: String, in web: WKWebView) {
    let channel = catalog ? "catalog." + kind : kind
    loadingInventories[channel] = id
    let message = catalog ? ["action": "catalog", "kind": kind] : ["action": kind, "scope": scope]
    let input = try? JSONSerialization.data(withJSONObject: message)
    inventoryQueue.addOperation {
      let response = backend(input ?? Data(), path: editorPath)
      let payload = try? JSONSerialization.jsonObject(with: Data(response.utf8)) as? [String: Any]
      let skills = payload?["skills"] as? [[String: Any]]
      let servers = payload?["mcps"] as? [[String: Any]]
      DispatchQueue.main.async {
        // Only the latest request in this view may install group or Finder permissions.
        guard self.view === web, self.loadingInventories[channel] == id else { return }
        self.loadingInventories[channel] = nil
        var skillGroups = [String: String]()
        var customKeys = [String]()
        if kind == "mcps" {
          var identities = [String: String]()
          var files = [String: Set<String>]()
          for server in servers ?? [] {
            guard let key = server["key"] as? String, !key.isEmpty else { continue }
            identities[key] = server["groupKey"] as? String ?? key
            if catalog, let locations = server["locations"] as? [[String: String]] {
              files[key] = Set(locations.compactMap { $0["path"] }.filter { $0.hasPrefix("/") })
            }
          }
          if catalog {
            self.serverIdentities = identities
            self.serverFiles = files
          }
          customKeys = self.customMcpKeys.intersection(identities.values).sorted()
        } else if kind == "skills" {
          if catalog {
            self.personalSkillFiles.removeAll()
            self.skillIdentities.removeAll()
          }
          let saved = self.skillGroups
          for skill in skills ?? [] {
            guard let key = skill["key"] as? String, !key.isEmpty else { continue }
            if catalog, skill["category"] as? String == "personal", let path = skill["path"] as? String,
              path.hasPrefix("/"), URL(fileURLWithPath: path).lastPathComponent == "SKILL.md" {
              self.personalSkillFiles[key] = path
            }
            guard let preference = skill["groupKey"] as? String, !preference.isEmpty,
              let source = skill["category"] as? String, self.skillGroupNames.contains(source)
            else { continue }
            if catalog { self.skillIdentities[key] = (preference, source) }
            if let group = saved[preference], self.skillGroupNames.contains(group) {
              skillGroups[key] = group
            }
          }
        }
        web.callAsyncJavaScript(
          "window.receiveInventory(id, {...JSON.parse(response), customKeys, skillGroups})",
          arguments: ["response": response, "id": id, "customKeys": customKeys, "skillGroups": skillGroups],
          in: nil, in: .page
        ) { result in
          if case .failure = result, self.view === web {
            web.evaluateJavaScript("window.receiveInventory(\(id), {error:'Couldn’t display the list. Try again.'})")
          }
        }
      }
    }
  }

  private func checkInventories(in web: WKWebView) {
    startupTimeout = Timer.scheduledTimer(withTimeInterval: 65, repeats: false) { _ in
      self.fail("Inventory check timed out.")
    }
    let script = """
      const get = id => document.getElementById(id);
      const ready = node => new Promise(resolve => {
        if (node.getAttribute('aria-busy') === 'false') return resolve();
        const observer = new MutationObserver(() => {
          if (node.getAttribute('aria-busy') !== 'false') return;
          observer.disconnect();
          resolve();
        });
        observer.observe(node, {attributes:true, attributeFilter:['aria-busy']});
      });
      const fits = node => node.scrollWidth <= node.clientWidth + 1;
      const fail = message => { throw new Error(message) };
      const checkBadge = async (container, source) => {
        const badge = container.querySelector('.role-badge');
        const visible = node => node.getBoundingClientRect().width > 0;
        const image = () => [...badge.querySelectorAll('img')].find(img => img.src === source);
        if (source && !image()) await new Promise(resolve => {
          const observer = new MutationObserver(() => { if (image()) finish(); });
          const finish = () => { observer.disconnect(); clearTimeout(timer); resolve(); };
          const timer = setTimeout(finish, 1500);
          observer.observe(badge, {childList:true});
        });
        const shown = [...badge.children].filter(visible);
        if (shown.length !== 1 || shown[0] !== (source ? image() : badge.querySelector('svg')))
          fail('Catalog icon in '+container.id);
      };
      try {
        window.setTheme(profile ? 'dark' : 'light');
        get('plus').click();
        const limit = get('limit').value;
        let changes = 0;
        for (const kind of kinds) {
          const prefix = kind.slice(0,-1);
          get(kind+'Tab').click();
          const results = get(prefix+'Results');
          await ready(results);
          const list = inventories[kind];
          const items = list.items;
          if (!items || list.error) fail(kind+' inventory unavailable');
          if (get(kind).hidden || get(prefix+'Scope')) fail(kind+' tab visibility or scope');
          const rows = results.querySelectorAll('.inventory-row').length;
          if (rows !== items.length) fail(kind+' rendered '+rows+' of '+items.length+' rows');
          for (const node of [get(kind), get('editor')]) {
            if (!fits(node)) fail(kind+' '+node.id+' width '+node.scrollWidth+' exceeds '+node.clientWidth);
          }
          for (const [i,item] of items.entries()) {
            const control = get(prefix+'Switch'+i);
            const row = control?.closest('.inventory-row');
            if (!row || !row.textContent.includes(item.title || item.name)
              || !control.getAttribute('aria-label')?.includes(item.name)
              || control.getAttribute('aria-checked') !== String(item.enabled)
              || control.disabled !== (!item.editable || !!list.issues)
              || (item.plugin && !row.querySelector('.skill-plugin'))
              || (item.disabledByPlugin && !row.textContent.includes('Disabled by plugin'))) fail(kind+' switch');
          }
          get(prefix+'Filter').click();
          for (const group of Object.keys(list.groups)) {
            const button = get(list.filterId(group));
            if (!button) continue;
            button.click();
            if (results.querySelectorAll('.inventory-row').length !== items.filter(s=>list.groupFor(s)===group).length)
              fail(kind+' group');
          }
          get(list.filterId('all')).click();
          const source = get(prefix+'Source');
          if (source) {
            for (const option of [...source.options]) {
              source.value = option.value;
              source.dispatchEvent(new Event('change'));
              if (results.querySelectorAll('.inventory-row').length !== items.filter(s=>list.matchesSource(s)).length)
                fail(kind+' source');
            }
            source.value = 'all';
            source.dispatchEvent(new Event('change'));
          }
          const first = items.findIndex(item => item.editable);
          if (first !== -1 && !list.issues) {
            if (get(prefix+'More'+first)) fail('Unexpected row menu');
            if (kind === 'mcps' && profile && !list.onlyServerBlocker()) {
              get('mcpOnly').click();
              get('onlyServer').value = String(first);
              get('go').click();
              if (items.some((s,i)=>get('mcpSwitch'+i).getAttribute('aria-checked')!==String(i===first)))
                fail('Only this server');
              if (!get('toolDiscard').hidden) get('toolDiscard').click();
            }
            get(prefix+'Switch'+first).click();
            changes++;
            if (get('toolReview').textContent !== 'Review tools ('+changes+')' || get('toolReview').hidden
              || get(kind+'Pending').textContent !== '1' || get('draftMark').hidden) fail(kind+' pending edits');
          }
          const last = get(prefix+'Info'+(items.length-1));
          if (last) {
            last.focus();
            get(kind).scrollTop = get(kind).scrollHeight;
          }
          const scroll = get(kind).scrollTop;
          if (last) last.click();
          else get(kind+'Nav').click();
          await ready(get('catalog'));
          const pane = get('catalogDetails');
          const records = catalog.lists.get(kind);
          if (get('catalog').hidden || !get('editor').hidden || get(kind+'Nav').getAttribute('aria-current') !== 'page'
            || get('draftMark').hidden || records.error && !records.items.length
            || get('catalog').querySelector('[role="switch"], .group-choice, .inherit, .primary')
            || !fits(get('catalog')) || !fits(get('catalogList'))) fail(kind+' catalog layout');
          for (const [i,item] of records.items.entries()) {
            get('catalogItem'+i).click();
            if (!pane.textContent.includes(item.name) || !fits(pane)) fail(kind+' detail');
            const plugin = kind === 'plugins' ? item :
              catalog.lists.get('plugins').providers?.get(pluginName(item));
            const source = profile ? plugin?.iconDark || plugin?.icon : plugin?.icon;
            await Promise.all([checkBadge(get('catalogItem'+i), source), checkBadge(pane, source)]);
            if (kind === 'mcps' && (pane.querySelectorAll('[id^="revealMcp"]').length !== item.locations.length
              || pane.querySelectorAll('[id^="copyMcp"]').length !== item.locations.length+Number(!!item.endpoint)))
              fail('MCP locations');
            if (kind === 'skills' && !!get('revealSkill0') !== (item.category === 'personal' && !!item.path))
              fail('Skill location');
          }
          const edit = get('catalogEdit');
          if (edit.hidden !== (kind === 'plugins')) fail(kind+' edit groups');
          if (!edit.hidden && records.items.length) {
            // Prefer a profile definition whose catalog and preference keys differ.
            const scoped = records.items.findIndex(item => item.profile && item.groupKey);
            if (scoped >= 0) get('catalogItem'+scoped).click();
            edit.click();
            if (!pane.querySelector('.group-choice') || !fits(pane)) fail(kind+' group layout');
            const move = pane.querySelector('.group-choice [aria-pressed="false"]:enabled');
            if (move) {
              move.click();
              if (!get('groupConfirm').open) fail('Missing group confirmation');
              get('groupCancel').click();
              if (profile) {
                const key = catalog.selected.key;
                const destination = move.id.slice((prefix+'Group').length);
                move.click();
                get('groupMove').click();
                edit.click();
                get('catalogRefresh').click();
                await ready(get('catalog'));
                if (catalog.selected?.key !== key || list.groupFor(catalog.selected) !== destination)
                  fail(kind+' group did not survive refresh');
              }
            }
            if (catalog.editing) edit.click();
            if (pane.querySelector('.group-choice')) fail('Did not finish editing groups');
          }
          get('currentNav').click();
          if (get(kind).hidden || get('limit').value !== limit || get(kind).scrollTop !== scroll
            || (last && document.activeElement?.id !== last.id)) fail('Catalog changed the draft or position');
        }
        if (changes) get('toolDiscard').click();
        if (profile && kinds.includes('mcps')) {
          get('overviewNav').click();
          await ready(get('overview'));
          const picker = get('overviewCompare');
          const columns = () => get('overviewHead').querySelectorAll('th').length;
          if (!get('overviewScope').value || !picker.hidden || !get('overviewFilter').hidden
            || columns() !== 3) fail('Single profile overview');
          get('overviewCompareToggle').click();
          if (!picker.offsetWidth || !picker.selectedOptions[0]?.disabled || columns() !== 3)
            fail('Choose a comparison profile');
          picker.value = '';
          picker.dispatchEvent(new Event('change'));
          if (get('overviewFilter').hidden || columns() !== 4) fail('Compare with global defaults');
          for (const name of ['Mcps','Skills','Plugins','Roles']) {
            get('overview'+name).click();
            if (!get('overviewWarning').hidden || !get('overview'+name).querySelector('b')
              || !fits(get('overview'))) fail('Overview '+name);
          }
          get('overviewDifferences').click();
          get('overviewCompareToggle').click();
          if (!picker.hidden || get('overviewDifferences').checked || columns() !== 3)
            fail('Exit profile comparison');
          get('currentNav').click();
        }
        get('agentsTab').click();
        if (get('limit').value !== limit || get('save').hidden) fail('Lost agent edits');
        get('reset').click();
        return '';
      } catch (error) { return error.message; }
      """
    web.callAsyncJavaScript(script, arguments: ["kinds": inventoryChecks, "profile": checkProfileTools],
                            in: nil, in: .page) { result in
      guard self.view === web else { return }
      guard let error = try? result.get() as? String else { return self.fail("Could not check tool views.") }
      if !error.isEmpty { return self.fail("WebKit check failed: " + error) }
      print("WebKit verified compact switches, filters, draft isolation and catalog group controls.")
      self.finishUICheck()
    }
  }

  private func display(_ response: String, in web: WKWebView) {
    let starting = startupTimeout != nil
    // Use the actual role file as the identity, including a profile's inherited definitions.
    if let payload = try? JSONSerialization.jsonObject(with: Data(response.utf8)) as? [String: Any],
      let profiles = payload["profiles"] as? [[String: Any]] {
      if starting && !checkUI && payload["delegationSetup"] is String {
        UserDefaults.standard.set(true, forKey: delegationSetupKey)
      }
      profileNames = Set(profiles.compactMap { $0["name"] as? String }.filter { !$0.isEmpty })
      specialistSources = Set(profiles.flatMap { profile in
        (profile["roles"] as? [[String: Any]] ?? []).compactMap { $0["source"] as? String }
      })
    }
    let badges = roleBadges.filter { specialistSources.contains($0.key) }
    let options = profileOptions.filter { profileNames.contains($0.key) }
    let script = """
      const data = JSON.parse(response);
      if (starting && data.error) return {error:data.error};
      if (data.profiles) {
        window.loadBadges(badges);
        window.loadProfileOptions(options);
      }
      window.receive(data);
      if (!starting) return null;
      const visible = element => element && element.offsetWidth > 0 && element.offsetHeight > 0;
      const lead = document.getElementById('lead');
      const ready = ['lead','modes','generic','genericEffort','limit','saved','new','overviewNav','skillsNav','mcpsNav','pluginsNav','reload','undo'].every(id=>visible(document.getElementById(id)))
        && !document.getElementById('settingsNav')
        && document.querySelectorAll('[data-theme]').length === 3
        && !document.querySelector('aside').textContent.includes('available via Codex')
        && document.getElementById('save')?.hidden === true
        && !document.getElementById('app').inert
        && lead.value === data.profiles[0].model
        && document.querySelectorAll('nav [data-index]').length === data.profiles.length
        && document.querySelectorAll('.specialists .role').length === data.profiles[0].roles.length;
      if (ready && testing) {
        const mark = document.querySelector('.brand img');
        if (!mark) return {error:"Missing Kittiwake icon."};
        try { await mark.decode(); }
        catch { return {error:"Could not load the Kittiwake icon."}; }
        const get = id => document.getElementById(id);
        const chosenTheme = () => document.querySelector('[data-theme][aria-pressed="true"]')?.dataset.theme;
        const selected = window.initialTheme;
        if (get('deleteProfile') || get('editProfile')) return {error:"Global defaults cannot be renamed or deleted."};
        if (data.profiles.length > 1) {
          document.querySelector('nav [data-index="1"]').click();
          if (!visible(get('deleteProfile'))) return {error:"Missing profile deletion control."};
          const name = data.profiles[1].name;
          get('editProfile').click();
          if (!visible(get('profileForm')) || get('profileName').value !== name)
            return {error:"Missing profile editor."};
          get('profileFlags').value = '--cd ~/Trips';
          get('profileFlags').dispatchEvent(new Event('input'));
          get('profileName').value = 'Engineering';
          get('profileName').dispatchEvent(new Event('input'));
          if (get('profileCommand').textContent !== 'codex -p engineering --cd ~/Trips')
            return {error:"Launch command did not follow the profile name."};
          get('profileIcon').click();
          get('glyphPlane').click();
          get('colorSky').click();
          get('applyBadge').click();
          if (!get('profileIcon').textContent.includes('Airplane · Sky'))
            return {error:"Profile icon selection failed."};
          get('cancelProfile').click();
          window.confirmProfileDeletion(name, [name + '.config.toml']);
          if (!get('modal').open || get('go').textContent !== 'Delete profile'
            || !get('modal').textContent.includes(name + '.config.toml') || document.activeElement !== get('cancel'))
            return {error:"Profile deletion must show the file and focus Cancel."};
          get('cancel').click();
          document.querySelector('nav [data-index="0"]').click();
        }
        get('plus').click();
        const limit = get('limit').value;
        get('reload').click();
        if (!get('modal').open || get('go').textContent !== 'Discard and reload')
          return {error:"Reload did not ask before discarding a draft."};
        get('cancel').click();
        if (get('limit').value !== limit || !visible(get('save')))
          return {error:"Canceling reload changed the profile."};
        const roles = data.profiles[0].roles;
        for (const topic of ['Subagents','Specialists']) {
          get('about'+topic).click();
          if (!get('modal').open || !visible(get('copyPrompt')) || !visible(get('openAgentDocs'))
            || !get('examplePrompt')?.textContent || get('modalTitle').textContent !== 'How '+topic.toLowerCase()+' work'
            || (topic === 'Subagents' && !get('modal').textContent.includes(limit+' subagents'))) {
            return {error:'Missing help for '+topic};
          }
          get('go').click();
        }
        for (const [index,role] of roles.entries()) {
          const info = get('aboutRole'+index);
          if (!visible(info)) return {error:"Missing specialist info button."};
          info.click();
          if (!get('modal').open || !visible(get('copyPrompt')) || !visible(get('closeGuide'))
              || !get('examplePrompt')?.textContent.startsWith('Use '+role.name+' to ')
              || !get('modal').textContent.includes(role.description))
            return {error:"Specialist help did not match its role."};
          if (!get('roleConfig').textContent.includes(role.source))
            return {error:"The specialist's configuration path is missing."};
          if (index === 0) {
            get('changeIcon').click();
            if (!get('badgePicker')?.open || !visible(get('resetBadge'))) return {error:'No specialist icon editor.'};
            get('cancelBadge').click();
            get('fromRole').click();
            if (get('roleName').value || get('roleInstructions').value !== role.instructions.replace(/\\r\\n?/g,'\\n'))
              return {error:"New specialist template did not copy instructions safely."};
            get('cancelRole').click();
          } else get('closeGuide').click();
          if (get('modal').open || get('limit').value !== limit || !visible(get('save')))
            return {error:"Specialist help did not preserve the draft."};
        }
        get('newSpecialist').click();
        get('roleName').value = 'sample_' + Date.now();
        get('roleDescription').value = 'Review release notes.';
        get('roleInstructions').value = 'Check for missing changes.';
        get('roleIcon').click();
        const previousIcon = get('roleIcon').textContent;
        get('glyphShield').click();
        get('iconSearch').focus();
        get('iconSearch').value = 'shield';
        get('iconSearch').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));
        if (get('badgePicker').open || !get('modal').open || get('roleIcon').textContent !== previousIcon
          || get('roleDescription').value !== 'Review release notes.') return {error:'Escape changed the specialist form.'};
        get('roleIcon').click();
        const glyphs = [...get('iconGrid').querySelectorAll('button path')];
        const colors = get('badgeColors').querySelectorAll('button');
        if (!get('badgePicker').open || glyphs.length !== 48 || colors.length !== 12 ||
          glyphs.some(g => g.getTotalLength() <= 0) || new Set(glyphs.map(g=>g.getAttribute('d'))).size !== glyphs.length) {
          return {error:'The icon library did not render all its icons and colors.'};
        }
        get('iconSearch').value = 'deploy';
        get('iconSearch').dispatchEvent(new Event('input'));
        if (!visible(get('glyphRocket')) || get('glyphShield')) return {error:'Icon search did not filter the grid.'};
        get('glyphRocket').click();
        get('colorTeal').click();
        get('applyBadge').click();
        if (get('badgePicker').open || !get('roleIcon').textContent.includes('Rocket · Teal')
          || get('roleInstructions').value !== 'Check for missing changes.') return {error:'The picker lost a draft field.'};
        get('addRole').click();
        if (get('modal').open || !visible(get('aboutRole' + roles.length))
          || !get('rowBadge'+roles.length)?.querySelector('.tone-teal'))
          return {error:"Could not add a new specialist to the draft."};
        get('aboutRole' + roles.length).click();
        if (!get('roleIcon').textContent.includes('Rocket · Teal')) return {error:'The draft lost its icon.'};
        get('removeDraft').click();
        if (get('aboutRole' + roles.length) || get('limit').value !== limit)
          return {error:"Discarding a specialist changed the profile."};
        if (roles.length) {
          get('removeRole0').click();
          if (!visible(get('restoreRole0')) || get('m0'))
            return {error:"Could not stage a specialist removal."};
          get('restoreRole0').click();
          if (!visible(get('m0')) || get('limit').value !== limit)
            return {error:"Restoring a specialist changed other edits."};
        }
        window.showSettings();
        if (!visible(get('clearUndo')) || get('clearUndo').disabled !== !data.undo)
          return {error:"Settings did not reflect the saved undo copy."};
        if (data.undo) {
          get('clearUndo').click();
          if (!get('modal').open || get('go').textContent !== 'Delete undo copy')
            return {error:"Missing confirmation before deleting the undo copy."};
          get('cancel').click();
        }
        if (chosenTheme() !== selected || !visible(get('settings')) || visible(get('editor'))
          || document.querySelector('.catalog .count')?.textContent !== String(data.models.length)
          || document.querySelectorAll('.catalog tbody tr').length !== data.models.length)
          return {error:"Settings did not load the selected theme and model list."};
        for (const value of ['dark','light','system',selected]) {
          document.querySelector('[data-theme="' + value + '"]').click();
          if (chosenTheme() !== value || (value !== 'system' && document.documentElement.dataset.appearance !== value))
            return {error:"The appearance controls did not apply the selected theme."};
        }
        get('currentNav').click();
        if (get('limit').value !== limit || !visible(get('save')) || visible(get('settings')))
          return {error:"Settings navigation did not preserve edits."};
        get('reset').click();
        if (!visible(get('saved'))) return {error:"Failed to return to the saved profile."};
        if (checkProfileTools) {
          document.querySelector('nav [data-index="1"]')?.click();
          if (!visible(get('deleteProfile'))) return {error:"Select a named profile for the tool checks."};
        }
      }
      return {ready, profiles:data.profiles.length, models:lead?.options.length, roles:data.profiles[0].roles.length};
      """
    web.callAsyncJavaScript(
      script, arguments: ["response": response, "starting": starting, "testing": checkUI,
                          "checkProfileTools": checkProfileTools, "badges": badges, "options": options], in: nil,
      in: .page
    ) { result in
      guard self.view === web else { return }
      switch result {
      case .failure:
        self.fail("Could not display the profile controls. Try reopening the app.")
      case .success(let value):
        guard starting else { return }
        let info = value as? [String: Any]
        if let reason = info?["error"] as? String { return self.fail(reason) }
        guard info?["ready"] as? Bool == true else {
          return self.fail("The editor opened but its controls are unavailable.")
        }
        self.startupTimeout?.invalidate()
        self.startupTimeout = nil
        if checkUI {
          print("WebKit rendered \(info?["profiles"] ?? 0) configurations, \(info?["models"] ?? 0) models and \(info?["roles"] ?? 0) specialists. Icon library, creation, removal, help, settings and theme checks passed.")
          if !inventoryChecks.isEmpty { return self.checkInventories(in: web) }
          self.finishUICheck()
        }
      }
    }
  }
}

// Finder's PATH can be shorter than a terminal's. Probe once per launch so an
// older Apple or package-manager Python cannot mask a compatible installation.
private let pythonURL: URL? = {
  let manager = FileManager.default
  let env = ProcessInfo.processInfo.environment
  let home = env["HOME"] ?? manager.homeDirectoryForCurrentUser.path
  let path = (env["PATH"] ?? "").split(separator: ":").map(String.init)
  let folders = [home + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin",
                 "/Library/Frameworks/Python.framework/Versions/Current/bin"] + path + ["/usr/bin"]
  var seen = Set<String>()
  for folder in folders where folder.hasPrefix("/") && seen.insert(folder).inserted {
    let files = (try? manager.contentsOfDirectory(atPath: folder)) ?? []
    let versioned = files.filter { $0.range(of: #"^python3\.[0-9]{2,}$"#, options: .regularExpression) != nil }
    for name in ["python3"] + versioned.sorted(by: >) {
      let url = URL(fileURLWithPath: folder).appendingPathComponent(name)
      guard manager.isExecutableFile(atPath: url.path) else { continue }
      let probe = Process()
      probe.executableURL = url
      probe.arguments = ["-I", "-B", "-c", "import sys,tomllib; sys.exit(sys.version_info < (3, 11))"]
      probe.standardInput = FileHandle.nullDevice
      probe.standardOutput = FileHandle.nullDevice
      probe.standardError = FileHandle.nullDevice
      do {
        try probe.run()
        probe.waitUntilExit()
        if probe.terminationStatus == 0 { return url }
      } catch { continue }
    }
  }
  return nil
}()

func backend(_ input: Data, path: String) -> String {
  guard let pythonURL else {
    return #"{"error":"Install Python 3.11 or later, then reopen Kittiwake. The app checks ~/.local/bin, Homebrew, python.org and PATH."}"#
  }
  let task = Process()
  task.executableURL = pythonURL
  task.arguments = ["-I", "-B", path]
  let stdin = Pipe()
  let stdout = Pipe()
  task.standardInput = stdin
  task.standardOutput = stdout
  task.standardError = FileHandle.nullDevice
  var result = "{\"error\":\"Unable to load the editor. Check your Python 3.11+ installation.\"}"
  do {
    try task.run()
    try stdin.fileHandleForWriting.write(contentsOf: input)
    try stdin.fileHandleForWriting.close()
    let data = stdout.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    if task.terminationStatus == 0, (try? JSONSerialization.jsonObject(with: data)) != nil {
      result = String(decoding: data, as: UTF8.self)
    }
  } catch {}
  return result
}

if CommandLine.arguments.contains("--check") {
  let result = backend(Data(#"{"action":"load"}"#.utf8), path: editorPath)
  guard let parsed = try? JSONSerialization.jsonObject(with: Data(result.utf8)) as? [String: Any],
    let profiles = parsed["profiles"] as? [Any], let models = parsed["models"] as? [Any],
    FileManager.default.fileExists(atPath: page.path)
  else {
    print("Could not load profiles or models.")
    exit(1)
  }
  print("Loaded \(profiles.count) configurations and \(models.count) models.")
  exit(0)
}

let app = NSApplication.shared
let delegate = Editor()
app.setActivationPolicy(checkUI ? .prohibited : .regular)
app.delegate = delegate
app.run()
