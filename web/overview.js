'use strict'

const overviewCategories = {
  mcps: {name:'MCP servers', column:'Server', glyph:'server'},
  skills: {name:'Skills', column:'Skill', glyph:'library'},
  plugins: {name:'Plugins', column:'Plugin', glyph:'plugin'},
  roles: {name:'Specialists', column:'Specialist', glyph:'agents'}
}
const overviewLibraries = Object.keys(inventories)

function overviewName(kind, item) {
  if (kind === 'roles') return roleName(item.name)
  if (kind === 'skills' || kind === 'plugins') return item.title || item.name
  if (item.name === 'cua_repl') return 'Computer use'
  if (item.name === 'node_repl') return 'Node REPL'
  if (item.name === 'codex_app') return 'Codex app'
  return title(item.name)
}

const serverBadges = new Map([
  ['airbnb',['globe','rose']], ['codex_app',['box','slate']], ['cua_repl',['display','blue']],
  ['figma',['palette','teal']], ['flights',['plane','blue']], ['github',['branch','slate']],
  ['node_repl',['terminal','green']], ['notion',['file','slate']], ['obsidian',['book','violet']],
  ['postgres',['database','blue']], ['redshift',['database','orange']], ['slack',['chat','violet']]
])

function overviewBadge(kind, item, tone) {
  if (kind === 'roles') return badgeHTML(roleBadge(item))
  if (kind === 'plugins') return badgeHTML({icon:'plugin', color:tone || 'blue'})
  if (kind === 'skills') return badgeHTML({icon:sources[item.category]?.icon || 'library', color:tone || 'teal'})
  const [icon, color] = serverBadges.get(item.name) || ['server','indigo']
  return badgeHTML({icon, color:tone || color})
}

function overviewValue(kind, item) {
  if (!item) return '<small>Unavailable</small>'
  if (kind === 'roles') return esc(item.model ? model(item.model) : 'Default')+
    '<small>'+esc(item.effort ? effort(item.effort) : 'Default')+'</small>'
  if (item.disabledByPlugin) return '<span class="switch-state">Disabled by plugin</span>'
  return item.enabled ? '<span class="switch-state on">On</span>' : '<span class="switch-state">Off</span>'
}

function overviewSource(kind, scope, item, globalKeys) {
  if (!item) return '—'
  if (!scope) return 'Global'
  if (kind === 'roles') {
    const shared = installed('').roles.find(r => r.name === item.name)
    if (!shared) return 'Profile only'
    return shared.source === item.source ? 'Shared' : 'Override'
  }
  // Profiles can introduce servers and plugins with no matching global entry.
  // A null globalEnabled can also mean a broad skill rule can't be reset individually.
  if (globalKeys && !globalKeys.has(item.key)) return 'Profile only'
  if (item.overridden) return 'Override'
  return globalKeys ? 'Inherited' : 'No override'
}

// Use opaque keys for tools. Two skills with the same name can come from different providers.
function overviewPairs(kind, items, other) {
  const key = item => kind === 'roles' ? item.name : item.key
  const left = new Map(items.map(r => [key(r),r]))
  const right = new Map(other?.map(r => [key(r),r]))
  return [...new Set([...left.keys(), ...right.keys()])].map(id => {
    const a = left.get(id), b = right.get(id)
    const different = !!other && (!a || !b || (kind === 'roles'
      ? a.source !== b.source || a.model !== b.model || a.effort !== b.effort
      : a.enabled !== b.enabled || !!a.disabledByPlugin !== !!b.disabledByPlugin))
    return {a, b, different, name:overviewName(kind, a || b)}
  }).sort((x,y) => y.different - x.different || x.name.localeCompare(y.name))
}

const overview = {
  kind:'mcps',
  cache:new Map(),
  pending:new Map(),
  nextId:0,

  get scopes() {
    return [...new Set([this.scope, this.compare, ''])].filter(name => name !== undefined)
  },

  html() {
    return `<main id="overview" hidden>
      <header class="row">
        <div><h1>Context overview</h1><p id="overviewHint"></p></div>
        <div class="actions">
          <button id="overviewRefresh" title="Read the latest tool and plugin lists from Codex">${icon('refresh')}Refresh</button>
        </div>
      </header>
      <div class="tool-scope">
        <label>Profile<select id="overviewScope"></select></label>
        <div class="actions" id="overviewComparison">
          <label>Compare<button id="overviewCompareToggle" class="item-switch" role="switch" aria-controls="overviewCompare"></button></label>
          <select id="overviewCompare" aria-label="Compare with"></select>
        </div>
      </div>
      <div class="overview-cards" role="group" aria-label="Context categories">
        ${Object.keys(overviewCategories).map(key => `<button id="overview${title(key)}"></button>`).join('')}
      </div>
      <section>
        <div class="row overview-tools">
          <h2 id="overviewCategory"></h2>
          <div class="actions">
            <label id="overviewFilter"><input type="checkbox" id="overviewDifferences">Differences only</label>
            <input type="search" id="overviewSearch" aria-label="Search context" placeholder="Search" spellcheck="false" autocomplete="off">
          </div>
        </div>
        <p id="overviewSummary" role="status"></p>
        <p id="overviewWarning" class="inventory-warning" role="alert" hidden></p>
        <div id="overviewTable"><table aria-labelledby="overviewCategory">
          <thead id="overviewHead"></thead><tbody id="overviewRows"></tbody>
        </table></div>
      </section>
      <p id="overviewNote"></p>
    </main>`
  },

  open() {
    const selected = p.name
    this.scope = installed(selected) ? selected : ''
    this.compare = undefined
    this.selectKind(this.kind)
    $('overviewHint').textContent = dirty() || hasSwitchChanges()
      ? 'Saved settings only. Pending edits are excluded.' : 'Saved settings for new sessions'
    click('overviewRefresh', () => this.refresh())
    for (const kind of Object.keys(overviewCategories)) {
      click('overview'+title(kind), () => { this.selectKind(kind); this.render() })
    }
    $('overviewScope').onchange = event => {
      if (event.target.value === this.compare) this.compare = this.scope
      this.scope = event.target.value
      this.selectProfiles()
    }
    $('overviewComparison').hidden = state.profiles.length < 2
    const picker = $('overviewCompare')
    const showPicker = show => {
      picker.hidden = !show
      $('overviewCompareToggle').setAttribute('aria-checked', String(show))
    }
    showPicker(false)
    click('overviewCompareToggle', () => {
      showPicker(picker.hidden)
      if (picker.hidden && this.compare !== undefined) {
        this.compare = undefined
        this.differences = $('overviewDifferences').checked = false
        this.selectProfiles()
      }
    })
    picker.onchange = event => {
      this.compare = event.target.value
      this.selectProfiles()
    }
    $('overviewDifferences').onchange = event => {
      this.differences = event.target.checked
      $('overviewTable').scrollTop = 0
      this.renderTable()
    }
    $('overviewSearch').oninput = event => {
      this.query = event.target.value.trim().toLowerCase()
      $('overviewTable').scrollTop = 0
      this.renderTable()
    }
    this.refresh()
  },

  selectKind(kind) {
    this.kind = kind
    $('overviewTable').scrollTop = 0
    this.query = $('overviewSearch').value = ''
    this.differences = $('overviewDifferences').checked = false
    $('overviewCategory').textContent = overviewCategories[kind].name
    const notes = {
      mcps:'These switches show which servers are enabled. Project settings can change which tools a session sees.',
      skills:'Enabled skills are available to Codex. Full instructions load when a skill is used.',
      plugins:'Disabling a plugin makes its skills and MCP servers unavailable. Their individual settings stay saved.',
      roles:'New Codex sessions use the specialists available to the selected profile. Default means the specialist has no explicit override.'
    }
    $('overviewNote').innerHTML = icon('info')+'<span>'+notes[kind]+'</span>'
  },

  refresh() {
    this.cache.clear()
    this.selectProfiles()
  },

  selectProfiles() {
    const options = omit => state.profiles.filter(r => r.name !== omit).map(({name}) =>
      `<option value="${esc(name)}">${esc(title(name))}</option>`).join('')
    $('overviewScope').innerHTML = options()
    $('overviewScope').value = this.scope
    // The empty string is a real choice (Global defaults), distinct from the prompt.
    $('overviewCompare').innerHTML = '<option disabled selected>Choose a profile…</option>'+options(this.scope)
    const comparing = this.compare !== undefined
    if (comparing) $('overviewCompare').value = this.compare
    $('overviewFilter').hidden = !comparing
    $('overviewTable').className = comparing ? 'comparing' : ''
    $('overviewTable').scrollTop = 0
    this.read()
    this.render()
  },

  // Include Global defaults to identify inherited settings even in single-profile view.
  // Bound concurrent CLI work even on rapid profile switches.
  // A reply holds its original cache entry, so refresh can detach stale reads safely.
  read() {
    for (const scope of this.scopes) {
      if (!this.cache.has(scope)) this.cache.set(scope, {roles:{items:installed(scope).roles}})
    }
    for (const kind of overviewLibraries) {
      for (const scope of this.scopes) {
        if (this.pending.size >= 4) return
        const profile = this.cache.get(scope)
        if (profile[kind]) continue
        const id = ++this.nextId
        profile[kind] = {}
        this.pending.set(id, {profile,kind,scope})
        send({action:'overview', kind, scope, id})
      }
    }
  },

  receive(id, data) {
    const request = this.pending.get(id)
    if (!request) return
    this.pending.delete(id)
    const {profile, kind, scope} = request
    // A partial list cannot distinguish a missing item from a discovery failure.
    if (data.issues) profile[kind] = {error:'Codex returned an incomplete list.'}
    else if (Array.isArray(data[kind])) profile[kind] = {items:data[kind]}
    else profile[kind] = {error:data.error || 'Codex didn’t return this list.'}
    if (page !== 'overview') return
    this.read()
    if (profile === this.cache.get(scope) && (!scope || scope === this.scope || scope === this.compare)) this.render()
  },

  render() {
    const current = this.cache.get(this.scope)
    const loading = this.scopes.some(name => overviewLibraries.some(kind => {
      const result = this.cache.get(name)[kind]
      return !result?.items && !result?.error
    }))
    for (const [kind, category] of Object.entries(overviewCategories)) {
      const card = $('overview'+title(kind))
      const {items, error} = current[kind] || {}
      const count = items?.filter(r => kind === 'roles' || r.enabled).length
      const total = items ? `<b>${count}</b> of ${items.length} ${kind === 'roles' ? 'available' : 'enabled'}` :
        error ? 'Unavailable' : 'Reading…'
      const bars = items?.length ? Math.min(items.length, 40) : 0
      const fill = bars && Math.round(count / items.length * bars)
      const segments = '<i class="filled"></i>'.repeat(fill)+'<i></i>'.repeat(bars-fill)
      card.setAttribute('aria-pressed', String(kind === this.kind))
      card.innerHTML = `<span class="actions">${icon(category.glyph)}${category.name}</span>
        <span class="overview-total">${total}</span><span class="overview-track" aria-hidden="true">${segments}</span>`
    }
    $('overviewRefresh').disabled = loading
    $('overview').setAttribute('aria-busy', String(loading))
    this.renderTable()
  },

  renderTable() {
    const {kind, scope, compare} = this
    const comparing = compare !== undefined
    const first = this.cache.get(scope)[kind]
    const second = this.cache.get(compare)?.[kind]
    const defaults = this.cache.get('')[kind]
    const issues = []
    for (const [name, result] of [[scope,first],[compare,second]]) {
      if (result?.error) issues.push(title(name)+' — '+result.error)
    }
    if (scope && compare !== '' && defaults?.error) issues.push('Couldn’t verify inheritance. '+defaults.error)
    $('overviewWarning').hidden = !issues.length
    $('overviewWarning').textContent = issues.join(' ')
    const comparison = comparing ? `<th>${esc(title(compare))}</th>` : ''
    $('overviewHead').innerHTML = `<tr><th>${overviewCategories[kind].column}</th><th>${esc(title(scope))}</th>
      ${comparison}<th>Setting source</th></tr>`
    const empty = text => `<tr><td colspan="${comparing ? 4 : 3}" class="skill-empty">${text}</td></tr>`
    const summary = $('overviewSummary')
    const rows = $('overviewRows')
    if (!first?.items || (comparing && !second?.items)) {
      const error = first?.error || second?.error
      summary.textContent = error ? 'Refresh to try again.' : 'Reading saved settings from Codex…'
      rows.innerHTML = empty(error ? 'List unavailable' : 'Loading…')
      return
    }
    const pairs = overviewPairs(kind, first.items, second?.items)
    const different = pairs.filter(row => row.different).length
    const globalKeys = kind !== 'roles' && defaults?.items && new Set(defaults.items.map(r => r.key))
    for (const row of pairs) row.source = overviewSource(kind,scope,row.a,globalKeys)
    const inherited = pairs.filter(row => ['Shared','Inherited'].includes(row.source)).length
    const difference = !comparing || !pairs.length ? '' : different
      ? `${different} of ${pairs.length} ${different === 1 ? 'differs' : 'differ'} from ${title(compare)}. `
      : `All settings match ${title(compare)}. `
    const origin = !scope ? 'These are the defaults for named profiles.' : kind === 'roles'
      ? `${inherited} shared and ${first.items.length-inherited} private or overridden.`
      : !globalKeys ? '' : `${inherited} inherited from global defaults and ${first.items.length-inherited} set in this profile.`
    summary.textContent = difference+origin
    const visible = pairs.filter(({a,b,different,name}) => {
      const item = a || b
      return (!this.differences || different) && [name,item.name,item.plugin,item.marketplace].join(' ').toLowerCase().includes(this.query)
    })
    rows.innerHTML = visible.map(({a,b,name,source}) => {
      const item = a || b
      const local = source === 'Override' || source === 'Profile only'
      const glyph = local ? 'sliders' : scope ? 'link' : 'globe'
      const subtitle = kind === 'plugins' ? item.name+'@'+item.marketplace : pluginName(item)
      const extra = subtitle ? `<small>${esc(subtitle)}</small>` : ''
      return `<tr>
        <td><div class="actions overview-name" title="${esc(item.name)}">${overviewBadge(kind,item)}<span>${esc(name)}${extra}</span></div></td>
        <td>${overviewValue(kind,a)}</td>${comparing ? '<td>'+overviewValue(kind,b)+'</td>' : ''}
        <td><span class="actions overview-source ${local ? 'local' : ''}">${a ? icon(glyph) : ''}${source}</span></td>
      </tr>`
    }).join('') || empty(!pairs.length ? 'No items to show.' : this.query ? 'No matching items.' : 'No differences between these profiles.')
  }
}

function receiveOverview(id, data) { overview.receive(id, data) }
