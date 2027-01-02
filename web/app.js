'use strict'

const $=id=>document.getElementById(id), esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
let state, base, p, timer, standardChoice, ultraChoice
let working = false, pending, lastToolSave
let page = 'editor', activeTab = 'agents', lastEditorFocus = ''
const tabs = ['agents', ...Object.keys(inventories)]
const send = x => window.webkit.messageHandlers.profiles.postMessage(x)
const click = (id, fn) => { if ($(id)) $(id).onclick = fn }
const title = n => n ? n[0].toUpperCase()+n.slice(1) : 'Global defaults'
const effort = e => e === 'xhigh' ? 'Extra high' : title(e)
const model = m => m.replace(/^gpt-([\d.]+)(?:-(.+))?$/, (_, ver, name) => 'GPT-'+ver+(name ? ' '+title(name) : ''))
const roleName = n => n === 'ci_investigator' ? 'CI investigator' : title(n.replaceAll('_',' '))
const models = () => state.models.map(m => m.id)
const definition = id => state.models.find(m => m.id === id)
const levels = id => definition(id)?.efforts || []
const special = e => e === 'ultra' || e === 'persistent'
const regular = id => levels(id).filter(e => !special(e))
const mode = entry => special(entry.effort) ? entry.effort : 'standard'
const fallback = id => definition(id)?.defaultEffort || (regular(id).includes('medium') ? 'medium' : regular(id)[0])
const installed = name => state.profiles.find(r => r.name === name)
const sharedRole = role => installed('').roles.some(r => r.name === role.name)
const dirty = () => JSON.stringify(base) !== JSON.stringify(p)

const themes = {system: 'Match macOS', light: 'Light', dark: 'Dark'}
const systemDark = window.matchMedia('(prefers-color-scheme: dark)')
let theme = Object.hasOwn(themes, window.initialTheme) ? window.initialTheme : 'system'
function applyAppearance() {
  document.documentElement.dataset.appearance = theme === 'system' ? (systemDark.matches ? 'dark' : 'light') : theme
  document.querySelectorAll('[data-theme]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.theme === theme)))
}
systemDark.addEventListener('change', applyAppearance)
applyAppearance()

function setTheme(choice) {
  if (!Object.hasOwn(themes, choice) || choice === theme) return
  theme = choice
  applyAppearance()
  send({action: 'theme', value: theme})
}

function showPage(next, selection) {
  if (!state || working || $('modal').open || $('groupConfirm').open) return
  const returning = next === 'editor' && page !== next
  page = next
  for (const id of ['editor','settings','overview']) $(id).hidden = id !== page
  $('catalog').hidden = !inventories[page]
  for (const id of ['overview', ...Object.keys(inventories)]) {
    $(id+'Nav').setAttribute('aria-current', page === id ? 'page' : 'false')
  }
  $('currentNav').setAttribute('aria-current', page === 'editor' ? 'page' : 'false')
  if (page === 'overview') overview.open()
  if (inventories[page]) catalog.open(page, selection)
  if (page === 'editor') {
    showTab(activeTab)
    if (returning) $(lastEditorFocus)?.focus({preventScroll:true})
  }
}

function showTab(tab) {
  activeTab = tab
  for (const id of tabs) {
    $(id).hidden = id !== tab
    $(id+'Tab').setAttribute('aria-selected', String(id === tab))
    $(id+'Tab').tabIndex = id === tab ? 0 : -1
  }
  inventories[tab]?.open()
  syncActions($('limit').getAttribute('aria-invalid') !== 'true')
}

function bindTabs() {
  for (const [index,id] of tabs.entries()) {
    click(id+'Tab', () => showTab(id))
    $(id+'Tab').onkeydown = event => {
      const next = {ArrowLeft:index-1, ArrowRight:index+1, Home:0, End:tabs.length-1}[event.key]
      if (next === undefined) return
      event.preventDefault()
      const tab = tabs[(next+tabs.length)%tabs.length]
      showTab(tab)
      $(tab+'Tab').focus()
    }
  }
}

function showSettings() { showPage('settings') }
window.addEventListener('keydown', event => {
  if (event.key === 'Escape' && page !== 'editor' && !$('modal').open) {
    if (event.target?.type === 'search' && event.target.value) return
    if (inventories[page] && catalog.editing) $('catalogEdit').click()
    else showPage('editor')
  }
})

function request(action, other = {}, destination = null) {
  if (working) return
  pending = {action, ...other, destination}
  working = true
  $('app').inert = true
  if (other.profile) {
    // Keep local launch flags and icons out of Codex configuration.
    const {options, roles, ...profile} = other.profile
    other = {...other,profile:{...profile,roles:roles.map(({badge, ...settings}) => settings)}}
  }
  send({action, revision: state?.revision ?? null, ...other})
}

function notify(s) {
  clearTimeout(timer)
  $('toast').textContent = s
  timer = setTimeout(() => $('toast').textContent = '', 4200)
}

// Escape dismisses only the top dialog and keeps its parent and draft intact.
function showNestedDialog(dialog) {
  dialog.onkeydown = event => {
    if (event.key !== 'Escape') return
    event.preventDefault()
    event.stopPropagation()
    dialog.close()
  }
  dialog.showModal()
}

function popup(heading, html, ok, cb) {
  const m = $('modal')
  m.innerHTML = `<h2 id="modalTitle">${esc(heading)}</h2>${html}
    <div class="actions">
      ${cb ? '<button id="cancel">Cancel</button>' : ''}
      <button class="primary" id="go">${esc(ok)}</button>
    </div>`
  m.showModal()
  if (cb) click('cancel', () => m.close())
  click('go', () => {
    if ($('name') && !$('name').reportValidity()) return
    m.close()
    if (cb) cb()
  })
}

function discardAgents() {
  p = structuredClone(base)
  rememberEffort()
  draw()
}

// A destination belongs to a single review. Cancel or failure never queues a later switch.
function proceed(destination) {
  const fresh = !installed(p.name)
  const agents = dirty(), tools = !fresh && hasSwitchChanges()
  if (!agents && !tools) return choose(destination)
  const both = tools && agents
  const dialog = $('modal')
  const group = (id, glyph, summary) => `<div class="review-row">
    ${icon(glyph)}<div><b>${fresh ? 'New profile' : id}</b><small>${summary}</small></div>
    <button id="discard${id}" class="plain discard">${both ? 'Discard' : 'Discard and switch'}</button>
    <button id="review${id}" ${both ? '' : 'class="primary"'}>${both ? 'Review '+id.toLowerCase() : 'Review and save'}</button>
  </div>`
  const count = toolCount()
  dialog.innerHTML = `<h2 id="modalTitle">Switch to ${esc(title(destination))}?</h2>
    <p>Save or discard ${both ? 'each set of edits' : 'your edits'} in ${esc(title(p.name))} before switching.</p>
    <div class="review-list">
      ${tools ? group('Tools','plugin', count+' pending '+(count === 1 ? 'change' : 'changes')) : ''}
      ${agents ? group('Agents','agents', fresh ? 'Install agents and tools together' : 'Agent settings') : ''}
    </div><div class="actions"><button id="stay">Stay in ${esc(title(p.name))}</button></div>`
  click('stay', () => dialog.close())
  click('discardTools', () => {
    dialog.close()
    discardTools()
    proceed(destination)
  })
  click('discardAgents', () => {
    dialog.close()
    if (!both) return choose(destination)
    discardAgents()
    proceed(destination)
  })
  click('reviewTools', () => { dialog.close(); previewTools(destination) })
  click('reviewAgents', () => { dialog.close(); previewProfile(false, false, destination) })
  dialog.showModal()
  $('stay').focus()
}

function rememberEffort() {
  standardChoice = mode(p) === 'standard' ? p.effort : regular(p.model).includes('high') ? 'high' : fallback(p.model)
  ultraChoice = p.ultraEffort || (p.model === base.catalogModel && base.catalogEffort) || ''
}

function choose(key, next = 'editor') {
  base = installed(key) || installed('')
  p = structuredClone(base)
  lastEditorFocus = ''
  resetInventories()
  page = next
  rememberEffort()
  draw(true)
}

function ultraSettings(entry) {
  const root = installed('')
  const local = installed(entry.name)
  const external = local?.catalog === 'external' || (local?.catalog !== 'managed' && root.catalog === 'external')
  const inherited = entry.name && root.catalogModel === entry.model && root.catalogEffort
  const automatic = inherited || definition(entry.model)?.ultraDefault
  const autoLabel = (inherited ? 'Inherit' : 'Auto') + (automatic ? ' · '+effort(automatic) : '')
  return {external, autoLabel, inherited}
}

function leadSummary(entry) {
  let label = model(entry.model)+' · '+title(mode(entry))
  if (entry.effort === 'persistent') return label+' · Managed by Codex'
  if (entry.effort !== 'ultra') return label+' · '+effort(entry.effort)
  const {external, autoLabel} = ultraSettings(entry)
  return label+' · '+(external ? 'External catalog' : entry.ultraEffort ? effort(entry.ultraEffort) : autoLabel)
}

function confirmProfileDeletion(name, files) {
  const warning = dirty() || hasSwitchChanges()
    ? '<p>Unsaved edits to this profile, including tool switches, will be discarded.</p>' : ''
  popup('Delete '+title(name)+'?',
    `<p>The saved profile and the files below will be deleted. Global defaults and shared specialists will stay unchanged.</p>
     <div class="changes">${files.map(esc).join('<br>')}</div>${warning}
     <p>Use <b>Undo last save</b> to restore the saved profile before your next save.</p>
     <p>${undoNotice}</p>`,
    'Delete profile', () => request('save', {deleteProfile:name}))
  $('go').className = 'destructive'
  $('cancel').focus()
}

function confirmReview(res, {profile:review, destination}) {
  if (!res.files.length) { notify('No settings changed.'); return }
  const global = !review.name
  const exists = !!installed(review.name)
  const old = installed(review.name) || installed('')
  const additions = review.roles.filter(role => role.new)
  const removals = review.roles.filter(role => role.remove)
  const summaries = [
    leadSummary(review),
    'Subagents · '+(review.defaultModel ? model(review.defaultModel) : 'Same as lead')+' · '+
      (review.defaultEffort ? effort(review.defaultEffort) : 'Automatic')+' · limit '+review.limit
  ]
  const switches = review.tools ? toolReviewRows(review.tools) : []
  for (const role of review.roles) {
    if (role.remove) {
      const name = roleName(role.name)
      if (global) {
        const inheriting = state.profiles.filter(profile => profile.name &&
          profile.roles.some(r => r.source === role.source)).map(profile => title(profile.name))
        summaries.push('Remove '+name+' from '+new Intl.ListFormat('en').format(['Global defaults', ...inheriting]))
      } else {
        summaries.push(sharedRole(role) ? 'Remove '+name+' override · Use global specialist' :
          'Remove '+name+' from '+title(review.name)+' only')
      }
      continue
    }
    const prev = old.roles.find(a => a.name === role.name)
    if (!prev || prev.effort !== role.effort || prev.model !== role.model) {
      summaries.push((role.new ? 'New specialist · ' : '')+roleName(role.name)+' · '+(role.model ? model(role.model) : 'Default model')+' · '+
                     (role.effort ? effort(role.effort) : 'Default effort'))
    }
  }
  const files = res.files.map(f => (res.removed?.includes(f) ? 'Remove ' : 'Write ')+f)
  const notes = []
  if (review.tools?.plugins) notes.push('Disabled plugins keep their individual skill and MCP settings.')
  if (global && p.name && p.roles.some(role => !sharedRole(role))) notes.push('Profile-only specialists stay in '+esc(title(p.name))+'.')
  if (res.files.some(f => f.startsWith('profile-editor-roles/') && !res.removed?.includes(f) && !additions.some(r => f === specialPath(r.name)))) {
    notes.push('Specialist overrides include a copy of their instructions.')
  }
  if (review.ultraEffort && res.files.some(f => f.startsWith('profile-editor-catalogs/'))) {
    notes.push('This Ultra effort uses a copy of the current Codex model list. Refresh the copy when models change.')
  }
  const intro = global ? 'These changes affect new Codex sessions and profiles that inherit these settings.' :
    'Use <b>'+esc(command(review.name))+'</b> to start a new session with these settings. Global defaults stay unchanged.'
  const definitions = additions.map(role => `<details class="definition">
    <summary>${badgeHTML(roleBadge(role))}${esc(role.name)} · ${global ? 'All profiles' : esc(title(review.name))+' only'}</summary>
    <p>${esc(role.description)}</p>${extraSettings(role)}<pre>${esc(role.instructions)}</pre></details>`).join('')
  if (res.files.includes('AGENTS.md')) {
    if (review.refreshDelegation) {
      notes.push('Kittiwake will replace only its marked section. Codex already lists the specialists available in each session.')
    } else {
      notes.push(res.delegation
        ? 'Kittiwake will add a short delegation instruction for all profiles. Subagents use additional tokens.'
        : 'Kittiwake will remove its delegation section. Other instructions still apply.')
    }
  } else if (additions.length || removals.length) {
    notes.push('Your AGENTS.md rules stay unchanged.')
  }
  if (removals.length && global) notes.push('Profiles with their own copies keep them.')
  const delegation = res.delegation ? `<details class="definition"><summary>Generated AGENTS.md section</summary>
    <pre>${esc(res.delegation)}</pre></details>` : ''
  popup(global ? 'Apply global defaults?' : (exists ? 'Update ' : 'Install ')+title(review.name)+'?',
    `<p>${intro}</p><div class="changes">${summaries.map(esc).join('<br>')}</div>${definitions}${delegation}${switches.length ? reviewList(switches) : ''}
     <p class="file-label">File changes</p><div class="changes">${files.map(esc).join('<br>')}</div>
     ${notes.length ? '<p>'+notes.join(' ')+'</p>' : ''}
     <p>${undoNotice}</p>`,
    removals.length ? 'Confirm removal'+(removals.length > 1 ? 's' : '') :
      global ? 'Apply defaults' : exists ? 'Update profile' : 'Install profile',
    () => request('save', {profile: review, overwrite: exists}, destination))
  if (switches.length) bindReverts(switches, destination)
}

const undoNotice = 'This save replaces the last undo copy. It can contain credentials and is stored unencrypted in your Codex home. You can delete it in Settings.'

function syncUndo() {
  $('undo').disabled = $('clearUndo').disabled = !state.undo
  $('undoStatus').textContent = state.undo ? 'An undo copy is saved on this Mac.' : 'No undo copy is saved.'
}

function receive(res) {
  working = false
  $('app').inert = false
  const {action, profile, tools, scope, deleteProfile, renameProfile, destination} = pending
  if (res.error) {
    if (renameProfile) reportDirty()
    if (tools && action === 'preview') return confirmTools(res, pending)
    if (profile?.tools && action === 'preview') {
      const rows = toolReviewRows(profile.tools)
      popup('Couldn’t preview '+title(profile.name), '<p>'+esc(res.error)+'</p>'+reviewList(rows), 'Close')
      bindReverts(rows, null)
      return
    }
    popup('Couldn’t finish', '<p>'+esc(res.error)+'</p>', state ? 'Close' : 'Retry', state ? null : () => request('load'))
    return
  }
  if (action === 'preview') {
    if (renameProfile) confirmRename(res, renameProfile)
    else if (deleteProfile) confirmProfileDeletion(deleteProfile, res.removed)
    else if (tools) confirmTools(res, pending)
    else confirmReview(res, pending)
    return
  }
  if (action === 'clearUndo') {
    state.undo = res.undo
    state.undoVersion = res.undoVersion
    lastToolSave = null
    syncUndo()
    notify('Undo copy deleted. Your settings are unchanged.')
    return
  }
  const installing = profile && !installed(profile.name)
  const restored = action === 'undo' && res.profiles.find(r => r.name && !installed(r.name))
  const undoTools = action === 'undo' && lastToolSave
  state = res
  catalog.invalidate()
  lastToolSave = null
  if (renameProfile) return finishRename(renameProfile)
  if (deleteProfile) {
    choose('')
    notify(title(deleteProfile)+' deleted. Use Undo last save to restore it.')
    return
  }
  if (tools || undoTools) {
    if (tools) lastToolSave = {scope}
    // Switch saves leave the entire agent draft alone. Undo can target a different profile.
    if (tools || undoTools.scope === p.name || !undoTools.scope) {
      resetInventories({saved:tools})
      if (page === 'editor' && inventories[activeTab]) inventories[activeTab].open()
    }
    syncUndo()
    syncActions()
    if (page === 'overview') overview.open()
    if (inventories[page]) catalog.open(page)
    notify(undoTools ? 'Previous tool settings restored.' : scope ?
      'Saved '+title(scope)+'. Start a new session with '+command(scope)+'.' :
      'Saved global defaults. Restart Codex to use the changes.')
  } else if (profile) {
    if (installing) saveProfileOptions(profile.name, profile.options || {})
    commitDraftBadges(profile, res)
    if (installing || profile.name !== p.name) choose(profile.name)
    else {
      base = installed(profile.name)
      discardAgents()
    }
    notify(installing ? 'Profile installed. Start a new session to use it.' : 'Agent settings saved for new sessions.')
  } else {
    choose(restored?.name ?? base?.name ?? '', page)
    if (action === 'undo') notify('Previous settings restored.')
  }
  if (destination !== null) proceed(destination)
}

function duplicate() {
  const fresh = !installed(p.name)
  const intro = fresh ? `<p>This replaces the unsaved ${esc(title(p.name))} draft and keeps its model, agent and tool choices.</p>` :
    `<p>Start with the model and agent settings shown for ${esc(title(p.name))}.</p>
    <p>Skills, MCPs and plugins start with global defaults. Choose switches on those tabs before installing the profile.</p>
    ${p.roles.some(r => r.remove) ? '<p>Creating a profile leaves existing files unchanged. The new profile inherits saved global specialists.</p>' : ''}`
  const warning = !fresh && hasSwitchChanges()
    ? '<p>Creating the draft will discard all pending tool edits to '+esc(title(p.name))+'.</p>' : ''
  popup('New profile', `${intro}${warning}
    <label>Profile name<input id="name" required maxlength="64" placeholder="e.g. release-review"
    pattern="[A-Za-z0-9_][A-Za-z0-9_\\-]*"></label>`, 'Create draft', () => {
    const v = $('name').value
    if (!/^[a-zA-Z0-9_][a-zA-Z0-9_-]*$/.test(v) || state.profiles.some(r => r.name.toLowerCase() === v.toLowerCase())) {
      notify('Choose an unused name with letters, numbers, underscores or hyphens.')
      return
    }
    if (fresh) {
      renameDraft(v, optionsForName(p.name))
      page = 'editor'
      draw(true)
      return
    }
    // Staged deletions belong to the original profile. New profiles inherit saved globals.
    p.roles = p.roles.flatMap(r => r.remove
      ? structuredClone(installed('').roles.filter(saved => saved.name === r.name)) : [r])
    // A profile-only specialist needs its own definition in the new profile.
    for (const role of p.roles) {
      if (!role.new && role.source?.startsWith('profile-editor-roles/')) {
        role.template = {profile:base.name, name:role.name}
      }
      if (!sharedRole(role)) {
        role.badge = roleBadge(role)
        role.new = true
        delete role.source
      }
    }
    delete p.autoDelegate
    delete p.delegationStale
    p.name = v
    resetInventories()
    page = 'editor'
    draw(true)
  })
  $('name').focus()
}

function select(id, values, value, fmt, blank, label) {
  const options = blank ? ['', ...values] : [...values]
  if (!options.includes(value)) options.push(value)
  return `<select aria-label="${esc(label)}" id="${id}">${options.map(v =>
    `<option value="${esc(v)}" ${v === value ? 'selected' : ''}>${esc(v ? fmt(v) : blank)}</option>`).join('')}</select>`
}

function reportDirty() {
  send({action:'dirty', value:dirty() || hasSwitchChanges()})
}

function agentCount() {
  const fields = ['model','effort','ultraEffort','defaultModel','defaultEffort','limit']
  if (!p.name) fields.push('autoDelegate')
  const roles = p.roles.filter((role,i) => JSON.stringify(role) !== JSON.stringify(base.roles[i]))
  return roles.length + fields.filter(key => base[key] !== p[key]).length
}

function syncActions(valid = true) {
  const fresh = !installed(p.name)
  const agents = activeTab === 'agents' || fresh
  const changed = dirty()
  const count = toolCount()
  $('saved').hidden = changed || !!count || !valid
  $('save').hidden = !agents || !changed || !valid
  $('reset').hidden = !agents || (!changed && valid)
  $('apply').hidden = !agents || !p.name || changed || !!count || !valid
  $('limitError').hidden = valid
  $('limit').setAttribute('aria-invalid', String(!valid))
  $('toolReview').hidden = $('toolDiscard').hidden = agents || !count
  $('toolReview').textContent = 'Review tools ('+count+')'
  for (const id of tabs) {
    const size = id === 'agents' ? agentCount() : inventories[id].changes.size
    $(id+'Pending').hidden = !size
    $(id+'Pending').textContent = size
  }
  $('draftMark').hidden = !changed && !count
  reportDirty()
}

function sidebar(fresh) {
  const entries = fresh ? [...state.profiles, p] : state.profiles
  const nav = entries.map((r, i) => {
    const current = r.name === p.name
    const selected = current ? p : r
    return `<button data-index="${i}" title="${esc(title(r.name))}" ${current ? 'id="currentNav"' : ''}>
      ${profileIcon(selected)}<span>${esc(title(r.name))}</span>
      ${current ? '<b id="draftMark" aria-label="Unsaved changes">•</b>' : ''}
    </button>`
  }).join('')
  return `<aside>
    <div class="brand"><img class="mark" src="kittiwake.svg" alt="" draggable="false">Kittiwake</div>
    <div class="caption">Profiles</div>
    <nav aria-label="Profiles">${nav}</nav>
    <button class="create" id="new">${icon('add')}New profile</button>
    <div class="library-nav">
      <button id="overviewNav">${icon('chart')}<span>Context overview</span></button>
      <div class="caption">Tool catalog</div>
      ${toolLists.map(list => `<button id="${list.id}Nav">${icon(list.glyph)}<span>${list.title}</span></button>`).join('')}
    </div>
    <footer>
      <button id="reload" title="Reread saved profiles, specialists and the cached model list. You’ll be asked before discarding edits.">${icon('refresh')}Reload settings</button>
      <button id="undo" title="Restore the files changed by the most recent save in this app. You’ll be asked to confirm." ${state.undo ? '' : 'disabled'}>${icon('undo')}Undo last save</button>
    </footer>
  </aside>`
}

function header(fresh) {
  const help = p.name ? 'Use this command to start a new CLI session with this profile.' :
    'Global defaults apply to new sessions. Named profiles can override them.'
  return `<header class="row">
    <div class="profile-heading"><div class="actions"><h1 title="${esc(title(p.name))}">${esc(title(p.name))}</h1>
      ${p.name ? `<button id="editProfile" class="plain" title="Edit profile" aria-label="Edit profile" aria-haspopup="dialog">${icon('edit')}</button>` : ''}
      </div>
      <div class="actions">
        <span class="cmd" title="${esc(command(p.name))} · ${help}">${esc(command(p.name))}</span>
        <button class="plain" id="copy" title="Copy launch command" aria-label="Copy launch command">${icon('copy')}</button>
      </div>
    </div>
    <div class="actions profile-actions">
      <span id="saved" role="status">${icon('check')}No pending changes</span>
      <span id="limitError" role="alert" hidden>Enter a whole number of at least 1</span>
      <button id="reset" hidden>${fresh ? 'Discard draft' : 'Discard agent edits'}</button>
      <button id="toolDiscard" hidden>Discard tool edits</button>
      <button id="apply" hidden>Use as default</button>
      ${p.name && !fresh ? `<button id="deleteProfile" class="plain" title="Delete profile" aria-label="Delete profile" aria-haspopup="dialog">${icon('remove')}</button>` : ''}
      <button class="primary" id="toolReview" hidden>Review tools</button>
      <button class="primary" id="save" hidden>${fresh ? 'Review profile' : 'Review agents'}</button>
    </div>
  </header>
  <div class="profile-tabs" role="tablist" aria-label="Profile settings">
    ${tabs.map(id => `<button role="tab" id="${id}Tab" aria-controls="${id}">
      ${icon(inventories[id]?.glyph || 'agents')}${inventories[id]?.title || 'Agents'}
      <span id="${id}Pending" hidden></span></button>`).join('')}
  </div>`
}

function leadControls() {
  const active = mode(p)
  const labels = {
    standard: 'Choose how much reasoning the lead agent uses.',
    ultra: 'Ultra delegates work to subagents proactively.',
    persistent: 'Persistent keeps working toward the goal and checks progress along the way.'
  }
  const modes = Object.keys(labels).map(key => {
    const supported = key === 'standard' ? regular(p.model).length > 0 : levels(p.model).includes(key)
    const tip = supported ? labels[key] : title(key)+' is unavailable on '+model(p.model)
    return `<button data-mode="${key}" title="${esc(tip)}" aria-pressed="${active === key}" ${supported ? '' : 'disabled'}>
      ${key === 'standard' ? '' : icon(key === 'ultra' ? 'spark' : 'persistent')}${title(key)}</button>`
  }).join('')
  const {external, autoLabel} = ultraSettings(p)
  const isUltra = active === 'ultra'
  const locked = active === 'persistent' || (isUltra && external)
  const selected = isUltra ? p.ultraEffort || '' : p.effort
  const options = isUltra ? ['', ...regular(p.model)] : regular(p.model)
  const buttons = options.map(key =>
    `<button data-effort="${esc(key)}" aria-pressed="${selected === key}" class="${key ? '' : 'auto'}">${esc(key ? effort(key) : autoLabel)}</button>`
  ).join('')
  const lockText = active === 'persistent' ? 'Codex manages reasoning effort in Persistent mode.' :
    'Your external model catalog controls Ultra reasoning.'
  const info = []
  if (active !== 'standard') info.push(labels[active])
  if (isUltra && p.ultraEffort) info.push('Custom effort uses a copy of the model list.')
  if (p.catalog === 'managed' && installed(p.name) && !p.ultraEffort && p.catalogModel !== p.model) {
    info.push('A saved Ultra effort belongs to '+esc(model(p.catalogModel))+'. Choose an effort for this model or <button class="plain" id="refreshCatalog">Review removal</button>.')
  } else if (p.catalogStale && p.ultraEffort && installed(p.name)) {
    info.push('A newer model list is available. <button class="plain" id="refreshCatalog">Review refresh</button>')
  }
  if (!levels(p.model).includes(p.effort)) info.push('This saved selection is unavailable. Choose a supported model and mode.')
  return `<section>
    <h2>${icon('user')}Lead agent</h2>
    <div class="lead">
      <label>Model${select('lead', models(), p.model, model, null, 'Lead model')}</label>
      <div class="lab">Operating mode<div class="segments" id="modes" role="group" aria-label="Operating mode">${modes}</div></div>
      <div class="lab reasoning">Reasoning effort
        ${locked ? `<div class="locked">${icon('lock')}${lockText}</div>` :
          `<div class="segments" id="reasoning" role="group" aria-label="Reasoning effort">${buttons}</div>`}
      </div>
    </div>
    ${info.length ? '<p class="hint">'+info.join(' ')+'</p>' : ''}
  </section>`
}

// Examples for common role names. The actual roles and instructions come from the user's Codex home.
const specialistGuides = {
  ci_investigator: {
    tip: 'Share a build log or a failing test report. It identifies the first actionable error and suggests how to reproduce it.',
    task: 'diagnose this build log. Which step failed first, what caused it, and how can I reproduce it locally?'
  },
  code_explorer: {
    tip: 'Give it a feature, screen, or symbol to start from. It maps the path through the code and points to related tests.',
    task: 'trace how this app handles a link from the entry point to the destination screen. Include files and line numbers.'
  },
  code_reviewer: {
    tip: 'Point it at a diff or branch. It reports what could break, where, and who would see it. It leaves your files and pull request untouched.',
    task: 'review my current diff for regressions and missing tests. For each issue, show the affected line and explain how to trigger it.'
  },
  docs_researcher: {
    tip: 'Name the dependency or API you’re considering. It checks your project’s versions and links to official documentation and release notes.',
    task: 'check whether this dependency upgrade is compatible with the project’s runtime. Link to the official compatibility guidance.'
  },
  test_engineer: {
    tip: 'Describe the bug or share a diff. Ask for a test plan, or specify which test files it can edit if you want it to write the tests.',
    task: 'find the biggest gap in test coverage for this diff. Propose a regression test that fails before the fix and passes afterward.'
  }
}

function extraSettings(role) {
  return role?.extraFields?.length ? `<p>Additional settings · ${esc(role.extraFields.join(', '))}</p>` : ''
}

function showAgentHelp(specialists) {
  const candidates = p.roles.filter(r => !r.remove)
  const example = candidates.find(r => r.name === 'code_reviewer') ||
    candidates.find(r => Object.hasOwn(specialistGuides, r.name)) || candidates[0]
  const task = example && Object.hasOwn(specialistGuides, example.name) ?
    specialistGuides[example.name].task : 'inspect this change and report the most important risks.'
  const specialistPrompt = example ? 'Use '+example.name+' to '+task :
    'Use release_auditor to check this release for blockers and list the files I should review.'
  const helperPrompt = p.limit === 1 ?
    'Use a subagent to trace how login works. Summarize the code path and suggest where to add tests.' :
    'Use two subagents in parallel. Have one trace how login works and the other look for missing tests. Combine their findings into a short plan.'
  const prompt = specialists ? specialistPrompt : helperPrompt
  const limit = p.limit === 1 ? '1 subagent' : p.limit+' subagents'
  const content = specialists ? `
    <p class="description">A specialist is a saved role for a subagent. You can ask for the same role on different tasks without repeating its instructions.</p>
    <h3>What defines a role?</h3>
    <p>The description tells Codex when to choose it. Instructions tell the specialist how to work and what to return. Icons and colors help you recognize roles in this app.</p>
    <h3>Which settings apply?</h3>
    <p>A model or effort set on a specialist overrides the matching subagent default. Choose <b>Use default</b> to follow the usual subagent settings.</p>
    <h3>How do I use one?</h3>
    <p>Save a role in Global defaults to share it, or add it to just one profile. In a new Codex session, ask for the role by name. Delegation rules in <code>AGENTS.md</code> can also request it.</p>
    ${!example ? '<p>For the example below, first create a role named <code>release_auditor</code>.</p>' : ''}` : `
    <p class="description">Your lead agent can hand off a focused task to a subagent. Each helper works in its own thread and reports back. The lead checks the results and puts the answer together.</p>
    <h3>When do they run?</h3>
    <p>Ask Codex directly, or give it delegation instructions in <code>AGENTS.md</code> or a skill. Independent tasks can run in parallel. Each helper uses additional tokens.</p>
    <h3>How do the defaults work?</h3>
    <p>Helpers inherit the lead’s model and effort unless you specify different settings. If you select a subagent model, <b>Automatic</b> uses that model’s default effort. A specialist can override either setting.</p>
    <h3>What does the limit mean?</h3>
    <p>Your current selection allows up to <b>${esc(limit)}</b> at once, plus the lead. Codex opens helpers as needed.</p>`
  popup(specialists ? 'How specialists work' : 'How subagents work',
    `<div class="guide agent-guide">
      ${content}
      <div class="example">
        <div class="row"><b>Try in Codex</b>
          <button id="copyPrompt" class="plain" aria-live="polite">${icon('copy')}Copy prompt</button>
        </div>
        <p id="examplePrompt">${esc(prompt)}</p>
      </div>
      <button id="openAgentDocs" class="plain" title="Open in your browser">${icon('book')}OpenAI’s subagent guide</button>
    </div>`, 'Done')
  bindPrompt(prompt)
  click('openAgentDocs', () => send({action:'subagentGuide'}))
  $('go').focus({preventScroll:true})
}

function bindPrompt(prompt) {
  click('copyPrompt', () => {
    send({action:'copy', text:prompt})
    $('copyPrompt').innerHTML = icon('check')+'Copied'
  })
}

function showSpecialist(role) {
  const guide = Object.hasOwn(specialistGuides, role.name) ? specialistGuides[role.name] : null
  const prompt = `Use ${role.name} to ${guide?.task || 'help with [describe the task]. Summarize the result and any open questions.'}`
  const dialog = $('modal')
  dialog.innerHTML = `<div class="guide">
    <div class="guide-heading">
      <span id="guideBadge">${badgeHTML(roleBadge(role))}</span>
      <div><h2 id="modalTitle">${esc(roleName(role.name))}</h2><code>${esc(role.name)}</code></div>
      ${role.source ? '<button id="changeIcon" class="plain" aria-haspopup="dialog">'+icon('palette')+'Change icon</button>' : ''}
    </div>
    <p class="description">${esc(role.description || 'This specialist has no description in the selected profile.')}</p>
    ${guide ? `<p>${esc(guide.tip)}</p>` : ''}
    <h3>How to use it</h3>
    <p>Codex can pick a specialist for part of a larger task. To ask directly, paste this example into a Codex chat and adapt it to your task.</p>
    <div class="example">
      <div class="row"><b>Example prompt</b>
        <button id="copyPrompt" class="plain" aria-live="polite">${icon('copy')}Copy prompt</button>
      </div>
      <p id="examplePrompt">${esc(prompt)}</p>
    </div>
    <details class="definition" id="roleConfig">
      <summary>Configuration</summary>
      <dl>
        <dt>File in Codex home</dt><dd><code>${esc(role.source || specialPath(role.name))}</code></dd>
        <dt>Model</dt><dd>${role.model ? esc(model(role.model)) : 'Use default'}</dd>
        <dt>Reasoning effort</dt><dd>${role.effort ? esc(effort(role.effort)) : 'Use default'}</dd>
      </dl>
      ${extraSettings(role)}
      <b>Instructions</b><pre>${esc(role.instructions || 'No instructions set.')}</pre>
    </details>
    <div class="actions">
      <button id="fromRole">${icon('copy')}Use as template</button>
      <button class="primary" id="closeGuide" autofocus>Done</button>
    </div>
  </div>`
  bindPrompt(prompt)
  click('changeIcon', () => {
    const copy = role.template && !installed(p.name)
    const note = copy ? 'Saved with this profile draft.' : role.source.startsWith('agents/') ?
      'Shown in every profile that uses this global specialist.' : 'Shown for this specialist in this profile.'
    chooseBadge(role.name, roleBadge(role), note, copy ? 'Use icon' : 'Save icon', badge => {
      if (copy) { role.badge = badge; reportDirty() }
      else saveBadge(role, badge)
      const row = $('rowBadge'+p.roles.indexOf(role))
      if (row) row.innerHTML = badgeHTML(badge)
      $('guideBadge').innerHTML = badgeHTML(badge)
    })
  })
  click('fromRole', () => { dialog.close(); specialistForm(role) })
  click('closeGuide', () => dialog.close())
  dialog.showModal()
}

function specialPath(key) {
  return p.name ? `profile-editor-roles/${p.name}/${key}.toml` : `agents/${key}.toml`
}

function specialistForm(template = null, index = -1) {
  const editing = index >= 0
  const initial = editing ? p.roles[index] : template
  let badge = roleBadge(initial)
  const origin = editing ? initial.template : template ? {profile:base.name, name:template.name} : null
  const dialog = $('modal')
  const generic = p.defaultModel || p.model
  const scope = p.name ? 'Available only in '+esc(title(p.name))+' after you save this profile.' :
    'Available in all profiles after you save Global defaults.'
  const effortSelect = (id, value) => select('roleEffort', regular(id || generic), value, effort, 'Use default', 'Specialist reasoning effort')
  dialog.innerHTML = `<form id="roleForm" novalidate>
    <h2 id="modalTitle">${icon('agents')}${editing ? 'Edit specialist draft' : 'New specialist'}</h2>
    <p>${scope}${origin ? ' Based on '+esc(roleName(origin.name))+'.' : ''}</p>
    ${extraSettings(initial)}
    <div class="role-identity">
      <label>Specialist name
        <input id="roleName" autocomplete="off" autocorrect="off" spellcheck="false" maxlength="64"
          required autofocus placeholder="release_auditor" value="${editing ? esc(initial.name) : ''}">
      </label>
      <div class="lab">Icon &amp; color
        <button id="roleIcon" type="button" aria-haspopup="dialog" aria-controls="badgePicker"></button>
      </div>
    </div>
    <label>Description <span>When should Codex use it?</span>
      <textarea id="roleDescription" required rows="2" placeholder="Check release readiness before a rollout."></textarea>
    </label>
    <label>Instructions <span>What should it do?</span>
      <textarea id="roleInstructions" required rows="${initial ? 6 : 4}"
        placeholder="Check version codes and release notes. Report blockers with file references. Leave files unchanged."></textarea>
    </label>
    <div class="role-choices">
      <label>Model${select('roleModel', models(), initial?.model || '', model, 'Use default', 'Specialist model')}</label>
      <label>Reasoning effort<span id="roleLevel">${effortSelect(initial?.model, initial?.effort || '')}</span></label>
    </div>
    <small class="hint">Use default follows the subagent settings of the active profile.</small>
    <p id="roleError" role="alert" hidden></p>
    <div class="actions">
      ${editing ? '<button type="button" class="plain" id="removeDraft">Remove draft</button>' : ''}
      <button type="button" id="cancelRole">Cancel</button>
      <button class="primary" type="submit" id="addRole">${editing ? 'Update draft' : 'Add to draft'}</button>
    </div>
  </form>`
  $('roleDescription').value = initial?.description || ''
  $('roleInstructions').value = initial?.instructions || ''
  function previewBadge() {
    $('roleIcon').innerHTML = badgeHTML(badge)+'<span>'+badgeLabel(badge)+'</span>'+icon('edit')
    $('roleIcon').setAttribute('aria-label', 'Choose specialist icon and color, '+badgeLabel(badge))
  }
  previewBadge()
  click('roleIcon', () => chooseBadge($('roleName').value.trim(), badge,
    'Applies when you save this specialist.', 'Use icon', next => {
      badge = next
      previewBadge()
      send({action:'dirty', value:true})
    }))
  const showError = (id, message) => {
    $('roleError').textContent = message
    $('roleError').hidden = false
    $(id).focus()
  }
  $('roleModel').onchange = () => {
    const id = $('roleModel').value
    const level = $('roleEffort').value
    $('roleLevel').innerHTML = effortSelect(id, regular(id || generic).includes(level) ? level : '')
  }
  $('roleForm').oninput = () => {
    $('roleError').hidden = true
    send({action:'dirty', value:true})
  }
  const cancel = () => { dialog.close(); syncActions() }
  click('cancelRole', cancel)
  dialog.oncancel = () => { if ($('roleForm')) syncActions() }
  click('removeDraft', () => {
    p.roles.splice(index, 1)
    dialog.close()
    draw()
  })
  $('roleForm').onsubmit = event => {
    event.preventDefault()
    const name = $('roleName').value.trim()
    const key = name.toLowerCase()
    const description = $('roleDescription').value.trim()
    const instructions = $('roleInstructions').value
    const selected = $('roleModel').value
    const level = $('roleEffort').value
    if (!/^[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}$/.test(name))
      return showError('roleName', 'Use letters, numbers, underscores or hyphens. Try release_auditor.')
    if (state.reservedRoles.includes(key))
      return showError('roleName', 'Codex already uses this name. Choose another one.')
    const same = r => r.name.toLowerCase() === key
    if (p.roles.some((r,i) => i !== index && same(r)) || (!p.name && state.profiles.some(profile => profile.roles.some(same))))
      return showError('roleName', 'A specialist already uses this name.')
    if (!description) return showError('roleDescription', 'Describe when to use this specialist.')
    if (!instructions.trim()) return showError('roleInstructions', 'Add instructions for this specialist.')
    if ((level || p.defaultEffort) && !regular(selected || generic).includes(level || p.defaultEffort))
      return showError('roleEffort', 'Choose an effort supported by this model.')
    const draft = {name, description, instructions, model:selected, effort:level, new:true, badge}
    if (origin) {
      draft.template = origin
      draft.extraFields = initial.extraFields || []
    }
    const slot = editing ? index : p.roles.length
    p.roles[slot] = draft
    dialog.close()
    draw()
    $('aboutRole'+slot).scrollIntoView?.({block:'nearest'})
  }
  dialog.showModal()
  $('roleName').focus()
}

function roleScope(role) {
  if (role.new) return 'draft'
  if (!p.name) return 'global'
  if (!sharedRole(role)) return 'local'
  if (role.template || role.source === specialPath(role.name)) return 'override'
  return 'inherited'
}

function roleControls(role, i, generic) {
  const scope = roleScope(role)
  const name = esc(roleName(role.name))
  if (role.remove) {
    const label = scope === 'override' ? 'Will use global specialist' :
      scope === 'global' ? 'Will remove from Global defaults' : 'Will remove from this profile'
    return `<div class="pending-role"><span>${label}</span>
      <button class="plain" id="restoreRole${i}" aria-label="Restore ${name}">${icon('undo')}Restore</button></div>`
  }
  const action = {
    draft:'Remove draft', global:'Remove global specialist', local:'Remove from this profile',
    override:'Remove override and use global specialist', inherited:'Inherited specialist · Manage in Global defaults'
  }[scope]
  const symbol = scope === 'inherited' ? 'link' : scope === 'override' ? 'undo' : 'remove'
  return `${select('m'+i, models(), role.model, model, 'Use default', role.name+' model')}
    ${select('e'+i, regular(role.model || generic), role.effort, effort, 'Use default', role.name+' effort')}
    <button id="removeRole${i}" class="plain role-action ${symbol}" title="${action}"
      aria-label="${action} · ${name}">${icon(symbol)}</button>`
}

function removeRole(role, index) {
  const scope = roleScope(role)
  if (scope === 'inherited') {
    popup('Inherited from Global defaults', `<p>${esc(roleName(role.name))} is shared. Removing it in Global defaults affects every profile that inherits it. You can give this profile its own copy by changing the model or effort.</p>`,
      'Go to Global defaults', () => proceed(''))
    return
  }
  if (scope === 'draft') p.roles.splice(index, 1)
  else if (!installed(p.name)) {
    // Dropping an override from a new profile cannot delete its template.
    p.roles[index] = structuredClone(installed('').roles.find(r => r.name === role.name))
  } else role.remove = true
  draw()
  $('restoreRole'+index)?.focus({preventScroll:true})
}

function helperControls() {
  const generic = p.defaultModel || p.model
  const global = installed('')
  const list = p.roles.map((r, i) =>
    `<div class="grid">
      <button id="aboutRole${i}" class="role" aria-label="${r.new ? 'Edit draft for' : 'About'} ${esc(roleName(r.name))}"
        aria-haspopup="dialog" aria-controls="modal" title="${r.new ? 'Edit specialist draft' : esc(r.description || 'Learn how to use this specialist')}">
        <span id="rowBadge${i}">${badgeHTML(roleBadge(r))}</span><span>${esc(roleName(r.name))}</span>
        ${r.new ? '<b class="new-tag">New</b>'+icon('edit') : icon('info')}
      </button>
      ${roleControls(r, i, generic)}
    </div>`).join('')
  return `<section>
    <h2>${icon('stack')}Subagent defaults
      <button id="aboutSubagents" class="plain section-help" aria-haspopup="dialog" aria-label="How subagents work" title="How subagents work">${icon('info')}</button>
    </h2>
    <p class="section-description">Subagents handle parts of a task and report back to the lead agent.</p>
    <div class="helper">
      <label>Model${select('generic', models(), p.defaultModel, model, p.name && global.defaultModel ? null : 'Same as lead', 'Subagent model')}</label>
      <label>Reasoning effort${select('genericEffort', regular(generic), p.defaultEffort, effort, p.name && global.defaultEffort ? null : 'Automatic', 'Default effort')}</label>
      <div class="lab">Concurrent limit
        <div class="step">
          <button id="minus" aria-label="Decrease">−</button>
          <input type="number" min="1" value="${esc(p.limit)}" id="limit" aria-label="Concurrent subagents" aria-describedby="limitError">
          <button id="plus" aria-label="Increase">+</button>
        </div>
      </div>
    </div>
  </section>
  <section class="specialists">
    <div class="row"><h2>${icon('agents')}Specialists
      <button id="aboutSpecialists" class="plain section-help" aria-haspopup="dialog" aria-label="How specialists work" title="How specialists work">${icon('info')}</button>
    </h2>
      <button id="newSpecialist" class="plain" aria-haspopup="dialog" aria-controls="modal">${icon('add')}New specialist</button></div>
    <p class="section-description">Specialists are reusable roles with instructions and optional model and effort settings.</p>
    ${p.name ? '' : `<label class="delegation"><input id="autoDelegate" type="checkbox" ${p.autoDelegate ? 'checked' : ''}
      aria-describedby="delegationHint">Ask Codex to use specialists when helpful</label>
      <p class="hint" id="delegationHint">Adds a short instruction to AGENTS.md for all profiles. Subagents use additional tokens.</p>
      ${p.delegationStale ? `<p class="hint" id="delegationNotice" ${p.autoDelegate ? '' : 'hidden'}>A shorter delegation instruction is available. <button class="plain" id="refreshDelegation">Review AGENTS.md update</button></p>` : ''}`}
    ${list ? '<div class="grid head"><span>Role</span><span>Model</span><span>Reasoning effort</span></div>'+list :
      '<p class="hint">No specialists yet. Choose New specialist to add one.</p>'}
  </section>`
}

function appearanceOption([key, name]) {
  const scene = type => `<span class="scene ${type}"><span class="sample"><i></i><b><i></i><i></i><i></i></b></span></span>`
  return `<button data-theme="${key}" aria-pressed="${theme === key}">
    <span class="preview" aria-hidden="true">${key !== 'dark' ? scene('day') : ''}${key !== 'light' ? scene('night') : ''}</span>
    <span class="choice"><i>${icon('tick')}</i>${name}</span>
  </button>`
}

function settingsPage() {
  const missing = '<span class="unavailable">Unavailable</span>'
  const rows = state.models.map(m =>
    `<tr><td>${esc(model(m.id))}</td><td>${m.ultraDefault ? esc(effort(m.ultraDefault)) : missing}</td>
      <td>${m.efforts.includes('persistent') ? '<span class="supported">Supported</span>' : missing}</td></tr>`
  ).join('')
  const fetched = new Date(state.fetched)
  const date = Number.isFinite(fetched.getTime()) ? fetched.toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : ''
  return `<main id="settings" hidden>
    <header class="row">
      <h1>Settings</h1>
    </header>
    <section>
      <h2>${icon('display')}Appearance</h2>
      <p>Applies immediately to Kittiwake. Match macOS follows your system’s light and dark settings.</p>
      <div class="themes" role="group" aria-label="Appearance">${Object.entries(themes).map(appearanceOption).join('')}</div>
    </section>
    <section>
      <div class="row">
        <h2>${icon('shield')}Undo and privacy</h2>
        <button id="clearUndo" aria-haspopup="dialog" aria-describedby="undoStatus">${icon('remove')}Delete undo copy…</button>
      </div>
      <p id="undoStatus"></p>
      <p>Each save keeps the previous contents of changed files in your Codex home. This copy is unencrypted and can include credentials and private instructions.</p>
    </section>
    <section class="catalog">
      <div class="row"><h2>${icon('stack')}Models available via Codex <span class="count">${state.models.length}</span></h2>
        ${date ? '<small>Updated '+esc(date)+'</small>' : ''}</div>
      <p>To see new models, refresh the model picker in Codex, then choose Reload settings here.</p>
      <table>
        <thead><tr><th>Model</th><th>Default Ultra effort</th><th>Persistent mode</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </section>
  </main>`
}

function changeMode(next) {
  if (next === mode(p)) return
  if (special(next) && !levels(p.model).includes(next)) return
  p.effort = next === 'standard' ? standardChoice : next
  p.ultraEffort = next === 'ultra' ? ultraChoice : ''
  draw()
}

function changeEffort(value) {
  if (mode(p) === 'ultra') {
    ultraChoice = p.ultraEffort = value
  } else if (mode(p) === 'standard') {
    standardChoice = p.effort = value
  }
  draw()
}

function bindSelect(id, entry, key) {
  $(id).onchange = event => {
    entry[key] = event.target.value
    const adjustments = []
    function ensure(obj, field, modelId, label) {
      if (obj[field] && !levels(modelId).includes(obj[field])) {
        obj[field] = fallback(modelId)
        adjustments.push(label+' → '+effort(obj[field]))
      }
    }
    if (id === 'lead') {
      ensure(p, 'effort', p.model, 'Lead')
      if (p.effort !== 'ultra' || !regular(p.model).includes(p.ultraEffort)) {
        if (p.ultraEffort && p.effort === 'ultra') adjustments.push('Ultra → Auto')
        p.ultraEffort = ''
      }
      rememberEffort()
    }
    ensure(p, 'defaultEffort', p.defaultModel || p.model, 'Subagents')
    p.roles.filter(a => !a.remove).forEach(a => ensure(a, 'effort', a.model || p.defaultModel || p.model, roleName(a.name)))
    if (adjustments.length) notify('Adjusted for model compatibility. '+adjustments.join(', '))
    draw()
  }
}

function bindLimit() {
  function adjust(n) { p.limit = Math.max(1, n); draw() }
  click('minus', () => adjust(p.limit-1))
  click('plus', () => adjust(p.limit+1))
  const limit = $('limit')
  limit.oninput = () => {
    const n = limit.valueAsNumber
    const valid = Number.isSafeInteger(n) && n > 0
    if (valid) p.limit = n
    syncActions(valid)
  }
  limit.onblur = () => {
    if (limit.getAttribute('aria-invalid') === 'true') {
      limit.value = p.limit
      syncActions()
      notify('Enter a positive whole number.')
    }
  }
}

function previewProfile(global, refreshDelegation = false, destination = null) {
  if (global && (dirty() || hasSwitchChanges())) return
  const target = global ? '' : p.name
  const review = structuredClone({...p, name:target})
  if (refreshDelegation) review.refreshDelegation = true
  if (global) review.roles = review.roles.filter(sharedRole)
  if (global && p.effort === 'ultra' && !p.ultraEffort && p.catalog !== 'external') {
    review.ultraEffort = ultraSettings(p).inherited || ''
  }
  if (!installed(target) && hasSwitchChanges()) review.tools = toolPayload()
  request('preview', {profile:review, overwrite:!!installed(target)}, destination)
}

function draw(scrollToTop = false) {
  const fresh = !installed(p.name)
  const positions = tabs.map(id => scrollToTop ? 0 : $(id)?.scrollTop || 0)
  $('app').innerHTML = `${sidebar(fresh)}
    <main id="editor">${header(fresh)}
      <div role="tabpanel" aria-labelledby="agentsTab" id="agents">${leadControls()}${helperControls()}</div>
      ${toolLists.map(list => list.html()).join('')}
    </main>
    ${settingsPage()}${overview.html()}${catalog.html()}`
  bindTabs()
  $('editor').onfocusin = event => { lastEditorFocus = event.target.id }
  showPage(page)
  tabs.forEach((id,i) => { $(id).scrollTop = positions[i] })
  document.querySelectorAll('[data-index]').forEach(b => b.onclick = () => {
    const r = state.profiles[+b.dataset.index]
    if (r && r.name !== p.name) proceed(r.name)
    else showPage('editor')
  })
  document.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => changeMode(b.dataset.mode))
  document.querySelectorAll('[data-effort]').forEach(b => b.onclick = () => changeEffort(b.dataset.effort))
  document.querySelectorAll('[data-theme]').forEach(b => b.onclick = () => setTheme(b.dataset.theme))
  for (const id of ['overview', ...Object.keys(inventories)]) click(id+'Nav', () => showPage(id))
  syncUndo()
  click('clearUndo', () => popup('Delete the undo copy?',
    '<p>You won’t be able to undo your last save. Your settings and unsaved drafts will stay as they are. The next save will create a new undo copy.</p>',
    'Delete undo copy', () => request('clearUndo', {undoVersion: state.undoVersion})))
  click('new', duplicate)
  click('editProfile', () => editProfile())
  click('deleteProfile', () => request('preview', {deleteProfile:p.name}))
  click('newSpecialist', () => specialistForm())
  click('aboutSubagents', () => showAgentHelp(false))
  click('aboutSpecialists', () => showAgentHelp(true))
  click('reset', () => fresh ? choose(base.name) : discardAgents())
  click('toolReview', () => previewTools())
  click('toolDiscard', discardTools)
  click('copy', () => {
    send({action: 'copy', text: command(p.name)})
    notify('Launch command copied')
  })
  click('reload', () => {
    const reload = () => request('load')
    if (dirty() || hasSwitchChanges()) popup('Reload settings?',
      '<p>This rereads settings from disk and discards unsaved edits across all pages. Your saved files and undo point stay unchanged.</p>',
      'Discard and reload', reload)
    else reload()
  })
  if ($('autoDelegate')) $('autoDelegate').onchange = event => {
    p.autoDelegate = event.target.checked
    if ($('delegationNotice')) $('delegationNotice').hidden = !p.autoDelegate
    syncActions($('limit').getAttribute('aria-invalid') !== 'true')
  }
  click('save', () => previewProfile(false))
  click('refreshDelegation', () => previewProfile(false, true))
  click('refreshCatalog', () => previewProfile(false))
  click('apply', () => previewProfile(true))
  click('undo', () => popup('Undo last save?',
    lastToolSave ? '<p>Restore the previous tool settings for <b>'+esc(title(lastToolSave.scope))+
      '</b> in one operation. Agent edits stay open.</p>'+
      (hasSwitchChanges() && (!lastToolSave.scope || lastToolSave.scope === p.name)
        ? '<p>Pending tool edits will be discarded.</p>' : '') :
      '<p>This restores the files changed by the most recent save in Kittiwake. It removes files created by that save and brings back files it deleted.</p>'+
      (dirty() || hasSwitchChanges() ? '<p>Unsaved edits across all pages will be discarded.</p>' : ''),
    'Undo save', () => request('undo')))
  bindLimit()
  bindSelect('lead', p, 'model')
  bindSelect('generic', p, 'defaultModel')
  bindSelect('genericEffort', p, 'defaultEffort')
  p.roles.forEach((r, i) => {
    click('aboutRole'+i, () => r.new ? specialistForm(null, i) : showSpecialist(r))
    if (r.remove) {
      click('restoreRole'+i, () => {
        delete r.remove
        draw()
        $('removeRole'+i).focus({preventScroll:true})
      })
      return
    }
    click('removeRole'+i, () => removeRole(r, i))
    bindSelect('m'+i, r, 'model')
    bindSelect('e'+i, r, 'effort')
  })
  if (page !== 'editor') syncActions()
}

request('load')
