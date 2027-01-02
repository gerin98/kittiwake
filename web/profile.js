'use strict'

// Only extra flags and the icon live in preferences. Derive the launch prefix
// from the current name, including while a rename is still a draft.
let savedProfileOptions = new Map()
let pendingRename, renameOptions, renameBadges
const optionsForName = name => p?.name === name && p.options ? p.options : savedProfileOptions.get(name) || {}
const command = (name, flags = optionsForName(name).flags) => name ? 'codex -p '+name.toLowerCase()+(flags ? ' '+flags : '') : 'codex'

function flagsError(text) {
  if (text.length > 1024 || /[\p{Cc}\p{Cf}\u2028\u2029]/u.test(text))
    return 'Enter a single line of up to 1024 characters without hidden control characters.'
  if (text && !text.startsWith('-')) return 'Enter only the extra flags, such as --cd ~/Trips.'
  if (/(^|\s)(-p\S*|--profile(?:=\S*)?)(?=\s|$)/.test(text))
    return 'Kittiwake adds the profile name automatically. Remove -p or --profile.'
  return ''
}

function loadProfileOptions(data) {
  savedProfileOptions = new Map()
  for (const [name, value] of Object.entries(data)) {
    if (!name || !value) continue
    const options = {}
    if (validBadge(value, profileGlyphs)) Object.assign(options, {icon:value.icon, color:value.color})
    if (typeof value.flags === 'string' && value.flags && !flagsError(value.flags)) options.flags = value.flags
    savedProfileOptions.set(name, options)
  }
}

function saveProfileOptions(name, options) {
  if (!Object.keys(options).length && !savedProfileOptions.has(name)) return
  savedProfileOptions.set(name, options)
  send({action:'profileOptions', name, options})
}

function profileIcon(profile) {
  const options = optionsForName(profile.name)
  if (!validBadge(options, profileGlyphs)) return icon(profileSymbol(profile))
  return `<i class="profile-icon tone-${options.color}">${icon(options.icon)}</i>`
}

function moveToolDrafts(oldName, newName) {
  for (const list of toolLists) {
    const switches = list.drafts.get(oldName)
    list.drafts.delete(oldName)
    if (switches) list.drafts.set(newName, switches)
  }
  setToolScope(newName)
}

function renameDraft(name, options) {
  moveToolDrafts(p.name, name)
  p.options = {...options}
  p.name = name
}

function editProfile() {
  const fresh = !installed(p.name)
  const options = optionsForName(p.name)
  const dialog = $('modal')
  dialog.innerHTML = `<form id="profileForm" novalidate>
    <h2 id="modalTitle">Edit profile</h2>
    <div class="role-identity">
      <label>Profile name
        <input id="profileName" required autofocus maxlength="64" spellcheck="false" autocomplete="off" autocorrect="off">
      </label>
      <div class="lab">Sidebar icon
        <button id="profileIcon" type="button" aria-haspopup="dialog" aria-controls="badgePicker"></button>
      </div>
    </div>
    <div class="row command-label">
      <label for="profileFlags">Launch flags</label>
      <button id="resetFlags" type="button" class="plain">${icon('undo')}Clear flags</button>
    </div>
    <input id="profileFlags" maxlength="1024" spellcheck="false" autocomplete="off" autocorrect="off" placeholder="Optional, e.g. --cd ~/Trips">
    <label for="profileCommand" class="command-label">Launch command</label>
    <output id="profileCommand" for="profileName profileFlags"></output>
    <small class="hint">Kittiwake copies this command without running it. Flags and icons are saved on this Mac. Keep secrets out of the flags.</small>
    <p id="profileError" role="alert" hidden></p>
    <div class="actions">
      <button type="button" id="cancelProfile">Cancel</button>
      <button type="submit" class="primary" id="saveProfile"></button>
    </div>
  </form>`
  const field = $('profileName'), flags = $('profileFlags')
  field.value = p.name
  flags.value = options.flags || ''
  let badge = validBadge(options, profileGlyphs) ? {icon:options.icon, color:options.color} : null
  const automatic = () => ({icon:profileSymbol({...p, name:field.value.trim() || p.name}), color:'violet'})
  function update() {
    const name = field.value.trim()
    $('profileCommand').textContent = command(name || '<name>', flags.value.trim())
    $('resetFlags').disabled = !flags.value
    $('saveProfile').textContent = fresh ? 'Update draft' : name === p.name ? 'Save changes' : 'Review rename'
    $('profileIcon').innerHTML = badgeHTML(badge || automatic())+
      '<span>'+(badge ? badgeLabel(badge) : 'Automatic')+'</span>'+icon('edit')
    $('profileIcon').setAttribute('aria-label', 'Choose profile icon and color, '+badgeLabel(badge || automatic()))
  }
  update()
  function changed() {
    update()
    $('profileError').hidden = true
    send({action:'dirty', value:true})
  }
  field.oninput = flags.oninput = changed
  click('resetFlags', () => { flags.value = ''; changed(); flags.focus() })
  click('profileIcon', () => chooseBadge(field.value.trim(), badge,
    'Reset follows the profile name and mode.', 'Use icon', picked => {
      badge = picked
      changed()
    }, automatic()))
  click('cancelProfile', () => { dialog.close(); reportDirty() })
  dialog.oncancel = () => { if ($('profileForm')) reportDirty() }
  $('profileForm').onsubmit = event => {
    event.preventDefault()
    update()
    const name = field.value.trim()
    const error = (control, message) => {
      $('profileError').textContent = message
      $('profileError').hidden = false
      control.focus()
    }
    if (!/^[a-zA-Z0-9_][a-zA-Z0-9_-]{0,63}$/.test(name))
      return error(field, 'Use letters, digits, underscores or hyphens. Start with a letter, digit or underscore.')
    if (name !== p.name && state.profiles.some(r => r.name.toLowerCase() === name.toLowerCase()))
      return error(field, 'Choose an unused name. Changing only the capitalization is unavailable.')
    const text = flags.value.trim()
    const warning = flagsError(text)
    if (warning) return error(flags, warning)
    const next = {...badge}
    if (text) next.flags = text
    dialog.close()
    if (fresh) {
      renameDraft(name, next)
      draw()
    } else if (name === p.name) {
      saveProfileOptions(name, next)
      draw()
      notify('Profile details saved on this Mac.')
    } else {
      renameOptions = next
      renameBadges = new Map(savedBadges)
      request('preview', {renameProfile:{from:p.name, to:name}})
    }
  }
  dialog.showModal()
  field.focus()
}

function confirmRename(res) {
  const rename = pendingRename
  const files = res.files.map(path => (res.removed.includes(path) ? 'Remove ' : 'Write ')+path)
  const launch = command(rename.to, renameOptions.flags || '')
  popup('Rename '+title(rename.from)+' to '+title(rename.to)+'?',
    `<p>Use <b>${esc(launch)}</b> for new sessions. Update any scripts that use the old profile name.</p>
     <p>Saved settings and private specialists move with the profile. Pending edits stay open.</p>
     <p class="file-label">File changes</p><div class="changes">${files.map(esc).join('<br>')}</div>
     <p>${undoNotice}</p>`, 'Rename profile', () => request('save', {renameProfile:rename}))
  click('cancel', () => { $('modal').close(); reportDirty() })
  $('modal').oncancel = () => reportDirty()
}

function finishRename() {
  const {from, to} = pendingRename
  lastLibrarySave = ''
  saveProfileOptions(to, renameOptions)
  moveToolDrafts(from, to)
  base = installed(to)
  p.name = to
  for (const role of p.roles) {
    if (role.template?.profile === from) role.template.profile = to
    if (!role.source?.startsWith('profile-editor-roles/')) continue
    const dest = base.roles.find(r => r.name === role.name)
    saveBadge(dest, renameBadges.get(role.source) || defaultBadge(role.name))
    role.source = dest.source
  }
  draw()
  notify('Renamed to '+title(to)+'. Use Undo last save to restore the old name.')
}
