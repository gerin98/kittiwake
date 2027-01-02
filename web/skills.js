'use strict'

// Group preferences and filters follow the tool. Switch drafts belong to a profile.
const sources = {
  personal: {name:'Personal', icon:'user'},
  plugins: {name:'Plugins', icon:'plugin'},
  builtin: {name:'Built-in', icon:'stack'},
  other: {name:'Other', icon:'folder'}
}
// These are organization preferences. The original category still controls the Codex setting.
const customGroup = {name:'Custom', icon:'code', hint:'Built or customized by you'}
const skillGroups = {...sources, custom:customGroup}
const mcpGroups = {
  custom: customGroup,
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

function pluginName(item) {
  return item.pluginMarketplace ? item.plugin+'@'+item.pluginMarketplace : item.plugin
}

function identity(kind, item) {
  return kind === 'plugins' ? item.name+'@'+item.marketplace : item.name
}

function pluginSummary(item) {
  if (!item.skills || !item.servers) return 'Tool details unavailable'
  const count = (n, noun) => n+' '+noun+(n === 1 ? '' : 's')
  return [count(item.skills.length,'skill'), count(item.servers.length,'MCP server')].join(' · ')
}

function matchesTool(s, query) {
  return !query || [s.title, s.name, pluginName(s), s.description, s.short, s.path, transportType(s), s.endpoint,
    s.marketplace, s.developer, s.gitAuthor, s.skillAuthor, s.version, s.profile, ...(s.skills || []), ...(s.servers || []),
    ...(s.locations || []).flatMap(loc => [loc.label, loc.path]),
    s.included ? 'included with codex' : ''].some(v => v?.toLowerCase().includes(query))
}

// Native reads can finish in any order. Each view accepts only its most recent request.
let nextInventoryId = 0
function receiveInventory(id, data) {
  const list = toolLists.find(list => list.requestId === id)
  if (list) list.receive(data)
  else catalog.receive(id, data)
}

class Inventory {
  constructor(id, title, prefix, noun, glyph, groups) {
    Object.assign(this, {id, title, prefix, noun, glyph, groups})
    this.groupOverrides = new Map()
    this.changes = new Map()
    this.source = this.group = 'all'
    this.query = ''
    this.invalidate()
  }

  get loading() { return this.requestId !== null }
  get visible() { return page === 'editor' && activeTab === this.id }
  get fresh() { return !installed(p.name) }
  invalidate({keepChanges = false, saved} = {}) {
    if (!keepChanges) this.changes.clear()
    this.expected = saved
    this.items = this.requestId = null
    this.error = ''
    this.issues = 0
  }
  pendingPlugin(item) {
    if (!item.pluginMarketplace) return
    for (const {item:parent, enabled} of inventories.plugins.changes.values()) {
      if (identity('plugins', parent) === pluginName(item)) return enabled ?? parent.globalEnabled
    }
  }
  disabledByPlugin(item) {
    // Preview deactivation immediately. A saved-off plugin must be enabled and
    // rediscovered before its children can be edited safely.
    return item.disabledByPlugin || this.pendingPlugin(item) === false
  }
  personalPath(item) {
    if (this.id !== 'skills' || item.category !== 'personal' || !item.path) return ''
    return !this.items || this.items.some(s => s.key !== item.key && s.name === item.name) ? item.path : ''
  }
  onlyServerBlocker() {
    // An MCP save cannot turn off a live server hidden by a pending plugin
    // change, or pin a server that won't appear until the plugin is enabled.
    if (this.items.some(s => !s.editable && s.enabled)) return 'A managed server is enabled.'
    const activating = [...inventories.plugins.changes.values()].some(({item,enabled}) =>
      !item.enabled && (enabled ?? item.globalEnabled) && item.servers?.length !== 0)
    if (activating || this.items.some(s => s.disabledByPlugin ? this.pendingPlugin(s) === true : this.pendingPlugin(s) === false)) {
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
    else this.changes.set(item.key, {enabled, item})
  }
  payload() {
    return [...this.changes].map(([key, change]) => ({key, enabled:change.enabled}))
  }
  element(suffix) { return $(this.prefix+suffix) }
  filterId(key) { return (this.id === 'skills' ? 'filter' : this.prefix+'Filter')+key }
  defaultGroup(item) { return this.id === 'mcps' ? 'installed' : item.category }
  groupFor(item) {
    return this.groupOverrides.get(item.groupKey || item.key) ?? this.defaultGroup(item)
  }
  setGroup(item, group) {
    // A catalog entry may identify a particular installation of the same tool.
    const key = item.groupKey || item.key
    if (!group || group === this.defaultGroup(item)) this.groupOverrides.delete(key)
    else this.groupOverrides.set(key, group)
  }
  readGroups(data) {
    if (this.id === 'plugins') return
    const custom = new Set(data.customKeys)
    for (const item of data[this.id]) {
      const group = this.id === 'skills' ? data.skillGroups?.[item.key] : custom.has(item.groupKey || item.key) ? 'custom' : null
      this.setGroup(item, Object.hasOwn(this.groups, group) ? group : null)
    }
  }
  matchesSource(item) {
    // Keep rows in place while switches are staged. Filter by the saved state.
    const value = this.id === 'plugins' ? (item.enabled ? 'enabled' : 'disabled') : item.category
    return this.source === 'all' || this.source === value
  }

  html() {
    const k = this.prefix
    return `<div id="${this.id}" role="tabpanel" aria-labelledby="${this.id}Tab" class="inventory" hidden>
      <div class="inventory-toolbar">
        <div class="skill-tools">
          <b id="${k}Count" role="status"></b>
          ${this.id === 'mcps' && p.name ? '<button id="mcpOnly" aria-haspopup="dialog" disabled>Only this server…</button>' : ''}
          <input id="${k}Search" type="search" aria-label="Search ${this.noun}s" placeholder="Search ${this.noun}s" spellcheck="false" autocomplete="off">
          <button id="${k}Filter" aria-expanded="false" aria-controls="${k}Options">${icon('sliders')}Filter</button>
          <button id="refresh${this.title}" title="Refresh ${this.title}" aria-label="Refresh ${this.title}">${icon('refresh')}</button>
        </div>
        <div class="actions filter-options" id="${k}Options" hidden>
          <div id="${k}Filters" class="segments" role="group" aria-label="Filter by group"></div>
          ${this.id === 'mcps' ? '<select id="mcpSource" aria-label="Filter MCP servers by source"></select>' : ''}
          ${this.id === 'plugins' ? '<select id="pluginSource" aria-label="Filter plugins by saved state"></select>' : ''}
        </div>
      </div>
      <p class="inventory-warning" id="${k}Warning" role="alert" hidden></p>
      <div id="${k}Results" class="inventory-results"></div>
    </div>`
  }

  open() {
    click('refresh'+this.title, () => this.refresh())
    if (this.id === 'mcps') click('mcpOnly', () => this.chooseServer())
    click(this.prefix+'Filter', () => {
      this.expanded = !this.expanded
      this.renderFilters()
    })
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
    if (!this.items && !this.loading && !this.error) this.refresh()
    else this.render()
  }

  refresh() {
    if (this.loading) return
    this.requestId = ++nextInventoryId
    this.error = ''
    this.render()
    send({action:this.id, scope:this.fresh ? '' : p.name, id:this.requestId})
  }

  receive(data) {
    this.requestId = null
    if (!Array.isArray(data[this.id])) {
      this.error = (data.error || 'Codex didn’t return this list.')+(this.items ? ' Showing the previous list.' : '')
    } else {
      this.items = data[this.id]
      this.readGroups(data)
      this.issues = data.issues || 0
      if (this.expected && !this.issues) {
        const mismatch = this.expected.some(({key, enabled}) => {
          const item = this.items.find(s => s.key === key)
          // Disabled manifests report availability, not the saved child preference.
          if (item?.disabledByPlugin) return false
          return !item || item.enabled !== (enabled ?? item.globalEnabled) ||
            (p.name && item.overridden !== (enabled !== null))
        })
        if (mismatch) this.error = 'Saved, but Codex reports different settings. Check for overrides and refresh.'
        this.expected = null
      }
      if (this.source !== 'all' && !this.items.some(s => this.matchesSource(s))) this.source = 'all'
    }
    if (this.visible) this.render()
  }

  render() {
    const list = this.items || []
    $('refresh'+this.title).disabled = this.loading
    const warning = this.element('Warning')
    const missing = this.items && [...this.changes.keys()].some(key => !list.some(s => s.key === key && s.editable))
    warning.textContent = this.error || (this.issues ? 'This list may be incomplete. Refresh before making changes.' :
      missing ? 'A pending tool is unavailable. Review your edits to revert it.' : '')
    warning.hidden = !warning.textContent
    this.element('Search').disabled = !list.length && !this.query
    if (this.id === 'mcps' && p.name) {
      const reason = this.serverChoiceBlocker()
      $('mcpOnly').disabled = !!reason
      $('mcpOnly').title = reason || 'Enable one MCP server and disable the others for this profile'
    }
    this.renderFilters()
    this.renderResults()
  }

  renderFilters() {
    const list = this.items || []
    this.element('Options').hidden = !this.expanded
    const filter = this.element('Filter')
    filter.setAttribute('aria-expanded', String(!!this.expanded))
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
    if (!groups.some(([key]) => this.group === key)) this.group = 'all'
    this.element('Filters').innerHTML = groups.map(([key, label, n]) =>
      `<button id="${this.filterId(key)}" aria-pressed="${this.group === key}">${label}<span>${n}</span></button>`).join('')
    const mark = () => {
      filter.innerHTML = icon('sliders')+(this.group === 'all' && this.source === 'all' ? 'Filter' : 'Filtered')
    }
    mark()
    for (const [key] of groups) {
      click(this.filterId(key), () => {
        this.group = key
        mark()
        for (const [k] of groups) $(this.filterId(k)).setAttribute('aria-pressed', String(k === key))
        this.renderResults()
        $(this.id).scrollTop = 0
      })
    }
  }

  renderResults() {
    const results = this.element('Results')
    results.setAttribute('aria-busy', String(this.loading))
    const count = this.element('Count')
    count.textContent = this.loading ? 'Reading from Codex…' : !this.items ? 'List unavailable' :
      this.items.filter(item => this.enabled(item)).length+' of '+this.items.length+' enabled'
    if (!this.items) {
      results.innerHTML = ''
      return
    }
    const query = this.query.trim().toLowerCase()
    const matches = []
    this.items.forEach((item,i) => {
      if (this.group !== 'all' && this.groupFor(item) !== this.group) return
      if (this.matchesSource(item) && matchesTool(item, query)) matches.push(i)
    })
    const noun = this.noun+'s'
    const empty = !this.items.length ? (this.id === 'mcps' ? 'No MCP servers configured.' : 'Codex reported no installed '+noun+'.') :
      'No '+noun+' match these filters.'
    results.innerHTML = matches.map(i => this.row(this.items[i],i)).join('') ||
      `<p class="skill-empty" role="status">${empty}</p>`
    for (const i of matches) {
      const item = this.items[i]
      const id = this.prefix+'Switch'+i
      const update = enabled => {
        if (!item.editable || this.disabledByPlugin(item) || this.loading || this.error || this.issues || working) return
        if (enabled === null && !item.overridden) this.changes.delete(item.key)
        else this.stage(item, enabled)
        this.renderResults()
        $(id).focus({preventScroll:true})
        syncActions()
      }
      click(id, () => update(!this.enabled(item)))
      click(this.prefix+'Inherit'+i, () => update(null))
      click(this.prefix+'Info'+i, () => {
        lastEditorFocus = this.prefix+'Info'+i
        showPage(this.id, item)
      })
    }
  }

  row(s, i) {
    const label = s.title || s.name
    const key = identity(this.id,s)
    const changed = this.changes.has(s.key)
    const on = this.enabled(s)
    const blocked = this.disabledByPlugin(s)
    const readOnly = !s.editable || blocked
    const disabled = readOnly || this.loading || this.error || this.issues
    const override = changed ? this.changes.get(s.key).enabled !== null : s.overridden
    const parent = pluginName(s)
    const source = s.plugin ? `<span class="skill-plugin" title="${esc(parent)}">${icon('plugin')}<span>${esc(parent)}</span></span>` :
      this.id === 'plugins' ? `<small title="${esc(key)}">${esc(s.marketplace)} · ${pluginSummary(s)}</small>` :
      this.id === 'skills' && s.category !== this.groupFor(s) ? `<small>${sources[s.category]?.name || 'Other'}</small>` : ''
    const reason = blocked ? changed ? 'Applies when plugin is enabled' :
      this.pendingPlugin(s) === true ? 'Save to activate plugin' : 'Disabled by plugin' :
      !s.editable ? 'Managed elsewhere' : ''
    const name = [key, parent || this.personalPath(s)].filter(Boolean).join(' · ')
    return `<article class="inventory-row ${this.prefix}-row${changed ? ' edited' : ''}" data-key="${esc(s.key)}">
      <div class="item-content">
        <button class="plain tool-name" id="${this.prefix}Info${i}" title="View ${esc(name)} in Tool catalog">${esc(label)}</button>
        ${source}
      </div>
      ${reason ? `<span class="lock-note">${icon('lock')}${reason}</span>` : ''}
      ${p.name && !readOnly && override && s.globalEnabled !== null ?
        `<button class="plain inherit" id="${this.prefix}Inherit${i}" aria-label="Use global setting for ${esc(name)}"
          ${disabled ? 'disabled' : ''}>Use global</button>` : ''}
      <button id="${this.prefix}Switch${i}" class="item-switch" role="switch"
        aria-checked="${on}" aria-label="${esc(name)}" title="${esc(reason || (on ? 'Disable ' : 'Enable ')+name)}"
        ${disabled ? 'disabled' : ''}></button>
    </article>`
  }

  serverChoiceBlocker() {
    if (!this.items || this.loading || this.issues || this.error) return 'Wait for a complete server list or refresh.'
    return this.onlyServerBlocker() || (this.items.some(s => s.editable && !this.disabledByPlugin(s)) ?
      '' : 'No editable servers available.')
  }

  chooseServer() {
    if (!this.visible || !p.name || working || this.serverChoiceBlocker()) return
    const items = this.items
    const options = items.map((s,i) => s.editable && !this.disabledByPlugin(s) ?
      `<option value="${i}">${esc(s.name)} · ${esc(pluginName(s) || mcpSources[s.category])}</option>` : '').join('')
    popup('Only this server', `<label>MCP server<select id="onlyServer">${options}</select></label>
      <p>Turn off all other editable servers for ${esc(title(p.name))}, including those hidden by filters.</p>`,
      'Use only this server', () => {
        const selected = items[$('onlyServer').value]
        if (!this.visible || items !== this.items || this.serverChoiceBlocker() ||
            !selected?.editable || this.disabledByPlugin(selected)) return
        for (const server of items) {
          if (server.editable && !this.disabledByPlugin(server)) this.stage(server, server === selected, true)
        }
        this.renderResults()
        syncActions()
      })
    $('onlyServer').focus()
  }
}

const inventories = {
  skills: new Inventory('skills','Skills','skill','skill','library',skillGroups),
  mcps: new Inventory('mcps','MCPs','mcp','MCP server','server',mcpGroups),
  plugins: new Inventory('plugins','Plugins','plugin','plugin','plugin',pluginGroups)
}

const toolLists = Object.values(inventories)
const toolCount = () => toolLists.reduce((sum, list) => sum + list.changes.size, 0)
const hasSwitchChanges = () => toolCount() > 0

function resetInventories({keepChanges = false, saved = {}} = {}) {
  for (const list of toolLists) list.invalidate({keepChanges, saved:saved[list.id]})
}

function discardTools() {
  for (const list of toolLists) list.changes.clear()
  if (page === 'editor') inventories[activeTab]?.render()
  syncActions()
}

function toolPayload() {
  return Object.fromEntries(toolLists.filter(list => list.changes.size).map(list => [list.id, list.payload()]))
}

function previewTools(destination = null) {
  if (!installed(p.name)) return previewProfile(false, false, destination)
  if (hasSwitchChanges()) request('preview', {scope:p.name, tools:toolPayload()}, destination)
}

function toolReviewRows(tools) {
  return toolLists.flatMap(list => (tools[list.id] || []).map(({key,enabled}) => {
    const {item} = list.changes.get(key)
    const name = identity(list.id, item)
    const source = pluginName(item) || list.personalPath(item) || (list.id === 'plugins' ? (item.included ? 'Included with Codex' : '') :
      list.id === 'mcps' ? mcpSources[item.category] : sources[item.category]?.name)
    const value = on => on ? 'On' : 'Off'
    const before = value(item.enabled)+(p.name && !item.overridden && item.globalEnabled !== null ? ' (global)' : '')
    const after = enabled === null ? 'Use global · '+value(item.globalEnabled) : value(enabled)
    const note = list.pendingPlugin(item) === false ? 'Applies when the plugin is enabled again.' : ''
    const label = item.title || item.name
    return {list, key, label, name, source, before, after, note}
  }))
}

function reviewList(rows) {
  return `<div class="review-list">${rows.map(({list,label,name,source,before,after,note},i) =>
    `<div class="review-row">${icon(list.glyph)}
      <div><b>${esc(label)}</b>
        <small>${esc([list.title, label !== name && name, source].filter(Boolean).join(' · '))}</small>
        ${note ? '<small>'+note+'</small>' : ''}
      </div>
      <span>${before} → <b>${after}</b></span>
      <button class="plain" id="revertTool${i}" aria-label="Revert ${esc([name,source].filter(Boolean).join(' · '))}">Revert</button>
    </div>`).join('')}</div>`
}

function bindReverts(rows, destination) {
  rows.forEach(({list,key}, i) => click('revertTool'+i, () => {
    $('modal').close()
    list.changes.delete(key)
    if (page === 'editor') inventories[activeTab]?.render()
    syncActions()
    if (!installed(p.name) || hasSwitchChanges()) previewTools(destination)
    else if (destination !== null) proceed(destination)
  }))
}

function confirmTools(res, {scope, tools, destination}) {
  const rows = toolReviewRows(tools)
  const file = res.files?.[0] || (scope ? scope+'.config.toml' : 'config.toml')
  const intro = scope ? 'Only '+esc(title(scope))+' will change. Start a new session with <b>'+esc(command(scope))+'</b>.' :
    'Profiles that inherit these settings will also change.'
  popup('Review tools for '+title(scope),
    `<p>${intro} Agent settings are saved separately.</p>
     ${res.error ? '<p class="inventory-warning" role="alert">'+esc(res.error)+'</p>' : ''}
     ${reviewList(rows)}
     <p class="actions review-file">${icon('file')}<code>${esc(file)}</code></p>
     <p>Undo restores all these changes together. ${undoNotice}</p>`,
    res.error ? 'Close' : 'Save tools', res.error ? null : () => request('save', {scope, tools}, destination))
  bindReverts(rows, res.error ? null : destination)
}
