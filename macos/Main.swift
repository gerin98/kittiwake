import AppKit
import CryptoKit
import WebKit

private let checkUI = CommandLine.arguments.contains("--check-ui")
private let checkProfileTools = checkUI && CommandLine.arguments.contains("--check-profile-tools")
private let inventoryScripts = ["skills": "skill_inventory.py", "mcps": "mcp_inventory.py",
                                "plugins": "plugin_inventory.py"]
private let inventoryChecks = ["skills", "mcps", "plugins"].filter {
  checkUI && CommandLine.arguments.contains("--check-" + $0)
}

private let resources = Bundle.main.resourceURL!
private let page = resources.appendingPathComponent("web/index.html").absoluteURL
private let backendDirectory = resources.appendingPathComponent("backend")
private let editorPath = backendDirectory.appendingPathComponent("editor.py").path

// A role path or MCP key can exist in multiple Codex homes. Keep the default preference
// keys stable and give alternate homes separate keys without storing their paths.
private let homeSuffix: String = {
  let environment = ProcessInfo.processInfo.environment
  let standard = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".codex")
  let configured = environment["CODEX_HOME"] ?? ""
  let fallback = (environment["HOME"] ?? FileManager.default.homeDirectoryForCurrentUser.path) + "/.codex"
  let path = ((configured.isEmpty ? fallback : configured) as NSString).expandingTildeInPath
  let actual = URL(fileURLWithPath: path).resolvingSymlinksInPath().standardizedFileURL.path
  if actual == standard.resolvingSymlinksInPath().standardizedFileURL.path { return "" }
  return "." + Data(SHA256.hash(data: Data(actual.utf8))).base64EncodedString()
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
  private var loadingInventories = Set<String>()
  private var personalSkillFiles = Set<String>()
  private var skillIdentities = [String: (preference: String, source: String)]()
  private let skillGroupNames: Set<String> = ["personal", "plugins", "builtin", "other"]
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
  private var customMcpKeys: Set<String> {
    get { Set(UserDefaults.standard.stringArray(forKey: "customMcpKeys" + homeSuffix) ?? []) }
    set { UserDefaults.standard.set(newValue.sorted(), forKey: "customMcpKeys" + homeSuffix) }
  }
  private var skillGroups: [String: String] {
    get { UserDefaults.standard.dictionary(forKey: "skillGroups" + homeSuffix) as? [String: String] ?? [:] }
    set { UserDefaults.standard.set(newValue, forKey: "skillGroups" + homeSuffix) }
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
    pending == "save" || pending == "undo" || pending == "clearUndo"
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
    if let script = inventoryScripts[action] {
      if loadingInventories.insert(action).inserted {
        loadInventory(action, script: script, scope: body["scope"] as? String ?? "", in: web)
      }
      return
    }
    if action == "overview" {
      guard let id = body["id"] as? Int, let scope = body["scope"] as? String,
        let kind = body["kind"] as? String, inventoryScripts[kind] != nil
      else { return }
      loadOverview(id, kind: kind, scope: scope, in: web)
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
    if action == "skillGroup" {
      guard !loadingInventories.contains("skills"),
        let key = body["key"] as? String, let identity = skillIdentities[key],
        let group = body["group"] as? String, skillGroupNames.contains(group)
      else { return }
      // Moving back to the original source restores automatic grouping.
      skillGroups[identity.preference] = group == identity.source ? nil : group
      return
    }
    if action == "mcpGroup" {
      guard !loadingInventories.contains("mcps"),
        let key = body["key"] as? String, serverFiles[key] != nil,
        let group = body["group"] as? String, group == "custom" || group == "installed"
      else { return }
      if group == "custom" { customMcpKeys.insert(key) }
      else { customMcpKeys.remove(key) }
      return
    }
    if action == "revealSkill" || action == "revealMcp" {
      let skill = action == "revealSkill"
      let allowed = skill ? personalSkillFiles : (serverFiles[body["key"] as? String ?? ""] ?? [])
      guard let path = body["path"] as? String, allowed.contains(path),
        (try? URL(fileURLWithPath: path).resourceValues(forKeys: [.isRegularFileKey]))?.isRegularFile == true
      else {
        web.evaluateJavaScript(skill
          ? "notify('Skill file unavailable. Refresh Skills and try again.')"
          : "mcpFeedback('File unavailable. Refresh MCPs and try again.')")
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
    guard pending == nil, let input = try? JSONSerialization.data(withJSONObject: body) else {
      return
    }
    pending = action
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

  private func loadInventory(_ kind: String, script: String, scope: String, in web: WKWebView) {
    let path = scope.isEmpty ? backendDirectory.appendingPathComponent(script).path : editorPath
    let input = try? JSONSerialization.data(withJSONObject: ["action": kind, "scope": scope])
    // A read-only inventory refresh can run independently of work in the profile editor.
    DispatchQueue.global(qos: .userInitiated).async {
      let response = backend(input ?? Data(), path: path)
      let payload = try? JSONSerialization.jsonObject(with: Data(response.utf8)) as? [String: Any]
      let skills = payload?["skills"] as? [[String: Any]]
      let files = skills?.compactMap { skill -> String? in
        guard skill["category"] as? String == "personal", let path = skill["path"] as? String,
          path.hasPrefix("/"), URL(fileURLWithPath: path).lastPathComponent == "SKILL.md"
        else { return nil }
        return path
      }
      let servers = payload?["mcps"] as? [[String: Any]]
      let serverFiles = servers?.reduce(into: [String: Set<String>]()) { files, server in
        guard let key = server["key"] as? String, !key.isEmpty,
          let locations = server["locations"] as? [[String: String]]
        else { return }
        files[key] = Set(locations.compactMap { $0["path"] }.filter { $0.hasPrefix("/") })
      }
      DispatchQueue.main.async {
        guard self.view === web else { return }
        self.loadingInventories.remove(kind)
        if let files { self.personalSkillFiles = Set(files) }
        if let serverFiles { self.serverFiles = serverFiles }
        var skillGroups = [String: String]()
        if kind == "skills" {
          self.skillIdentities.removeAll()
          let saved = self.skillGroups
          for skill in skills ?? [] {
            guard let key = skill["key"] as? String, !key.isEmpty,
              let preference = skill["groupKey"] as? String, !preference.isEmpty,
              let source = skill["category"] as? String, self.skillGroupNames.contains(source)
            else { continue }
            self.skillIdentities[key] = (preference, source)
            if let group = saved[preference], self.skillGroupNames.contains(group) {
              skillGroups[key] = group
            }
          }
        }
        let customKeys = serverFiles.map { self.customMcpKeys.intersection($0.keys).sorted() } ?? []
        let script = """
          const data = JSON.parse(response);
          if (kind === 'skills') window.receiveSkills({...data, skillGroups});
          else if (kind === 'plugins') window.receivePlugins(data);
          else window.receiveMcps({...data, customKeys});
          if (!testing) return true;
          const get = id => document.getElementById(id);
          const page = get(kind);
          if (data.error || page.hidden) return false;
          const rows = [...page.querySelectorAll('.inventory-row')];
          const items = data[kind];
          if (rows.length !== items.length || page.scrollWidth > page.clientWidth + 1) return false;
          const prefix = kind.slice(0,-1);
          if (get(prefix+'Scope')?.value !== scope) return false;
          const skillGroup = item => skillGroups[item.key] || item.category;
          let checkedCancel = false;
          for (const [i,item] of items.entries()) {
            const control = get(prefix+'Switch'+i);
            const row = control?.closest('.inventory-row');
            const identity = kind === 'plugins' ? item.name+'@'+item.marketplace : item.name;
            if (!row || !row.textContent.includes(item.name)
              || control.getAttribute('aria-label') !== identity
              || control.getAttribute('aria-checked') !== String(item.enabled)
              || (row.querySelector('.item-source small')?.textContent === 'Included with Codex') !== item.included) return false;
            if (kind === 'plugins') {
              if (row.closest('section')?.dataset.group !== item.category
                || !row.textContent.includes(item.marketplace)
                || control.disabled !== (!item.editable || !!data.issues)) return false;
              get(prefix+'Info'+i).click();
              const modal = get('modal');
              if (!modal.open || !modal.textContent.includes(item.name+'@'+item.marketplace)
                || !(item.skills || []).concat(item.servers || []).every(name => modal.textContent.includes(name))
                || modal.scrollWidth > modal.clientWidth + 1) return false;
              get('go').click();
              continue;
            }
            const group = kind === 'skills' ? skillGroup(item) : customKeys.includes(item.key) ? 'custom' : 'installed';
            if (row.closest('section')?.dataset.group !== group) return false;
            if (item.disabledByPlugin && (!control.disabled || item.enabled
              || !row.textContent.includes('Disabled by plugin'))) return false;
            get(prefix+'Info'+i).click();
            const dialog = get('modal');
            if (!dialog.open || get(prefix+'Group'+group)?.getAttribute('aria-pressed') !== 'true'
              || dialog.scrollWidth > dialog.clientWidth + 1) return false;
            const alternative = dialog.querySelector('.group-choice button[aria-pressed="false"]:enabled');
            if (!checkedCancel && alternative) {
              get(prefix+'Group'+group).click();
              const confirm = get('groupConfirm');
              if (confirm.open) return false;
              alternative.click();
              if (!confirm.open || !confirm.textContent.includes(item.title || item.name)
                || confirm.scrollWidth > confirm.clientWidth + 1) return false;
              get('groupCancel').click();
              if (confirm.open || !dialog.open || get(prefix+'Group'+group).getAttribute('aria-pressed') !== 'true')
                return false;
              checkedCancel = true;
            }
            if (kind === 'mcps') {
              const primary = item.endpoint || item.locations[0]?.path;
              if (!item.description || !row.textContent.includes(item.description)
                || (primary && !row.textContent.includes(primary))
                || (item.endpoint && get('revealMcpRow'+i))) return false;
              if (!dialog.textContent.includes(item.description) || !dialog.textContent.includes(item.endpoint)
                || !item.locations.every(loc => dialog.textContent.includes(loc.path) && dialog.textContent.includes(loc.label))
                || dialog.querySelectorAll('[id^="revealMcpDetail"]').length !== item.locations.length
                || dialog.querySelectorAll('[id^="copyMcpDetail"]').length !== item.locations.length + Number(!!item.endpoint)) return false;
            } else if (!!row.querySelector('.skill-file') !== (item.category === 'personal' && !!item.path)) {
              return false;
            }
            get('go').click();
          }
          const first = items.findIndex(s => s.editable);
          if (first >= 0 && !data.issues) {
            const toggle = () => get(prefix+'Switch'+first);
            const checked = toggle().getAttribute('aria-checked');
            toggle().click();
            if (toggle().getAttribute('aria-checked') === checked || get(prefix+'Edits').hidden) return false;
            get(prefix+'Review').click();
            if (!get('modal').open || !get('modal').textContent.includes(items[first].name)
                || (scope && !get('modal').textContent.includes(scope+'.config.toml'))) return false;
            get('cancel').click();
            get(prefix+'Discard').click();
            if (toggle().getAttribute('aria-checked') !== checked || !get(prefix+'Edits').hidden) return false;
            if (scope && kind === 'mcps' && !items.some(s => !s.editable && s.enabled)) {
              get('mcpOnly'+first).click();
              if (items.some((s,i) => get('mcpSwitch'+i).getAttribute('aria-checked') !== String(i === first)))
                return false;
              get('mcpDiscard').click();
            }
          }
          if (kind === 'plugins') {
            const select = get('pluginSource');
            for (const state of ['enabled','disabled','all']) {
              select.value = state;
              select.dispatchEvent(new Event('change'));
              const expected = items.filter(s => state === 'all' || s.enabled === (state === 'enabled'));
              if (page.querySelectorAll('.plugin-row').length !== expected.length) return false;
            }
            return true;
          }
          if (kind === 'mcps') {
            const select = get('mcpSource');
            for (const option of Array.from(select.options, o => o.value)) {
              select.value = option;
              select.dispatchEvent(new Event('change'));
              for (const group of ['custom', 'installed', 'all']) {
                get('mcpFilter'+group).click();
                const expected = items.filter(s => (option === 'all' || s.category === option)
                  && (group === 'all' || customKeys.includes(s.key) === (group === 'custom')));
                if (page.querySelectorAll('.mcp-row').length !== expected.length
                  || expected.some(s => !get('mcpSwitch'+items.indexOf(s)))) return false;
              }
            }
            if (scope) {
              get('overviewNav').click();
              const overview = get('overview');
              if (overview.hidden || get('overviewScope').value !== scope || get('overviewCompare').value !== '') return false;
              await new Promise(resolve => {
                const observer = new MutationObserver(() => {
                  if (overview.getAttribute('aria-busy') !== 'false') return;
                  observer.disconnect();
                  resolve();
                });
                observer.observe(overview, {attributes:true, attributeFilter:['aria-busy']});
              });
              for (const name of ['Mcps', 'Skills', 'Plugins', 'Roles']) {
                get('overview'+name).click();
                if (!get('overviewWarning').hidden || !get('overview'+name).querySelector('b')
                  || overview.scrollWidth > overview.clientWidth + 1) return false;
                if (name === 'Mcps' && Number(get('overviewMcps').querySelector('b').textContent)
                  !== items.filter(s => s.enabled).length) return false;
              }
              get('overviewBack').click();
              if (!overview.hidden || get('editor').hidden) return false;
            }
            return true;
          }
          const files = [...document.querySelectorAll('.skill-file code')].map(el => el.textContent);
          const personal = data.skills.filter(s => s.category === 'personal' && s.path);
          const complete = rows.length === data.skills.length && files.length === personal.length
            && personal.every(s => files.includes(s.path))
            && data.skills.every(s => rows.some(row => row.textContent.includes(s.name)));
          if (!complete) return false;
          for (const group of ['personal','plugins','builtin','other']) {
            const expected = data.skills.filter(s => skillGroup(s) === group);
            if (!expected.length && group === 'other') continue;
            get('filter'+group).click();
            if (page.querySelectorAll('.skill-row').length !== expected.length ||
              expected.some(s => !get('skillSwitch'+items.indexOf(s)))) return false;
          }
          if (personal.length) {
            get('filter'+skillGroup(personal[0])).click();
            const input = document.getElementById('skillSearch');
            input.value = personal[0].path;
            input.dispatchEvent(new Event('input'));
            if (!document.querySelector('.skill-file button[title="Copy path"]')
              || !document.querySelector('.skill-file button[title="Show in Finder"]')) return false;
          }
          return true;
          """
        web.callAsyncJavaScript(
          script, arguments: ["response": response, "testing": checkUI, "kind": kind, "scope": scope,
                              "customKeys": customKeys, "skillGroups": skillGroups],
          in: nil, in: .page
        ) { result in
          guard self.view === web else { return }
          if checkUI {
            guard (try? result.get() as? Bool) == true else {
              return self.fail("The \(kind) page did not match the Codex inventory.")
            }
            if kind == "skills" {
              print("WebKit displayed \(skills?.count ?? 0) skills and \(self.personalSkillFiles.count) personal file paths.")
            } else if kind == "mcps" {
              print("WebKit verified MCP details and source filters for \(customKeys.count) Custom and \((servers?.count ?? 0) - customKeys.count) Installed servers.")
            } else {
              print("WebKit verified installed plugins, details, status filters and switches.")
            }
            if let next = inventoryChecks.drop(while: { $0 != kind }).dropFirst().first {
              web.evaluateJavaScript("document.getElementById('\(next)Nav').click()")
              return
            }
            self.finishUICheck()
            return
          }
          if case .failure = result {
            let receiver = "receive" + kind.capitalized
            web.evaluateJavaScript("window.\(receiver)({error:'Couldn’t display the list. Try again.'})")
          }
        }
      }
    }
  }

  private func display(_ response: String, in web: WKWebView) {
    let starting = startupTimeout != nil
    // Use the actual role file as the identity, including a profile's inherited definitions.
    if let payload = try? JSONSerialization.jsonObject(with: Data(response.utf8)) as? [String: Any],
      let profiles = payload["profiles"] as? [[String: Any]] {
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
        get('back').click();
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
          if let first = inventoryChecks.first {
            self.startupTimeout = Timer.scheduledTimer(withTimeInterval: 50, repeats: false) { _ in
              self.fail("Inventory check timed out.")
            }
            web.evaluateJavaScript("document.getElementById('\(first)Nav').click()")
            return
          }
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
