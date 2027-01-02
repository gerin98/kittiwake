'use strict'

// Catalog groups are local preferences. The catalog never edits profile settings.
function catalogSource(kind, item) {
  if (kind === 'plugins') return item.included ? 'Included with Codex' : item.marketplace
  if (item.plugin) return pluginName(item)
  if (item.profile) return 'Direct setup · '+title(item.profile)
  return kind === 'mcps' ? mcpSources[item.category] : sources[item.category]?.name
}

const catalogTones = {
  personal:'teal', plugins:'violet', builtin:'blue', other:'slate',
  marketplace:'violet', included:'blue', custom:'orange', installed:'indigo'
}

function catalogPill(category, label) {
  return `<span class="catalog-pill tone-${catalogTones[category] || 'slate'}">${esc(label)}</span>`
}

function showPluginIcon(container, plugin) {
  if (!plugin) return
  for (const field of ['icon', 'iconDark']) {
    const source = plugin[field]
    if (typeof source !== 'string' || !/^data:image\/(png|svg\+xml);base64,/.test(source)) continue
    const badge = container.querySelector('.role-badge')
    const image = new window.Image()
    image.alt = ''
    image.className = field
    // Keep the original glyph until WebKit has decoded a replacement.
    image.onload = () => badge.append(image)
    image.src = source
  }
}

function catalogLabel(kind, item) {
  const inventory = inventories[kind]
  const group = inventory.groupFor(item)
  if (group !== inventory.defaultGroup(item)) {
    const name = inventory.groups[group].name
    return {tone:group, text:item.profile ? name+' · '+title(item.profile) : name, moved:true}
  }
  return {tone:item.category, text:catalogSource(kind,item), moved:false}
}

function catalogLocations(kind, item) {
  if (kind === 'skills' && item.category === 'personal' && item.path) {
    return [{label:'Skill file', path:item.path}]
  }
  if (kind !== 'mcps') return []
  const files = item.locations || []
  return item.endpoint ? [{label:'HTTP origin', path:item.endpoint, http:true}, ...files] : files
}

function locationLine(item, loc, id) {
  const copy = loc.http ? 'Copy HTTP origin' : 'Copy path'
  const name = esc(loc.label+' for '+item.name)
  return `<div class="mcp-location">
    <b>${esc(loc.label)}</b>
    <div class="skill-file">
      <code>${esc(loc.path)}</code>
      <button class="plain" id="copy${id}" title="${copy}" aria-label="${copy} for ${name}">${icon('copy')}</button>
      ${loc.http ? '' : `<button class="plain" id="reveal${id}" title="Show in Finder" aria-label="Show ${name} in Finder">${icon('folder')}</button>`}
    </div>
  </div>`
}

const catalog = {
  lists:new Map(),
  invalidate() {
    this.lists.clear()
  },
  html() {
    return `<main id="catalog" hidden>
      <header class="row">
        <div><h1 id="catalogTitle"></h1><p id="catalogCount" role="status"></p></div>
        <div class="actions">
          <button id="catalogEdit" aria-pressed="false" aria-controls="catalogDetails">Edit groups</button>
          <button id="catalogRefresh" aria-label="Refresh catalog" title="Refresh catalog">${icon('refresh')}</button>
        </div>
      </header>
      <div class="actions catalog-tools">
        <input id="catalogSearch" type="search" spellcheck="false" autocomplete="off">
        <select id="catalogFilter" aria-label="Filter catalog by source"></select>
      </div>
      <p id="catalogWarning" class="inventory-warning" role="alert" hidden></p>
      <section class="catalog-panes">
        <div id="catalogList" role="group" aria-label="Tools"></div>
        <div id="catalogDetails" role="region" aria-label="Tool details" tabindex="0"></div>
      </section>
    </main>`
  },
  open(kind, selection) {
    for (const list of toolLists) {
      if (this.lists.has(list.id)) continue
      const id = ++nextInventoryId
      this.lists.set(list.id, {id, query:'', source:'', items:[]})
      send({action:'catalog', kind:list.id, id})
    }
    this.editing = false
    const current = this.lists.get(kind)
    click('catalogEdit', () => {
      if (kind === 'plugins' || current.id || !current.items.length) return
      this.editing = !this.editing
      this.render()
      $('catalogDetails').scrollTop = 0
    })
    if (selection) {
      current.selection = selection
      current.query = current.source = ''
    }
    $('catalogTitle').textContent = kind === 'mcps' ? 'MCP servers' : inventories[kind].title
    const search = $('catalogSearch')
    search.placeholder = 'Search '+inventories[kind].noun+'s'
    search.setAttribute('aria-label',search.placeholder)
    search.value = current.query
    search.oninput = event => {
      current.query = event.target.value
      current.missing = false
      this.render()
      $('catalogList').scrollTop = 0
    }
    $('catalogFilter').onchange = event => {
      current.source = event.target.value
      current.missing = false
      this.render()
      $('catalogList').scrollTop = 0
    }
    click('catalogRefresh', () => {
      const previous = current.requested || current.items.find(item => item.key === current.key)
      this.invalidate()
      this.open(kind, previous)
    })
    this.render()
  },
  receive(id, data) {
    for (const [kind,list] of this.lists) {
      if (list.id !== id) continue
      list.id = null
      if (Array.isArray(data[kind])) {
        list.items = data[kind]
        if (kind === 'plugins') list.providers = new Map(list.items.map(p => [identity(kind,p),p]))
        inventories[kind].readGroups(data)
      } else list.error = data.error || 'Codex didn’t return this list.'
      if (data.issues) list.error = 'This list may be incomplete. Refresh to try again.'
      if (inventories[page]) {
        // Related tools can arrive after the user has started editing groups.
        const inventory = inventories[page]
        const focus = document.activeElement?.id
        const status = inventory.element('Status')?.textContent
        this.render()
        if (status && inventory.element('Status')) inventory.element('Status').textContent = status
        if (focus === 'suggestCustom' || focus?.startsWith(inventory.prefix+'Group')) $(focus)?.focus({preventScroll:true})
      }
      return
    }
  },
  render() {
    const kind = page
    const list = this.lists.get(kind)
    const provider = item => kind === 'plugins' ? item :
      this.lists.get('plugins').providers?.get(pluginName(item))
    const {items, selection} = list
    const loading = [...this.lists.values()].some(entry => entry.id !== null)
    $('catalog').setAttribute('aria-busy', String(loading))
    $('catalogRefresh').disabled = loading
    const edit = $('catalogEdit')
    edit.hidden = kind === 'plugins'
    edit.disabled = !items.length
    edit.textContent = this.editing ? 'Done' : 'Edit groups'
    edit.setAttribute('aria-pressed', String(this.editing))
    if (selection && !list.id) {
      let match = items.find(s => s.key === (selection.catalogKey || selection.key))
      // A disabled plugin skill may come from a manifest instead of the live cache.
      if (!match && kind === 'skills' && selection.pluginMarketplace) {
        const matches = items.filter(s => pluginName(s) === pluginName(selection) && s.name === selection.name)
        if (matches.length === 1) match = matches[0]
      }
      list.key = match?.key
      list.missing = !match
      list.requested = match ? null : selection
      list.selection = null
    }
    $('catalogCount').textContent = list.id ? 'Reading from Codex…' :
      items.length+' '+inventories[kind].noun+(items.length === 1 ? '' : 's')
    const warning = $('catalogWarning')
    warning.textContent = list.error || ''
    warning.hidden = !list.error
    const sourceKey = item => kind === 'plugins' ? item.marketplace : item.category
    const sourceLabel = key => kind === 'plugins' ? key : kind === 'mcps' ? mcpSources[key] : sources[key]?.name
    const filter = $('catalogFilter')
    const keys = [...new Set(items.map(sourceKey))]
    filter.innerHTML = '<option value="">'+(kind === 'plugins' ? 'All marketplaces' : 'All sources')+'</option>'+
      keys.map(key => `<option value="${esc(key)}">${esc(sourceLabel(key))}</option>`).join('')
    filter.value = list.source
    const query = list.query.trim().toLowerCase()
    const visible = []
    items.forEach((item,i) => {
      if (list.source && sourceKey(item) !== list.source) return
      if (matchesTool(item, query)) visible.push(i)
    })
    const active = list.missing ? undefined : visible.find(i => items[i].key === list.key) ?? visible[0]
    this.selected = items[active]
    const area = $('catalogList')
    const focus = document.activeElement?.id
    const empty = list.id ? 'Loading…' : list.error ? 'List unavailable' : 'No matching tools.'
    area.innerHTML = visible.map(i => {
      const item = items[i]
      const label = catalogLabel(kind,item)
      return `<button class="plain" id="catalogItem${i}" aria-pressed="${i === active}"
          title="${esc(identity(kind,item)+' · '+label.text)}">
        ${overviewBadge(kind,item,'slate')}<span>${esc(item.title || item.name)}
          ${catalogPill(label.tone,label.text)}</span>
      </button>`
    }).join('') || `<p class="skill-empty">${empty}</p>`
    for (const [position,i] of visible.entries()) {
      showPluginIcon($('catalogItem'+i), provider(items[i]))
      const select = () => {
        list.missing = false
        list.requested = null
        list.key = items[i].key
        this.render()
        $('catalogItem'+i).focus({preventScroll:true})
        $('catalogDetails').scrollTop = 0
      }
      click('catalogItem'+i, select)
      $('catalogItem'+i).tabIndex = i === (active ?? visible[0]) ? 0 : -1
      $('catalogItem'+i).onkeydown = event => {
        const to = {ArrowUp:position-1, ArrowDown:position+1, Home:0, End:visible.length-1}[event.key]
        if (to === undefined || visible[to] === undefined) return
        event.preventDefault()
        $('catalogItem'+visible[to]).click()
        $('catalogItem'+visible[to]).scrollIntoView({block:'nearest'})
      }
    }
    if (active === undefined) $('catalogDetails').innerHTML = list.missing ?
      '<p>This tool is unavailable in the catalog. Refresh to try again.</p>' : ''
    else {
      this.details(kind,items[active],provider(items[active]))
      if (selection) $('catalogItem'+active).scrollIntoView?.({block:'nearest'})
    }
    if (focus?.startsWith('catalogItem')) $(focus)?.focus({preventScroll:true})
  },

  details(kind,item,plugin) {
    const inventory = inventories[kind]
    const owner = plugin ? identity('plugins', plugin) : pluginName(item)
    const fields = []
    const add = (key, value, category) => {
      if (value) fields.push(`<dt>${key}</dt><dd>${category ? catalogPill(category, value) : esc(value)}</dd>`)
    }
    if (kind !== 'plugins') {
      const group = inventory.groupFor(item)
      const label = catalogLabel(kind,item)
      const sameGroup = !this.editing && kind === 'skills' && !item.plugin && !label.moved
      if (label.moved) add('Group', label.text, label.tone)
      if (plugin) fields.push(`<dt>Provided by</dt><dd><button class="plain" id="catalogParent">${icon('plugin')}${esc(plugin.title || plugin.name)} ›</button></dd>`)
      else if (label.moved) add('Original source', item.profile ? mcpSources[item.category] : catalogSource(kind,item))
      else add(sameGroup ? 'Source & group' : 'Source', label.text, label.tone)
      if (!this.editing && !label.moved && !sameGroup) add('Group', inventory.groups[group]?.name, group)
      if (item.gitAuthor) {
        fields.push(`<dt>Git author</dt><dd>${esc(item.gitAuthor)}<small>Added this file at its current path.</small></dd>`)
      } else if (kind === 'skills' && item.skillAuthor) {
        fields.push(`<dt>Skill author</dt><dd>${esc(item.skillAuthor)}<small>Listed in SKILL.md.</small></dd>`)
      }
      if (!this.editing && this.canGroup(inventory, item, 'custom')) {
        fields.push(`<dt>Suggested group</dt><dd>
          <button class="plain" id="suggestCustom" aria-haspopup="dialog">Move to Custom…</button>
          <small>The author’s email matches one of your Git identities.</small></dd>`)
      }
    }
    add('Marketplace', plugin?.marketplace || item.pluginMarketplace, kind === 'plugins' && !item.included ? 'marketplace' : null)
    if (plugin?.included || item.included) add('Distribution', 'Included with Codex', 'included')
    add('Developer', plugin?.developer)
    add(kind === 'plugins' ? 'Installed version' : 'Plugin version', plugin?.version)
    if (kind === 'mcps') {
      add('Connection', transportType(item))
      if (item.required) add('Startup', 'Required while enabled')
    }
    const links = []
    if (owner && owner.includes('@')) {
      for (const id of ['skills','mcps']) {
        const related = this.lists.get(id).items.filter(s => pluginName(s) === owner)
        for (const child of related) {
          if (kind !== id || item.key !== child.key) links.push({id, child})
        }
        // An installed manifest may still name a child whose live record is unavailable.
        for (const name of plugin?.[id === 'skills' ? 'skills' : 'servers'] || []) {
          if (!related.some(s => s.name === name)) links.push({id, child:{name}})
        }
      }
    }
    const locations = catalogLocations(kind,item)
    const locId = i => kind === 'skills' ? 'Skill'+i : 'McpDetail'+i
    const description = item.description || item.short
    $('catalogDetails').innerHTML = `<div class="guide-heading">${overviewBadge(kind,item,'slate')}
        <div><h2>${esc(item.title || item.name)}</h2><code>${esc(identity(kind,item))}</code></div>
      </div>
      ${this.editing ? this.groupChoice(inventory, item) : ''}
      ${description ? '<p>'+esc(description)+'</p>' : ''}
      <h3>${kind === 'plugins' ? 'Installation' : 'Source'}</h3>
      <dl>${fields.join('')}</dl>
      ${locations.map((loc,i) => locationLine(item, loc, locId(i))).join('')}
      ${links.length ? '<h3>'+(kind === 'plugins' ? 'Included tools' : 'Also from this plugin')+'</h3>' : ''}
      ${links.map(({id,child},i) => `<button class="plain related" id="related${i}" ${child.key ? '' : 'disabled'}>
        ${icon(inventories[id].glyph)}<span>${esc(child.title || child.name)}</span>
        <small>${id === 'skills' ? 'Skill' : 'MCP server'}${child.key ? ' ›' : ''}</small></button>`).join('')}`
    showPluginIcon($('catalogDetails'), plugin)
    if (this.editing) {
      for (const key of Object.keys(inventory.groups)) {
        click(inventory.prefix+'Group'+key, () => this.confirmGroup(inventory, item, key))
      }
    } else click('suggestCustom', () => this.confirmGroup(inventory, item, 'custom'))
    const follow = (id, target) => {
      showPage(id, target)
      $('catalogDetails').scrollTop = 0
      $('catalogDetails').focus()
    }
    if (plugin) click('catalogParent', () => follow('plugins',plugin))
    links.forEach(({id,child},i) => {
      if (child.key) click('related'+i, () => follow(id,child))
    })
    locations.forEach((loc,i) => {
      click('copy'+locId(i), () => {
        send({action:'copy', text:loc.path})
        notify(loc.http ? 'HTTP origin copied' : 'Path copied')
      })
      if (!loc.http) click('reveal'+locId(i), () =>
        send({action:kind === 'skills' ? 'revealSkill' : 'revealMcp', key:item.key, path:loc.path}))
    })
  },

  canGroup(inventory, item, group) {
    const list = this.lists.get(inventory.id)
    const suggested = group === 'custom' && item.category === 'personal' && item.suggestCustom === true &&
      inventory.groupFor(item) === inventory.defaultGroup(item)
    // A failed plugin lookup gives a temporary “Other” identity.
    return (this.editing || suggested) && page === inventory.id && page !== 'plugins' &&
      this.selected === item && list?.items.includes(item) && !!item.key &&
      (page !== 'skills' || !!item.groupKey) && !(list.error && item.category === 'other')
  },

  groupChoice(inventory, item) {
    const enabled = this.canGroup(inventory, item)
    const label = inventory.id === 'skills' ? 'Skill' : 'MCP'
    return `<div class="group-choice ${inventory.prefix}-group-choice">
      <div><b>Group</b><small>${enabled ? 'Saved in this app only' : 'Refresh '+inventory.title+' to verify the source'}</small></div>
      <div class="segments" role="group" aria-label="${label} group">
        ${Object.entries(inventory.groups).map(([key, group]) =>
          `<button id="${inventory.prefix}Group${key}" aria-pressed="${key === inventory.groupFor(item)}"
            aria-haspopup="dialog" title="${group.hint || group.name}"
            ${enabled ? '' : 'disabled'}>${icon(group.icon)}${group.name}</button>`).join('')}
      </div>
      <small id="${inventory.prefix}Status" role="status"></small>
    </div>`
  },

  confirmGroup(inventory, item, group) {
    const dialog = $('groupConfirm')
    const from = inventory.groupFor(item)
    if (dialog.open || !this.canGroup(inventory, item, group) || !Object.hasOwn(inventory.groups, group) || group === from) return
    const before = inventory.groups[from], after = inventory.groups[group]
    const label = item.title || item.name
    const shared = inventory.id === 'mcps' && this.lists.get('mcps').items.some(other =>
      other !== item && (other.groupKey || other.key) === (item.groupKey || item.key))
    dialog.innerHTML = `<h2 id="groupTitle">Move “${esc(label)}”?</h2>
      <div id="groupRoute">
        <div><small>From</small><b>${icon(before.icon)}${before.name}</b></div>
        ${icon('back')}
        <div><small>To</small><b>${icon(after.icon)}${after.name}</b></div>
      </div>
      <p id="groupNote">${shared ? 'Direct setups with this name share a group across profiles. ' : ''}Only the group in Kittiwake will change. Files, settings and pending edits stay the same.</p>
      <div class="actions">
        <button id="groupCancel" autofocus>Cancel</button>
        <button id="groupMove" class="primary">Move to ${after.name}</button>
      </div>`
    click('groupCancel', () => dialog.close())
    click('groupMove', () => {
      if (!dialog.open) return
      dialog.close()
      if (!this.canGroup(inventory, item, group) || inventory.groupFor(item) !== from) {
        notify('The list changed. Select the tool and try again.')
        return
      }
      send({action:inventory.prefix+'Group', key:item.key, group})
      inventory.setGroup(item, group)
      this.render()
      if (!this.editing) {
        $('catalogDetails').focus({preventScroll:true})
        notify('Moved to '+after.name)
        return
      }
      for (const key of Object.keys(inventory.groups)) {
        $(inventory.prefix+'Group'+key).setAttribute('aria-pressed', String(group === key))
      }
      inventory.element('Status').textContent = 'Moved to '+after.name
      $(inventory.prefix+'Group'+group).focus({preventScroll:true})
    })
    showNestedDialog(dialog)
  }
}
