'use strict'

// Group preferences and filters follow the tool. Switch drafts belong to a profile.
const sources = {
  personal: {name:'Personal', icon:'user'},
  plugins: {name:'Plugins', icon:'plugin'},
  builtin: {name:'Built-in', icon:'stack'},
  other: {name:'Other', icon:'folder'}
}
// These are organization preferences. The original category still controls the Codex setting.
const mcpGroups = {
  custom: {name:'Custom', icon:'code', hint:'Built or customized by you'},
  installed: {name:'Installed', icon:'download', hint:'From apps, plugins and other providers'}
}
const mcpSources = {all:'All sources', personal:'Direct setup', plugins:'Plugins', other:'Other'}
const pluginGroups = {
  marketplace: {name:'Marketplace', icon:'storefront'},
  included: {name:'Included', icon:'stack', hint:'Provided with Codex'}
}
const pluginStates = {all:'All states', enabled:'Enabled', disabled:'Disabled'}

function transportType(server) {
  if (server.transport === 'stdio') return 'Local process'
  if (server.transport === 'streamable_http') {
    const loopback = /^https?:\/\/(localhost|127(?:\.\d+){3}|\[::1\])(:\d+)?$/.test(server.endpoint)
    return loopback ? 'Local HTTP' : 'HTTP'
  }
  return server.transport ? 'Other transport' : ''
}

class Inventory {
  constructor(id, title, prefix, noun, glyph, groups) {
    Object.assign(this, {id, title, prefix, noun, glyph, groups})
    this.items = null
    this.source = 'all'
    this.groupOverrides = new Map()
    this.group = 'all'
    this.query = ''
    this.loading = false
    this.error = ''
    this.issues = 0
    this.scope = ''
    this.drafts = new Map()
  }

  get changes() {
    if (!this.drafts.has(this.scope)) this.drafts.set(this.scope, new Map())
    return this.drafts.get(this.scope)
  }
  get hasChanges() { return [...this.drafts.values()].some(draft => draft.size) }
  get fresh() { return !!this.scope && !installed(this.scope) }
  setScope(name) {
    if (name === this.scope) return
    this.scope = name
    this.invalidate(true)
  }
  pendingPlugin(item) {
    if (!item.pluginMarketplace) return
    for (const change of inventories.plugins.drafts.get(this.scope)?.values() || []) {
      if (change.name === pluginName(item)) return change.enabled ?? item.pluginGlobalEnabled
    }
  }
  disabledByPlugin(item) {
    // Preview deactivation immediately. A saved-off plugin must be enabled and
    // rediscovered before its children can be edited safely.
    return item.disabledByPlugin || this.pendingPlugin(item) === false
  }
  onlyServerBlocker() {
    // An MCP save cannot turn off a live server hidden by a pending plugin
    // change, or pin a server that won't appear until the plugin is enabled.
    if (this.items.some(s => !s.editable && s.enabled)) return 'A managed server is enabled.'
    if (this.items.some(s => s.disabledByPlugin ? this.pendingPlugin(s) === true : this.pendingPlugin(s) === false)) {
      return this.fresh ? 'Install the profile or discard the plugin change first.' :
        'Save or discard the plugin change first.'
    }
    return ''
  }
  enabled(item) {
    if (this.disabledByPlugin(item)) return false
    const change = this.changes.get(item.key)
    return change ? change.enabled ?? item.globalEnabled : item.enabled
  }
  stage(item, enabled, pin = false) {
    if (enabled === item.enabled && !(pin && !item.overridden)) this.changes.delete(item.key)
    else this.changes.set(item.key, {enabled, name:this.id === 'plugins' ? item.name+'@'+item.marketplace : item.name})
  }
  payload(name) {
    return [...this.drafts.get(name)].map(([key, change]) => ({key, enabled:change.enabled}))
  }
  element(suffix) { return $(this.prefix+suffix) }
  filterId(key) { return (this.id === 'skills' ? 'filter' : this.prefix+'Filter')+key }
  defaultGroup(item) { return this.id === 'mcps' ? 'installed' : item.category }
  groupFor(item) {
    return this.groupOverrides.get(item.key) ?? this.defaultGroup(item)
  }
  matchesSource(item) {
    // Keep rows in place while switches are staged. Filter by the saved state.
    const value = this.id === 'plugins' ? (item.enabled ? 'enabled' : 'disabled') : item.category
    return this.source === 'all' || this.source === value
  }

  nav() {
    return `<button id="${this.id}Nav">${icon(this.glyph)}<span>${this.title}</span>
      <b id="${this.prefix}Mark" aria-label="Unsaved changes" ${this.hasChanges ? '' : 'hidden'}>•</b></button>`
  }

  html() {
    const k = this.prefix
    return `<main id="${this.id}" class="inventory" hidden>
      <header class="row">
        <div><h1>${this.title}</h1><p id="${k}Count" role="status"></p></div>
        <div class="actions">
          <button id="refresh${this.title}" title="Get the latest list from Codex">${icon('refresh')}Refresh</button>
          <button id="${this.id}Back" class="library-back">${icon('back')}<span>Back to ${esc(title(p.name))}</span></button>
        </div>
      </header>
      <div class="inventory-toolbar" id="${k}Toolbar">
        <div class="tool-scope">
          <label>Profile<select id="${k}Scope" aria-label="Profile for ${this.noun} switches"></select></label>
          <small id="${k}ScopeHint"></small>
        </div>
        <div class="skill-tools" id="${k}Tools">
          <div id="${k}Filters" class="segments" role="group" aria-label="Filter by group"></div>
          ${this.id === 'mcps' ? '<select id="mcpSource" aria-label="Filter MCP servers by source"></select>' : ''}
          ${this.id === 'plugins' ? '<select id="pluginSource" aria-label="Filter plugins by saved state"></select>' : ''}
          <input id="${k}Search" type="search" aria-label="Search ${this.noun}s" placeholder="Search ${this.noun}s" spellcheck="false" autocomplete="off">
        </div>
        <div class="library-edits row" id="${k}Edits" hidden>
          <b id="${k}Pending" role="status"></b>
          <div class="actions">
            <button id="${k}Discard">Discard</button>
            <button id="${k}Review" class="primary">Review changes</button>
          </div>
        </div>
      </div>
      <p class="inventory-warning" id="${k}Warning" role="alert" hidden></p>
      <div id="${k}Results" class="inventory-results"></div>
    </main>`
  }

  open() {
    click(this.id+'Back', () => showPage('editor'))
    this.element('Scope').onchange = event => {
      const name = event.target.value
      if (working || name === this.scope || (!installed(name) && name !== p.name)) return
      // Keep the rendered list for visual continuity only. setToolScope still
      // drops its data immediately, including on rapid consecutive switches.
      if (this.items) this.element('Results').inert = true
      setToolScope(name)
      if (this.loading) this.render()
      else this.refresh()
    }
    click('refresh'+this.title, () => {
      if (this.changes.size) popup('Discard changes and refresh?',
        '<p>This will discard the pending switches on this page. Saved settings will stay unchanged.</p>',
        'Discard and refresh', () => { this.discard(); this.refresh() })
      else this.refresh()
    })
    click(this.prefix+'Discard', () => this.discard())
    click(this.prefix+'Review', () => this.review())
    this.element('Search').value = this.query
    this.element('Search').oninput = event => {
      this.query = event.target.value
      this.renderResults()
      $(this.id).scrollTop = 0
    }
    if (this.element('Source')) this.element('Source').onchange = event => {
      this.source = event.target.value
      this.render()
      $(this.id).scrollTop = 0
    }
    if (this.items === null && !this.loading) this.refresh()
    else this.render()
  }

  discard() {
    this.changes.clear()
    this.render()
    reportDirty()
  }

  invalidate(keepChanges = false) {
    if (!keepChanges) this.drafts.clear()
    this.items = null
    this.expected = null
    this.invalidated = this.loading
    this.error = ''
    this.issues = 0
  }

  refresh() {
    if (this.loading) return
    this.loading = true
    this.error = ''
    if (page === this.id) this.render()
    // An uninstalled draft starts from the global inventory. If the scope
    // changes mid-read, invalidate() drains that reply before starting another.
    send(this.scope && !this.fresh ? {action:this.id, scope:this.scope} : {action:this.id})
  }

  receive(data) {
    this.loading = false
    if (this.invalidated) {
      this.invalidated = false
      if (page === this.id) this.refresh()
      return
    }
    if (!Array.isArray(data[this.id])) {
      this.error = (data.error || 'Codex didn’t return this list.')+(this.items ? ' Showing the previous list.' : '')
    } else {
      this.error = ''
      this.items = data[this.id]
      if (this.id === 'mcps') this.groupOverrides = new Map((data.customKeys || []).map(key => [key, 'custom']))
      if (this.id === 'skills') this.groupOverrides =
        new Map(Object.entries(data.skillGroups || {}).filter(([, group]) => Object.hasOwn(sources, group)))
      this.issues = data.issues || 0
      if (this.expected) {
        const mismatches = [...this.expected].filter(([key,change]) => {
          const item = this.items.find(s => s.key === key)
          return !item || item.enabled !== (change.enabled ?? item.globalEnabled) ||
            (this.scope && item.overridden !== (change.enabled !== null))
        })
        if (mismatches.length) this.error = 'Saved, but Codex reports different settings. Check for overrides and refresh.'
        this.expected = null
      }
      if (!this.items.length) {
        this.group = 'all'
        this.source = 'all'
        this.query = ''
        this.element('Search').value = ''
      }
      if (this.source !== 'all' && !this.items.some(s => this.matchesSource(s))) this.source = 'all'
    }
    if (page === this.id) this.render()
  }

  didSave() {
    this.expected = new Map(this.changes)
    this.changes.clear()
    for (const entry of this.items) {
      const change = this.expected.get(entry.key)
      if (!change) continue
      entry.enabled = change.enabled ?? entry.globalEnabled
      if (this.scope) entry.overridden = change.enabled !== null
    }
    reportDirty()
    this.refresh()
  }

  hasMissingChanges() {
    return this.items && [...this.changes].some(([key, {enabled}]) =>
      !this.items.some(item => item.key === key && item.editable && (this.fresh || !this.disabledByPlugin(item)) && (enabled === null
        ? item.overridden && typeof item.globalEnabled === 'boolean'
        : item.enabled !== enabled || (this.scope && !item.overridden))))
  }

  // Profile controls can change line wrapping and row heights. Keep the same
  // tool in view even when earlier rows move or the pending edits bar changes.
  capturePosition() {
    const panel = $(this.id)
    if (!panel.scrollTop) return
    const rows = () => Array.from(document.querySelectorAll('#'+this.prefix+'Results .inventory-row'))
    const edge = () => this.element('Toolbar').getBoundingClientRect().bottom
    const top = edge()
    const visible = rows().find(row => row.getBoundingClientRect().bottom > top)
    if (!visible?.dataset.key) return
    const offset = visible.getBoundingClientRect().top - top
    return () => {
      const match = rows().find(row => row.dataset.key === visible.dataset.key)
      if (match) panel.scrollTop += match.getBoundingClientRect().top - edge() - offset
    }
  }

  render() {
    const list = this.items || []
    const refresh = $('refresh'+this.title)
    refresh.disabled = this.loading
    const warning = this.element('Warning')
    const results = this.element('Results')
    const switching = this.loading && results.inert
    const restorePosition = results.inert && !this.loading && this.items ? this.capturePosition() : null
    this.element('Tools').inert = this.element('Edits').inert = results.inert = switching
    this.element('ScopeHint').textContent = this.fresh ? 'These switches will be installed with the new profile.' :
      this.scope ? 'Changes apply only to this profile. Other switches follow global defaults.' :
      'Changes apply to all profiles that inherit these settings.'
    if (switching) {
      results.setAttribute('aria-busy', 'true')
      warning.hidden = true
      this.element('Scope').value = this.scope
      this.element('Count').textContent = 'Switching to '+title(this.scope)+'…'
      this.element('Review').disabled = true
      return
    }
    refresh.innerHTML = icon('refresh')+(this.loading ? 'Refreshing…' : this.error ? 'Try again' : 'Refresh')
    warning.textContent = this.error ||
      (this.hasMissingChanges() ? 'A pending tool changed or is no longer available. Restore its plugin or discard this page’s changes before saving.' : '') ||
      (this.issues ? 'This list may be incomplete. Codex reported '+this.issues+(this.issues === 1 ? ' issue.' : ' issues.')+' Refresh before making changes.' : '')
    warning.hidden = !warning.textContent
    this.element('Search').disabled = !list.length
    const select = this.element('Source')
    if (select) {
      const options = this.id === 'plugins' ? pluginStates : mcpSources
      select.innerHTML = Object.entries(options).filter(([key]) => this.id === 'plugins' || key === 'all' || list.some(s => s.category === key))
        .map(([key, label]) => `<option value="${key}">${label}</option>`).join('')
      select.value = this.source
      select.disabled = !list.length
    }
    const visible = list.filter(s => this.matchesSource(s))
    const groups = [['all','All',visible.length]]
    for (const [key, group] of Object.entries(this.groups)) {
      const size = visible.filter(s => this.groupFor(s) === key).length
      if (size || key !== 'other') groups.push([key,group.name,size])
    }
    // Other is hidden when empty, including after its last skill moves out.
    if (!groups.some(([key]) => this.group === key)) this.group = 'all'
    this.element('Filters').innerHTML = groups.map(([key, label, n]) =>
      `<button id="${this.filterId(key)}" aria-pressed="${this.group === key}">${label}<span>${n}</span></button>`).join('')
    for (const [key] of groups) {
      click(this.filterId(key), () => {
        this.group = key
        for (const [k] of groups) $(this.filterId(k)).setAttribute('aria-pressed', String(k === key))
        this.renderResults()
        $(this.id).scrollTop = 0
      })
    }
    this.renderResults()
    restorePosition?.()
  }

  renderResults() {
    const results = this.element('Results')
    results.setAttribute('aria-busy', String(this.loading))
    const size = this.changes.size
    const count = this.element('Count')
    const enabled = this.items?.filter(item => this.enabled(item)).length
    const scope = this.element('Scope')
    const profiles = installed(p.name) ? state.profiles : [...state.profiles, p]
    scope.innerHTML = profiles.map(({name}) => `<option value="${esc(name)}">${esc(title(name))}${
      installed(name) ? '' : ' (draft)'}${this.drafts.get(name)?.size ? ' •' : ''}</option>`).join('')
    scope.value = this.scope
    count.textContent = this.items === null ? title(this.scope) :
      enabled+' of '+this.items.length+' '+this.noun+(this.items.length === 1 ? '' : 's')+
      (size ? ' selected' : ' enabled')+' · '+title(this.scope)
    count.title = this.scope ? command(this.scope) : 'Defaults across profiles. Named profiles and projects can override them.'
    this.element('Edits').hidden = !size
    this.element('Mark').hidden = !this.hasChanges
    this.element('Review').textContent = this.fresh ? 'Review profile' : 'Review changes'
    this.element('Review').disabled = !this.items || this.loading || !!this.error || !!this.issues || this.hasMissingChanges()
    this.element('Pending').textContent = size+(size === 1 ? ' pending change' : ' pending changes')
    if (!this.items) {
      results.innerHTML = this.loading ? '<p class="skill-empty">Reading '+this.noun+'s from Codex…</p>' : ''
      return
    }
    const query = this.query.trim().toLowerCase()
    const onlyBlocked = this.id === 'mcps' && this.scope && this.onlyServerBlocker()
    const matches = []
    let html = ''
    for (const [key, group] of Object.entries(this.groups)) {
      if (this.group !== 'all' && this.group !== key) continue
      const rows = []
      this.items.forEach((s, i) => {
        if (!this.matchesSource(s) || this.groupFor(s) !== key) return
        if (query && ![s.title, s.name, s.plugin, s.description, s.short, s.path, transportType(s), s.endpoint,
          s.marketplace, s.developer, s.version, ...(s.skills || []), ...(s.servers || []),
          ...(s.locations || []).flatMap(loc => [loc.label, loc.path]),
          s.included ? 'included with codex' : ''].some(v => v?.toLowerCase().includes(query))) return
        rows.push(this.row(s, i, onlyBlocked))
        matches.push(i)
      })
      if (rows.length) html += `<section class="skill-group" data-group="${key}">
          <h2>${icon(group.icon)}${group.name} <span class="count">${rows.length}</span>
            ${group.hint ? '<small>'+group.hint+'</small>' : ''}</h2>
          ${rows.join('')}
        </section>`
    }
    const noun = this.noun+'s'
    const empty = !this.items.length ? (this.id === 'mcps' ? 'No MCP servers configured.' : 'Codex reported no installed '+noun+'.') :
      query ? 'No '+noun+' match this search.' :
      this.source !== 'all' ? 'No '+noun+' match these filters.' :
      this.id === 'mcps' ? 'No servers in this group. Choose All and click a server’s ⓘ to change its group.' :
      'No '+noun+' in this group.'
    results.innerHTML = html || `<p class="skill-empty" role="status">${empty}</p>`
    for (const i of matches) {
      const item = this.items[i]
      const id = this.prefix+'Switch'+i
      const locked = () => !item.editable || this.disabledByPlugin(item) || this.loading || this.error || this.issues || working
      click(id, () => {
        if (locked()) return
        this.stage(item, !this.enabled(item))
        this.renderResults()
        $(id).focus({preventScroll:true})
        reportDirty()
      })
      click(this.prefix+'Inherit'+i, () => {
        if (locked()) return
        if (item.overridden) this.stage(item, null)
        else this.changes.delete(item.key)
        this.renderResults()
        $(id).focus({preventScroll:true})
        reportDirty()
      })
      if (this.id === 'mcps') click('mcpOnly'+i, () => {
        if (locked() || this.onlyServerBlocker()) return
        for (const server of this.items) {
          if (server.editable && !this.disabledByPlugin(server)) this.stage(server, server === item, true)
        }
        this.renderResults()
        $(id).focus({preventScroll:true})
        reportDirty()
      })
      if (this.id === 'skills') bindSkillDetails(item, i)
      else if (this.id === 'plugins') {
        if (!this.loading) click('pluginInfo'+i, () => showPlugin(item))
      } else {
        if (!this.loading) click('mcpInfo'+i, () => showServer(item))
        bindLocation(item, serverLocations(item)[0], 'Row'+i)
      }
    }
  }

  row(s, i, onlyBlocked) {
    const isSkill = this.id === 'skills'
    const label = s.title || s.name
    const identity = this.id === 'plugins' ? s.name+'@'+s.marketplace : s.name
    const changed = this.changes.has(s.key)
    const on = this.enabled(s)
    const origin = isSkill && this.groupFor(s) !== s.category ? sources[s.category] : null
    const source = this.id === 'plugins' ? `<span class="skill-plugin" title="Marketplace">${icon('storefront')}${esc(s.marketplace)}</span>` :
      s.plugin ? `<span class="skill-plugin" title="Plugin">${icon('plugin')}${esc(s.plugin)}</span>` :
      origin ? `<span class="skill-origin">Source · ${origin.name}</span>` : ''
    const summary = isSkill ? s.short : s.description
    const transport = this.id === 'mcps' ? transportType(s)+(s.required ? ' · Required at startup' : '') : ''
    const blocked = this.disabledByPlugin(s)
    const readOnly = !s.editable || blocked
    const disabled = readOnly || this.loading || this.error || this.issues
    const override = changed ? this.changes.get(s.key).enabled !== null : s.overridden
    const controls = this.scope && !readOnly ? `<div class="scope-controls">
      ${this.id === 'mcps' ? `<button class="plain" id="mcpOnly${i}" aria-label="Use only ${esc(identity)}"
        title="${onlyBlocked || 'Disable all other listed servers, including filtered results.'}"
        ${disabled || onlyBlocked ? 'disabled' : ''}>Only this server</button>` : ''}
      ${override && s.globalEnabled !== null ?
        `<button class="plain" id="${this.prefix}Inherit${i}" aria-label="Use global setting for ${esc(identity)}"
          ${disabled ? 'disabled' : ''}>Use global</button>` :
        `<small>${override || s.globalEnabled === null ? 'Profile' : 'Inherited'}</small>`}
    </div>` : ''
    const restoring = s.disabledByPlugin && this.pendingPlugin(s) === true
    const blockedLabel = restoring ? 'Plugin activation pending' : 'Disabled by plugin'
    const tip = blocked ? blockedLabel+' · '+pluginName(s) :
      readOnly ? 'Managed outside these settings' : (on ? 'Disable ' : 'Enable ')+(this.id === 'plugins' ? identity : label)
    return `<article class="inventory-row ${this.prefix}-row${changed ? ' edited' : ''}" data-key="${esc(s.key || '')}">
      <div class="item-content">
        <div class="skill-heading">
          <button id="${this.prefix}Info${i}" class="plain" aria-haspopup="dialog" title="About ${esc(identity)}"
            ${this.loading ? 'disabled' : ''}>${esc(label)}${icon('info')}</button>
          ${s.name === label ? '' : '<code>'+esc(s.name)+'</code>'}
          ${transport ? '<span class="mcp-transport">'+esc(transport)+'</span>' : ''}
          ${on ? '' : `<span class="disabled-tag">${blocked ? blockedLabel : 'Disabled'}</span>`}
          ${readOnly && !blocked ? '<span class="disabled-tag">Managed</span>' : ''}
        </div>
        ${summary ? '<p>'+esc(summary)+'</p>' : ''}
        ${isSkill && s.category === 'personal' && s.path ? skillPath(s,i) : ''}
        ${this.id === 'mcps' ? locationLine(s, serverLocations(s)[0], 'Row'+i, true) : ''}
        ${this.id === 'plugins' ? pluginSummary(s) : ''}
      </div>
      ${source ? '<div class="item-source">'+source+(s.included ? '<small>Included with Codex</small>' : '')+'</div>' : ''}
      ${controls}
      <button id="${this.prefix}Switch${i}" class="item-switch" role="switch"
        aria-checked="${on}" aria-label="${esc(identity)}" title="${esc(tip)}"
        ${disabled ? 'disabled' : ''}></button>
    </article>`
  }

  canGroup(item) {
    // A failed plugin lookup gives a temporary “Other” identity. Never save a choice for it.
    return !!item.key && (this.id !== 'skills' || !!item.groupKey) &&
      !this.loading && !this.error && this.items?.includes(item) &&
      !(this.issues && item.category === 'other')
  }

  groupChoice(item) {
    const enabled = this.canGroup(item)
    const label = this.id === 'skills' ? 'Skill' : 'MCP'
    return `<div class="group-choice ${this.prefix}-group-choice">
      <div><b>Group</b><small>${enabled ? 'Saved in this app only' : 'Refresh '+this.title+' to verify the source'}</small></div>
      <div class="segments" role="group" aria-label="${label} group">
        ${Object.entries(this.groups).map(([key, group]) =>
          `<button id="${this.prefix}Group${key}" aria-pressed="${key === this.groupFor(item)}"
            aria-haspopup="dialog" title="${group.hint || group.name}"
            ${enabled ? '' : 'disabled'}>${icon(group.icon)}${group.name}</button>`).join('')}
      </div>
    </div>`
  }

  bindGroupChoice(item) {
    for (const key of Object.keys(this.groups)) {
      click(this.prefix+'Group'+key, () => this.confirmGroup(item, key))
    }
    $('go').focus({preventScroll:true})
  }

  confirmGroup(item, group) {
    const dialog = $('groupConfirm')
    const from = this.groupFor(item)
    if (dialog.open || !this.canGroup(item) || !Object.hasOwn(this.groups, group) || group === from) return
    const before = this.groups[from], after = this.groups[group]
    const label = item.title || item.name
    dialog.innerHTML = `<h2 id="groupTitle">Move “${esc(label)}”?</h2>
      <div id="groupRoute">
        <div><small>From</small><b>${icon(before.icon)}${before.name}</b></div>
        ${icon('back')}
        <div><small>To</small><b>${icon(after.icon)}${after.name}</b></div>
      </div>
      <p id="groupNote">Only the group in Kittiwake will change. Files, settings and pending edits stay the same.</p>
      <div class="actions">
        <button id="groupCancel" autofocus>Cancel</button>
        <button id="groupMove" class="primary">Move to ${after.name}</button>
      </div>`
    click('groupCancel', () => dialog.close())
    click('groupMove', () => {
      if (!dialog.open) return
      dialog.close()
      if (!$('modal').open || page !== this.id || !this.element('Status')) return
      if (!this.canGroup(item) || this.groupFor(item) !== from) {
        this.element('Status').textContent = 'The list changed. Reopen details and try again.'
        return
      }
      send({action:this.prefix+'Group', key:item.key, group})
      if (group === this.defaultGroup(item)) this.groupOverrides.delete(item.key)
      else this.groupOverrides.set(item.key, group)
      this.render()
      for (const key of Object.keys(this.groups)) {
        $(this.prefix+'Group'+key).setAttribute('aria-pressed', String(group === key))
      }
      this.element('Status').textContent = 'Moved to '+after.name
    })
    showNestedDialog(dialog)
  }

  review() {
    if (!this.items || this.hasMissingChanges()) return
    const records = this.items.filter(item => this.changes.has(item.key))
    if (!records.length || this.loading || this.error || this.issues) return
    if (this.fresh) return previewProfile(false)
    const scope = this.scope
    const changes = this.payload(scope)
    const lines = records.map(s => switchSummary(s.name, this.changes.get(s.key).enabled)+
      ' · '+(s.marketplace || s.plugin || (this.id === 'skills' ? sources[s.category].name : this.groups[this.groupFor(s)].name)))
    const note = this.id === 'skills' ? 'Skill files and plugins stay installed.' :
      this.id === 'plugins' ? 'Plugins stay installed. Their skills and MCP servers are available only while the plugin is enabled. Individual tool settings are preserved.' :
      'This changes server availability only. Commands, credentials and plugin settings for other tools stay intact.'
    const destination = scope
      ? `Only <b>${esc(title(scope))}</b> will change. Kittiwake will update <b>${esc(scope)}.config.toml</b>. Start a new session with <b>${esc(command(scope))}</b>.`
      : 'These changes apply to Global defaults in <b>config.toml</b>. Profiles and projects can override them.'
    popup('Update '+this.noun+'s?',
      `<p>${destination}</p>
       <div class="changes">${lines.map(esc).join('<br>')}</div>
       <p>${note} ${scope ? '' : 'Restart Codex to pick up the changes.'}</p>
       <p>${undoNotice} Other drafts stay open.</p>`,
      'Save changes', () => request('save', {library:this.id, changes, ...(scope ? {scope} : {})}))
  }
}

const inventories = {
  skills: new Inventory('skills','Skills','skill','skill','library',sources),
  mcps: new Inventory('mcps','MCPs','mcp','MCP server','server',mcpGroups),
  plugins: new Inventory('plugins','Plugins','plugin','plugin','plugin',pluginGroups)
}
function receiveSkills(data) { inventories.skills.receive(data) }
function receiveMcps(data) { inventories.mcps.receive(data) }
function receivePlugins(data) { inventories.plugins.receive(data) }
function hasSwitchChanges() { return Object.values(inventories).some(item => item.hasChanges) }

const toolLists = Object.values(inventories)
function setToolScope(name) {
  for (const list of toolLists) list.setScope(name)
}

function switchSummary(name, enabled) {
  return (enabled === null ? 'Use global setting for ' : enabled ? 'Enable ' : 'Disable ')+name
}

function refreshPluginTools() {
  // Invalidate even in-flight reads. Re-check pending switches against the new
  // list on next open, including when Undo restores a previously missing tool.
  for (const list of [inventories.skills, inventories.mcps]) {
    list.invalidate(true)
    if (page === list.id) list.open()
  }
}

function pluginSummary(s) {
  const count = (items, noun) => items?.length ? items.length+' '+noun+(items.length === 1 ? '' : 's') : ''
  const parts = [s.version && 'v'+s.version, count(s.skills,'skill'), count(s.servers,'MCP server')]
  return parts.some(Boolean) ? '<small class="plugin-summary">'+esc(parts.filter(Boolean).join(' · '))+'</small>' : ''
}

function pluginName(s) {
  return s.pluginMarketplace ? s.plugin+'@'+s.pluginMarketplace : s.plugin
}

function pluginNotice(list, s) {
  if (!list.disabledByPlugin(s)) return ''
  const pending = list.pendingPlugin(s)
  const action = pending === true ? (list.fresh ? 'Install the profile' : 'Save the change on Plugins') :
    pending === false ? 'Discard the change on Plugins' : 'Enable the plugin on Plugins'
  return `<small>Disabled by plugin · ${esc(pluginName(s))}. ${action} to restore this tool’s saved setting.</small>`
}

function showPlugin(s) {
  const section = (heading, items) => items?.length ?
    `<div class="plugin-tools"><b>${heading}</b>${items.map(name => '<code>'+esc(name)+'</code>').join('')}</div>` : ''
  const byline = [s.developer, s.version && 'Version '+s.version, s.enabled ? 'Enabled' : 'Disabled'].filter(Boolean).join(' · ')
  const tools = s.skills && s.servers ? section('Skills',s.skills)+section('MCP servers',s.servers) :
    '<small>Tool details unavailable. Refresh the list to try again.</small>'
  const note = s.editable ? 'Disabling this plugin keeps it installed and preserves its tool settings.' :
    'This plugin is managed outside your settings or restricted by Codex.'
  popup(s.title, `<div class="skill-detail plugin-detail">
    <code>${esc(s.name)}@${esc(s.marketplace)}</code>
    <small>${esc(byline)} in saved settings</small>
    ${s.description ? '<p>'+esc(s.description)+'</p>' : ''}
    ${tools}
    <small>${note}</small>
  </div>`, 'Done')
}

function skillPath(s,i) {
  return `<div class="skill-file">
    <code>${esc(s.path)}</code>
    <button class="plain" id="copySkill${i}" title="Copy path" aria-label="Copy path for ${esc(s.name)}">${icon('copy')}</button>
    <button class="plain" id="revealSkill${i}" title="Show in Finder" aria-label="Show ${esc(s.name)} in Finder">${icon('folder')}</button>
  </div>`
}

function bindSkillDetails(s,i) {
  const list = inventories.skills
  if (!list.loading) click('skillInfo'+i, () => {
    const origin = s.plugin ? 'Plugin · '+s.plugin : sources[s.category].name
    popup(s.title, `<div class="skill-detail"><code>${esc(s.name)}</code>
      <p>${esc(s.description || s.short || 'No description provided.')}</p>
      <small>Source · ${esc(origin)}</small>
      ${pluginNotice(list, s)}
      ${list.groupChoice(s)}
      <small id="skillStatus" role="status"></small>
    </div>`, 'Done')
    list.bindGroupChoice(s)
  })
  if (s.category !== 'personal' || !s.path) return
  click('copySkill'+i, () => {
    send({action:'copy', text:s.path})
    notify('Skill path copied')
  })
  click('revealSkill'+i, () => send({action:'revealSkill', path:s.path}))
}

function serverLocations(s) {
  const files = s.locations || []
  return s.endpoint ? [{label:'HTTP origin', path:s.endpoint, http:true}, ...files] : files
}

function locationLine(s, loc, id, compact = false) {
  if (!loc) return ''
  const copy = loc.http ? 'Copy HTTP origin' : 'Copy path'
  const value = loc.http ? esc(loc.path) : esc(loc.path).replaceAll('/', '/<wbr>')
  const name = esc(loc.label+' for '+s.name)
  const label = !compact || loc.label.startsWith('Plugin') || loc.label === 'Codex settings'
  return `<div class="mcp-location">
    ${label ? '<b>'+esc(loc.label)+'</b>' : ''}
    <div class="skill-file">
      <code title="${esc(loc.path)}">${value}</code>
      <button class="plain" id="copyMcp${id}" title="${copy}" aria-label="${copy} for ${esc(s.name)} (${esc(loc.label)})">${icon('copy')}</button>
      ${loc.http ? '' : `<button class="plain" id="revealMcp${id}" title="Show in Finder" aria-label="Show ${name} in Finder">${icon('folder')}</button>`}
    </div>
  </div>`
}

function mcpFeedback(message) {
  const status = $('mcpStatus')
  if (status && $('modal').open) status.textContent = message
  else notify(message)
}

function bindLocation(s, loc, id) {
  if (!loc) return
  click('copyMcp'+id, () => {
    send({action:'copy', text:loc.path})
    mcpFeedback(loc.http ? 'HTTP origin copied' : 'Path copied')
  })
  if (!loc.http) click('revealMcp'+id, () => send({action:'revealMcp', key:s.key, path:loc.path}))
}

function showServer(s) {
  const list = inventories.mcps
  const source = s.plugin ? 'Provided by the '+esc(s.plugin)+' plugin.' :
    s.category === 'personal' ? 'Configured in your Codex settings.' : 'Managed outside your personal settings.'
  const locations = serverLocations(s)
  let note = ''
  if (s.transport === 'streamable_http') {
    note = s.endpoint ? 'Only the protocol, host and port are shown.' : 'No HTTP address is available to display.'
  } else if (s.transport === 'stdio' && !s.locations?.some(loc => ['Executable','Launch script','Python module'].includes(loc.label))) {
    note = 'The local launcher file could not be identified.'
  }
  popup(s.name, `<div class="skill-detail mcp-detail">
    <p>${esc(s.description || 'Provides tools to Codex.')}</p>
    ${pluginNotice(list, s) || `<small>${esc(transportType(s))} · ${s.enabled ? 'Enabled' : 'Disabled'} in saved settings</small>`}
    <small>${source} ${note}</small>
    ${s.required ? '<small>This server is required at startup while enabled.</small>' : ''}
    ${list.groupChoice(s)}
    <div class="mcp-locations">${locations.map((loc,i) => locationLine(s, loc, 'Detail'+i)).join('')}</div>
    ${s.plugin && !list.disabledByPlugin(s) ? '<small>Turning off this server leaves its plugin and skills installed.</small>' : ''}
    <small id="mcpStatus" role="status"></small>
  </div>`, 'Done')
  list.bindGroupChoice(s)
  locations.forEach((loc,i) => bindLocation(s, loc, 'Detail'+i))
}
