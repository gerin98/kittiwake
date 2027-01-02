'use strict'

// All artwork uses a 24-point grid and inherits its foreground color.
const paths = {
  check: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6',
  stack: 'M3 7l9-4 9 4-9 4z M3 12l9 4 9-4 M3 17l9 4 9-4',
  user: 'M8 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2',
  add: 'M12 5v14M5 12h14',
  copy: 'M8 8h12v13H8zM16 5V3H4v13h1',
  undo: 'M4 5v6h6M4 11c3-6 15-6 16 1 1 6-4 9-10 7',
  refresh: 'M20 4v6h-6M4 20v-6h6M4 10a8 8 0 0 1 15-2l1 2M20 14a8 8 0 0 1-15 2l-1-2',
  spark: 'M12 2l2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6z',
  code: 'M7 7l-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
  download: 'M12 3v12M7 10l5 5 5-5M3 15v4a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-4',
  info: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M11 11h1v6m-1.5 0h3M12 7.2v.3',
  edit: 'M4 16L16 4l4 4L8 20l-5 1zM13 7l4 4',
  remove: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7',
  library: 'M4 4v16M9 4v16M14 5l4-1 3 15-4 1z',
  server: 'M3 4h18v6H3zM3 14h18v6H3zM7 7h1M7 17h1',
  folder: 'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18',
  plugin: 'M8 3v5M16 3v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v3',
  storefront: 'M3 9l2-6h14l2 6a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0ZM9 9l1-6m4 0 1 6M4 11v10h16V11M10 21v-6h4v6',
  link: 'M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2',
  back: 'M20 12H4m7-7-7 7 7 7',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  persistent: 'M12 12C9 7 7 6 5 7s-3 3-3 5 1 4 3 5 4 0 7-5 5-6 7-5 3 3 3 5-1 4-3 5-4 0-7-5Z',
  display: 'M3 4h18v13H3zM12 17v4M8 21h8',
  tick: 'M5 12l5 5 9-10',
  agents: 'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M2 20v-1a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v1M16 4.4a3.8 3.8 0 0 1 0 7.2M18.5 15.2A4.3 4.3 0 0 1 22 19.5V20',
  sliders: 'M3 5h3m4 0h11M3 12h11m4 0h3M3 19h5m4 0h9M10 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 19a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  network: 'M15 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M8 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M22 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M10.5 7.6l-4 7.8M13.5 7.6l4 7.8M8 18h8',
  plane: 'M21 3q-1.5-1.5-4 1l-4.5 4.5-9-2L2 8l7 4-4 5-3-.3 3 2.3 2.3 3-.3-3 5-4 4 7 1.5-1.5-2-9L20 7q2.5-2.5 1-4Z',
  bot: 'M12 3v4M10 3h4M6 7h12a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2M2 12v3m20-3v3M9 12v2m6-2v2M10 17h4',
  compass: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M16.5 7.5l-2.8 6.2-6.2 2.8 2.8-6.2z',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
  review: 'M8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2M9 2h6a1 1 0 0 1 1 1v3H8V3a1 1 0 0 1 1-1M8 14l3 3 5-6',
  book: 'M12 6Q9 3 2 4v15q7-1 10 2 3-3 10-2V4q-7-1-10 2v15',
  flask: 'M8 3h8M10 3v7l-6 9a1.3 1.3 0 0 0 1 2h14a1.3 1.3 0 0 0 1-2l-6-9V3M7.5 14h9',
  activity: 'M2 12h5l3-9 4.5 18 3-9H22',
  terminal: 'M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M6.5 9l3.5 3-3.5 3M13 15h4',
  bug: 'M8 8V7a4 4 0 0 1 8 0v1m-7-4L7 2m8 2 2-2M7 9h10v7a5 5 0 0 1-10 0zM12 13v7M7 11 3 8m4 7H2m5 3-4 3M17 11l4-3m-4 7h5m-5 3 4 3',
  branch: 'M8 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M8 19a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M21 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M5.5 7.5v9M18.5 7.5c0 7-13 2-13 9',
  shield: 'M12 2Q8 5 4 5v6c0 5 3 8 8 11 5-3 8-6 8-11V5q-4 0-8-3M8.5 12l2.5 2.5 4.5-5',
  rocket: 'M7 12Q11 3 21 3q0 10-9 14zM8 10H3l3-4h5m3 10v5l4-3v-5M16.5 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0M6 16q-3 0-3 5 5 0 5-3',
  cpu: 'M5 5h14v14H5zM9 9h6v6H9zM8 5V2m8 3V2M8 22v-3m8 3v-3M2 8h3m-3 8h3M19 8h3m-3 8h3',
  database: 'M20 5.5c0 4.6-16 4.6-16 0s16-4.6 16 0v13c0 4.6-16 4.6-16 0v-13M4 12c0 4.6 16 4.6 16 0',
  cloud: 'M7 19a5 5 0 1 1 0-10 7 7 0 0 1 13 3 3.7 3.7 0 0 1-1.5 7z',
  globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  phone: 'M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2M10 5h4m-3 14h2',
  box: 'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
  file: 'M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h6',
  list: 'M4 5l1.5 2 3-4M12 5h9M4 12l1.5 2 3-4M12 12h9M4 19l1.5 2 3-4M12 19h9',
  calendar: 'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2M7 2v6m10-6v6M3 10h18M7 14h1m3 0h1m3 0h1m-9 3h1m3 0h1',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2',
  mail: 'M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2M3 7l9 6 9-6',
  chat: 'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2M7 9h10M7 13h6',
  chart: 'M3 3v18h18M8 16v-6m5 6V5m5 11v-4',
  trend: 'M3 18l7-8 4 4 7-8m-7 0h7v7',
  dollar: 'M12 2v20M17 6h-7a3 3 0 0 0 0 6h4a3 3 0 0 1 0 6H6',
  bulb: 'M9 17q0-2-2-4a6.5 6.5 0 1 1 10 0q-2 2-2 4zM10 21h4M10 9l2 2 2-2M12 11v6',
  palette: 'M12 2a10 10 0 0 0 0 20 2 2 0 0 0 2-3q-2-4 2-4h2c6 0 5-13-6-13M6 12a.7.7 0 1 0 1.4 0 .7.7 0 1 0-1.4 0M9 7.5a.7.7 0 1 0 1.4 0 .7.7 0 1 0-1.4 0M14.5 7a.7.7 0 1 0 1.4 0 .7.7 0 1 0-1.4 0',
  camera: 'M4 7h4l2-3h4l2 3h4a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  music: 'M10 17a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0V5l11-2v12a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0',
  bolt: 'M14 2 4 14h7l-1 8 10-12h-7z',
  sun: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5',
  moon: 'M21 14A10 10 0 0 1 10 3a9.5 9.5 0 1 0 11 11z',
  star: 'M12 2l3 6.5 7 1-5 5 1.2 7-6.2-3.3-6.2 3.3 1.2-7-5-5 7-1z',
  heart: 'M12 21 4 13C-2 6 7 0 12 7c5-7 14-1 8 6z',
  flag: 'M5 22V4q4-3 8 0t8 0v11q-4 3-8 0t-8 0',
  target: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 12h.1'
}

function icon(key) {
  const d = Object.hasOwn(paths, key) ? paths[key] : paths.user
  return `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${d}"/></svg>`
}


// Human-readable labels and search terms. Only these local glyphs can appear on badges.
const glyphs = {
  user:['Person','profile specialist assistant agent'], bot:['Robot','ai assistant automation agent'],
  compass:['Compass','direction navigate discover'], search:['Search','magnify code explorer investigate find'],
  review:['Review','clipboard check approval audit'], book:['Book','docs research reading documentation'],
  flask:['Flask','test engineer laboratory science experiments'], activity:['Activity','monitor pulse ci diagnostics investigator'],
  code:['Code','development programming developer'], terminal:['Terminal','shell command script console cli'],
  bug:['Bug','debug fix testing issue'], branch:['Branch','git version control merge'],
  shield:['Shield','security privacy safe audit'], rocket:['Rocket','deploy release launch build'],
  cpu:['Chip','cpu hardware system performance'], database:['Database','sql storage data server'],
  server:['Server','mcp host backend api'], cloud:['Cloud','infrastructure services deploy'],
  globe:['Globe','internet web network world'], phone:['Phone','mobile android ios device app'],
  display:['Desktop','display monitor computer screen ui'], box:['Package','box build dependencies module'],
  stack:['Layers','stack architecture design'], plugin:['Plug','plugin integration extension connector'],
  file:['Document','notes file text documentation'], folder:['Folder','files directory storage'],
  library:['Library','books research knowledge skills'], list:['Checklist','tasks todo review plan'],
  calendar:['Calendar','events scheduling date'], clock:['Clock','time timer history schedule'],
  mail:['Mail','message email inbox'], chat:['Chat','conversation message communication'],
  chart:['Chart','analytics reporting data graph'], trend:['Trend','growth analytics sales performance'],
  dollar:['Dollar','finance budget money cost expenses'], bulb:['Idea','light bulb inspiration'],
  palette:['Palette','design art paint color ui'], edit:['Pencil','edit write author draft'],
  camera:['Camera','image photo screenshot'], music:['Music','sound audio note'],
  bolt:['Lightning','bolt speed fast power'], spark:['Spark','ai magic ultra'],
  sun:['Sun','everyday light day'], moon:['Moon','dark night'],
  star:['Star','favorite featured'], heart:['Heart','health favorite care'],
  flag:['Flag','milestone report priority'], target:['Target','goal focus precision']
}
const profileGlyphs = {plane:['Airplane','travel trip flights'], network:['Network','complex connections'],
  persistent:['Infinity','persistent'], ...glyphs}
const badgeColors = ['slate','blue','sky','teal','green','lime','amber','orange','red','rose','violet','indigo']
const defaultBadges = {
  code_explorer:{icon:'search',color:'teal'},
  code_reviewer:{icon:'review',color:'violet'},
  ci_investigator:{icon:'activity',color:'orange'},
  docs_researcher:{icon:'book',color:'rose'},
  test_engineer:{icon:'flask',color:'blue'}
}
const defaultBadge = name => Object.hasOwn(defaultBadges,name) ? defaultBadges[name] : {icon:'user',color:'blue'}
const validBadge = (b, choices = glyphs) => typeof b?.icon === 'string' && Object.hasOwn(choices,b.icon) && badgeColors.includes(b.color)
const badgeLabel = b => profileGlyphs[b.icon][0]+' · '+title(b.color)
const sameBadge = (a,b) => a.icon === b.icon && a.color === b.color
let savedBadges = new Map()

function loadBadges(data) {
  savedBadges = new Map(Object.entries(data).filter(([,b]) => validBadge(b)))
}

function roleBadge(role) {
  if (validBadge(role?.badge)) return role.badge
  return savedBadges.get(role?.source) || defaultBadge(role?.name)
}

function badgeHTML(badge) {
  return `<i class="role-badge tone-${badge.color}" aria-hidden="true">${icon(badge.icon)}</i>`
}

function saveBadge(role, badge) {
  if (!role?.source || !validBadge(badge) || sameBadge(roleBadge(role), badge)) return
  const value = {icon:badge.icon, color:badge.color}
  savedBadges.set(role.source, value)
  send({action:'roleBadge', source:role.source, ...value})
}

// Resolve the real destination returned by a successful save. Never persist a discarded draft.
function commitDraftBadges(draft, result) {
  const saved = result.profiles.find(profile => profile.name === draft?.name)
  if (!saved) return
  for (const role of draft.roles) {
    if (role.remove) continue
    const destination = saved.roles.find(r => r.name === role.name)
    if (!destination) continue
    const copied = draft.name && destination.source !== role.source &&
      destination.source.startsWith('profile-editor-roles/')
    if (role.new || copied) saveBadge(destination, roleBadge(role))
  }
}

function profileSymbol(profile) {
  if (!profile.name) return 'sliders'
  const name = profile.name.toLowerCase()
  if (name === 'everyday') return 'sun'
  if (name === 'complex') return 'network'
  return profile.effort === 'ultra' ? 'spark' : profile.effort === 'persistent' ? 'persistent' : 'stack'
}

// Keep the outer form mounted while selecting a badge, including partially typed fields.
function chooseBadge(name, initial, note, button, apply, profileDefault = null) {
  const dialog = $('badgePicker')
  const choices = profileDefault ? profileGlyphs : glyphs
  let automatic = !initial
  let picked = {...(initial || profileDefault)}
  let icons = Object.keys(choices)
  const colorId = key => 'color'+title(key)
  const glyphId = key => 'glyph'+title(key)
  dialog.innerHTML = `<div class="badge-head">
      <div id="badgeSample"></div>
      <div><h2 id="badgeTitle">Icon &amp; color</h2><small id="badgeLabel" role="status"></small></div>
      <button class="plain" id="resetBadge" type="button">${icon('undo')}Reset</button>
    </div>
    <div id="badgeColors" role="group" aria-label="Color">
      ${badgeColors.map(color => `<button type="button" class="swatch tone-${color}" id="${colorId(color)}"
        aria-label="${title(color)}" title="${title(color)}">${icon('tick')}</button>`).join('')}
    </div>
    <div class="row icon-search">
      <div>Icon library <span id="glyphCount" class="count"></span></div>
      <input id="iconSearch" type="search" placeholder="Search icons" aria-label="Search icons" autocomplete="off" spellcheck="false">
    </div>
    <div id="iconGrid" role="group" aria-label="${profileDefault ? 'Profile' : 'Specialist'} icons"></div>
    <div class="actions">
      <small>${esc(note)}</small>
      <button id="cancelBadge" type="button">Cancel</button>
      <button id="applyBadge" class="primary" type="button">${esc(button)}</button>
    </div>`

  function selection(keys, id, value) {
    const tab = keys.includes(value) ? value : keys[0]
    for (const key of keys) {
      $(id(key)).setAttribute('aria-pressed', String(key === value))
      $(id(key)).tabIndex = key === tab ? 0 : -1
    }
  }
  function update() {
    $('badgeSample').innerHTML = badgeHTML(picked)
    $('badgeLabel').textContent = (name ? (profileDefault ? title(name) : roleName(name))+' · ' : '')+badgeLabel(picked)
    $('iconGrid').className = 'tone-'+picked.color
    selection(badgeColors, colorId, picked.color)
    selection(icons, glyphId, picked.icon)
  }
  function bindGrid(keys, id, key, columns, select) {
    const index = keys.indexOf(key)
    click(id(key), () => { automatic = false; select(key); update() })
    $(id(key)).onkeydown = event => {
      const offset = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-columns, ArrowDown:columns}[event.key]
      if (!offset) return
      event.preventDefault()
      const next = keys[index + offset]
      if (next) {
        automatic = false
        select(next)
        update()
        $(id(next)).focus()
      }
    }
  }
  function filter(value) {
    const query = value.trim().toLowerCase()
    icons = Object.keys(choices).filter(key => [key,...choices[key]].join(' ').toLowerCase().includes(query))
    $('glyphCount').textContent = icons.length
    $('iconGrid').innerHTML = icons.map(key => `<button id="${glyphId(key)}" type="button"
      title="${choices[key][0]}" aria-label="${choices[key][0]}">${icon(key)}</button>`).join('') ||
      '<p role="status">No matching icons. Try “code” or “design”.</p>'
    for (const key of icons) bindGrid(icons,glyphId,key,8,value => picked.icon = value)
    update()
  }
  for (const key of badgeColors) bindGrid(badgeColors,colorId,key,badgeColors.length,value => picked.color = value)
  $('iconSearch').oninput = e => filter(e.target.value)
  $('iconSearch').onkeydown = e => {
    if (!icons.length || !['Enter','ArrowDown'].includes(e.key)) return
    e.preventDefault()
    automatic = false
    picked.icon = icons[0]
    update()
    $(glyphId(icons[0])).focus()
  }
  click('resetBadge', () => {
    automatic = !!profileDefault
    picked = {...(profileDefault || defaultBadge(name))}
    $('iconSearch').value = ''
    filter('')
  })
  click('cancelBadge', () => dialog.close())
  click('applyBadge', () => {
    dialog.close()
    if (profileDefault) apply(automatic ? null : picked)
    else if (!sameBadge(picked,initial)) apply(picked)
  })
  filter('')
  showNestedDialog(dialog)
  $('iconSearch').focus()
}
