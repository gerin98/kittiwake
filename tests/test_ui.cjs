// Exercise the app script, native message contract and Python backend in a disposable home.
const {readFileSync, writeFileSync, mkdtempSync, rmSync, existsSync} = require('node:fs')
const {execFileSync} = require('node:child_process')
const {tmpdir} = require('node:os')
const {join} = require('node:path')
const assert = require('node:assert/strict')
const root = join(__dirname, '..')
const home = mkdtempSync(join(tmpdir(), 'profiles-ui-'))
process.on('exit', () => rmSync(home, {recursive:true, force:true}))
execFileSync('python3', ['-B', '-c', [
  'import shutil, sys',
  'from tests import test_modes',
  'fixture=test_modes.ModeTests()',
  'fixture.setUp()',
  'shutil.copytree(fixture.home,sys.argv[1],dirs_exist_ok=True)',
  'fixture.doCleanups()'
].join('\n'), home], {cwd:root})
const call = message => {
  const response = execFileSync('python3', ['-I','-B',join(root,'backend','editor.py')], {
    env:{...process.env, CODEX_HOME:home}, input:JSON.stringify(message), encoding:'utf8'
  })
  assert(!response.includes('private-example-value'), 'Private configuration reached the editor')
  return JSON.parse(response)
}
const ui = ['icons.js','profile.js','skills.js','overview.js','catalog.js','app.js'].map(file=>readFileSync(join(root,'web',file),'utf8')).join('\n')
const messages = [], els = {}, attr = {}
const props = () => ({
  setAttribute(k, v) { this[k]=v },
  getAttribute(k) { return this[k] },
  getBoundingClientRect() { return {top:0,bottom:0} }
})
function clearChildren(element) {
  for (const id of element?.children || []) {
    clearChildren(els[id])
    delete els[id]
  }
}
function elem(id) {
  const el = {id, value:'', ...props(), focus(){document.activeElement=this}, reportValidity(){return true},
    click(){this.onclick()}, scrollIntoView(){},
    images:[],
    querySelector(selector) {
      assert.equal(selector,'.role-badge')
      const images = this.images
      return {append:image=>images.push(image.src)}
    },
    showModal(){this.open=true}, close(){this.open=false},
    set innerHTML(v) {
      this.text = v
      this.images = []
      clearChildren(this)
      this.children = [...v.matchAll(/id="([a-zA-Z0-9]+)"/g)].map(m => m[1])
      this.children.forEach(elem)
      if (id !== 'app') return
      for (const key of ['index','effort','mode','theme']) {
        attr[key] = [...v.matchAll(new RegExp('<[^>]+data-'+key+'="([^"]*)"[^>]*>','g'))].map(m => {
          const id = m[0].match(/ id="(\w+)"/)?.[1]
          const button = els[id] || props()
          button.dataset = {[key]:m[1]}
          return button
        })
      }
    }
  }
  els[id] = el
  return el
}
for (const id of ['modal','badgePicker','groupConfirm','app','toast']) elem(id)
const document = {
  documentElement:{dataset:{}},
  getElementById:id => els[id],
  querySelectorAll:key => attr[key.slice(6,-1)] || []
}
const media = {matches:false, addEventListener(type, fn) { this.change=fn }}
const window = {
  Image:class {
    set src(value) {
      assert.match(value,/^data:image\/(png|svg\+xml);base64,/)
      this.source = value
      if (!value.endsWith('broken')) this.onload()
    }
    get src() { return this.source }
  },
  initialTheme:'dark', matchMedia:() => media,
  addEventListener(key, fn){this[key]=fn},
  webkit:{messageHandlers:{profiles:{postMessage:m => messages.push(structuredClone(m))}}}
}
const api = Function('document','window','setTimeout','clearTimeout',ui+
  '\nreturn {receive, receiveInventory, receiveOverview, showSettings, get:()=>p, theme:()=>theme, roleBadge, loadBadges, loadProfileOptions, profileSymbol, glyphs, paths, badgeColors}')(document,window,()=>{},()=>{})
const group = (key,value) => attr[key].find(e => e.dataset[key]===value).onclick()
const current = () => document.documentElement.dataset.appearance
function assertHeader(dirty, named) {
  assert.equal(els.saved.hidden, dirty)
  assert.equal(els.reset.hidden, !dirty)
  assert.equal(els.save.hidden, !dirty)
  assert.equal(els.draftMark.hidden, !dirty)
  assert.equal(els.apply.hidden, dirty || !named)
  assert.equal(els.limitError.hidden, true)
  assert.deepEqual(messages.at(-1), {action:'dirty',value:dirty})
}
const load = messages.shift()
assert.equal(load.action,'load')
const data = call(load)
// An installed custom role should work even if the app has never seen its name.
const custom = structuredClone(data)
custom.profiles[0].roles.push({name:'custom_helper', description:'Look at <main> & "settings".', model:'', effort:''})
api.receive(custom)
els.aboutRole1.onclick()
assert.equal(els.modal.open,true)
assert.match(els.modal.text,/Look at &lt;main&gt; &amp; &quot;settings&quot;/)
assert.match(els.modal.text,/Use custom_helper to help with/)
els.closeGuide.onclick()
assert.equal(els.modal.open,false)
api.receive(data)
assert.equal(current(),'dark')
// A first install may have only global defaults. A late response from its
// previous visit must not replace the current results after re-opening.
{
  api.receive({...data, profiles:[data.profiles[0]]})
  const start = messages.length
  const reads = () => messages.slice(start).filter(m=>m.action==='overview')
  els.overviewNav.onclick()
  assert.equal(els.overviewComparison.hidden,true)
  assert.equal(els.overviewFilter.hidden,true)
  const initial = reads()
  assert.equal(initial.length,3)
  els.currentNav.onclick()
  els.overviewNav.onclick()
  assert.equal(reads().length,4) // Bound in-flight reads across both visits.
  api.receiveOverview(reads().at(-1).id,{skills:[]})
  for (const {id} of initial) api.receiveOverview(id,{error:'Old failure'})
  const current = reads().slice(initial.length)
  assert.equal(current.length,3)
  for (const {id,kind} of current.slice(1)) api.receiveOverview(id,{[kind]:[]})
  assert.equal(els.overviewWarning.hidden,true)
  assert.match(els.overviewRows.text,/No items/)
  assert.equal(els.overviewRefresh.disabled,false)
  els.currentNav.onclick()
  api.receive(data)
}
assert.match(els.app.text,/class="brand".*src="kittiwake\.svg".*>Kittiwake</)
assert.match(els.app.text,/No pending changes/)
assert.match(els.app.text,/>Review agents<\/button>/)
const sidebar = els.app.text.match(/<aside>([\s\S]*?)<\/aside>/)[1]
assert.doesNotMatch(sidebar,/available via Codex|id="availability"/)
assert.match(sidebar,/id="reload" title="Reread saved profiles/)
assert.match(sidebar,/id="undo" title="Restore the files/)
assert.match(els.app.text,/Models available via Codex <span class="count">2<\/span>/)
assert.doesNotMatch(els.app.text,/local models/)
assert.match(els.app.text,/Global defaults/)
assert.match(els.app.text,/Code explorer/)
assert.equal(els.settings.hidden,true)
assert.equal(els.deleteProfile,undefined)
assert.equal(els.editProfile,undefined)
assertHeader(false,false)
// Only the native app can request first-launch setup. A later reload cannot
// restore a rule the user has deleted.
{
  assert.equal(els.autoDelegate,undefined)
  assert.doesNotMatch(els.app.text,/Ask Codex to use specialists|delegationHint/)
  assert.equal(existsSync(join(home,'AGENTS.md')),false)
  els.reload.onclick()
  api.receive(call({action:'firstLaunch'}))
  assert.match(els.toast.textContent,/Added a specialist delegation rule/)
  assert.equal(els.autoDelegate,undefined)
  assert.equal(els.refreshDelegation,undefined)
  assertHeader(false,false)
  rmSync(join(home,'AGENTS.md'))
  els.reload.onclick()
  assert.equal(messages.at(-1).action,'load')
  api.receive(call(messages.at(-1)))
  assert.equal(existsSync(join(home,'AGENTS.md')),false)
}
// An older generated list stays untouched until the user reviews its replacement.
{
  const guide = join(home,'AGENTS.md')
  const legacy = 'My own rules\n\n<!-- Kittiwake:delegation:start -->\nShared specialists\n- code_explorer\n<!-- Kittiwake:delegation:end -->\n'
  writeFileSync(guide,legacy)
  els.reload.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().delegationStale,true)
  assert.equal(els.autoDelegate,undefined)
  els.refreshDelegation.onclick()
  const preview = call(messages.at(-1))
  assert.deepEqual(preview.files,['AGENTS.md'])
  api.receive(preview)
  assert.match(els.modal.text,/replace only its marked section/)
  assert.doesNotMatch(els.modal.text,/code_explorer|My own rules/)
  els.cancel.onclick()
  assert.equal(readFileSync(guide,'utf8'), legacy)
  els.refreshDelegation.onclick()
  api.receive(call(messages.at(-1)))
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(els.refreshDelegation,undefined)
  assert.equal(readFileSync(guide,'utf8'), 'My own rules\n\n'+preview.delegation+'\n')
  els.undo.onclick()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().delegationStale,true)
  assert.equal(readFileSync(guide,'utf8'),legacy)
  rmSync(guide)
  els.reload.onclick()
  api.receive(call(messages.at(-1)))
}
// Reload reads the saved state. With a draft, nothing happens until the user confirms.
{
  const saved = structuredClone(api.get())
  els.reload.onclick()
  assert.deepEqual(messages.at(-1),{action:'load',revision:data.revision})
  api.receive(call(messages.at(-1)))
  assert.deepEqual(api.get(),saved)
  els.plus.onclick()
  const start = messages.length
  els.reload.onclick()
  assert.match(els.modal.text,/Discard and reload/)
  els.cancel.onclick()
  assert.equal(api.get().limit,saved.limit+1)
  assert.equal(messages.length,start)
  els.reload.onclick()
  els.go.onclick()
  assert.deepEqual(messages.at(-1),{action:'load',revision:data.revision})
  api.receive(call(messages.at(-1)))
  assert.deepEqual(api.get(),saved)
  assertHeader(false,false)
}
assert.equal(api.profileSymbol({name:'everyday',effort:'ultra'}),'sun')
assert.equal(api.profileSymbol({name:'complex',effort:'low'}),'network')
assert.equal(api.profileSymbol({name:'custom',effort:'persistent'}),'persistent')
const glyphPaths = Object.keys(api.glyphs).map(key=>api.paths[key])
assert(glyphPaths.every(p=>p.startsWith('M')))
assert.equal(new Set(glyphPaths).size,48)
assert.equal(new Set(api.badgeColors).size,12)
const explorer = api.get().roles[0]
api.loadBadges({[explorer.source]:{icon:'<img>',color:'bad" value'}})
assert.deepEqual(api.roleBadge(explorer),{icon:'search',color:'teal'})
api.loadBadges({[explorer.source]:{icon:'rocket',color:'rose'}})
assert.deepEqual(api.roleBadge(explorer),{icon:'rocket',color:'rose'})
assert.deepEqual(api.roleBadge({...explorer,source:'profile-editor-roles/other/code_explorer.toml'}),{icon:'search',color:'teal'})
api.loadBadges({})
{
  const original = structuredClone(api.get())
  const start = messages.length
  els.aboutSubagents.onclick()
  assert.match(els.modal.text,/How subagents work/)
  assert(els.modal.text.includes(original.limit+' subagents'))
  els.copyPrompt.onclick()
  assert.match(messages.at(-1).text,/two subagents in parallel/)
  els.openAgentDocs.onclick()
  assert.deepEqual(messages.at(-1),{action:'subagentGuide'})
  els.go.onclick()
  els.aboutSpecialists.onclick()
  assert.match(els.modal.text,/How specialists work/)
  assert.match(els.modal.text,/AGENTS\.md/)
  els.copyPrompt.onclick()
  assert.match(messages.at(-1).text,/^Use code_explorer to/)
  els.go.onclick()
  assert.deepEqual(api.get(),original)
  assert.deepEqual(messages.slice(start).map(m=>m.action),['copy','subagentGuide','copy'])
  els.limit.valueAsNumber=1
  els.limit.oninput()
  els.aboutSubagents.onclick()
  assert.match(els.modal.text,/1 subagent<\/b>/)
  assert.doesNotMatch(els.modal.text,/two subagents/)
  els.go.onclick()
  els.reset.onclick()
  assertHeader(false,false)
}
function submitRole({name='release_auditor',description='Check <release> "readiness".',
                     instructions='Read the release notes.\nReport blockers.',model='',effort=''}={}) {
  els.roleName.value=name
  els.roleDescription.value=description
  els.roleInstructions.value=instructions
  els.roleModel.value=model
  els.roleEffort.value=effort
  els.roleForm.onsubmit({preventDefault(){}})
}
// Specialist appearance is staged for drafts and persisted independently for installed roles.
{
  const start = messages.length
  const original = structuredClone(api.get())
  const badgeMessages = () => messages.slice(start).filter(m => m.action === 'roleBadge')
  const rocket = {icon:'rocket', color:'teal'}
  const shield = {icon:'shield', color:'rose'}
  function searchIcons(value) {
    els.iconSearch.value = value
    els.iconSearch.oninput({target:els.iconSearch})
  }
  function pickRocket() {
    assert.equal(els.badgePicker.open,true)
    searchIcons('RoCkEt')
    assert.match(els.iconGrid.text,/glyphRocket/)
    assert.doesNotMatch(els.iconGrid.text,/glyphShield/)
    els.glyphRocket.onclick()
    els.colorTeal.onclick()
    els.applyBadge.onclick()
    assert.equal(els.badgePicker.open,false)
  }
  function pickShield(cancel=false) {
    searchIcons('')
    els.glyphShield.onclick()
    els.colorRose.onclick()
    if (cancel) els.cancelBadge.onclick()
    else els.applyBadge.onclick()
    assert.equal(els.badgePicker.open,false)
  }
  function leaveGuide() {
    if (els.modal.open) els.closeGuide.onclick()
  }

  // Use the actual form values on submission. A helper that repopulates the form
  // after picking a badge would mask fields lost when the dialog is redrawn.
  els.newSpecialist.onclick()
  const fields = {
    roleName:'launch_check', roleDescription:'Review <quoted> "details".',
    roleInstructions:'Keep this first line.\nAnd the second 🚀.',
    roleModel:'gpt-0.2-sol', roleEffort:'high'
  }
  for (const [id,value] of Object.entries(fields)) els[id].value = value
  els.roleForm.oninput()
  els.roleIcon.onclick()
  pickRocket()
  assert.equal(els.modal.open,true)
  for (const [id,value] of Object.entries(fields)) assert.equal(els[id].value,value,id)
  els.roleIcon.onclick()
  pickShield(true)
  els.roleIcon.onclick()
  searchIcons('shield')
  els.glyphShield.onclick()
  els.badgePicker.onkeydown({key:'Escape',preventDefault(){},stopPropagation(){}})
  assert.equal(els.badgePicker.open,false)
  assert.equal(els.modal.open,true)
  for (const [id,value] of Object.entries(fields)) assert.equal(els[id].value,value,id)
  assert.deepEqual(api.get(),original)
  els.roleForm.onsubmit({preventDefault(){}})
  assert.deepEqual(api.get().roles[1].badge,rocket)
  assert.equal(api.get().roles[1].instructions,fields.roleInstructions)
  assert.equal(api.get().roles[1].model,fields.roleModel)
  assertHeader(true,false)

  // Accept a picker edit but cancel the outer form, then commit the same edit.
  const draftBeforeEdit = structuredClone(api.get())
  els.aboutRole1.onclick()
  els.roleIcon.onclick()
  pickShield()
  els.cancelRole.onclick()
  assert.deepEqual(api.get(),draftBeforeEdit)
  els.aboutRole1.onclick()
  els.roleIcon.onclick()
  pickShield()
  submitRole({name:fields.roleName, description:fields.roleDescription,
    instructions:fields.roleInstructions, model:fields.roleModel, effort:fields.roleEffort})
  assert.deepEqual(api.get().roles[1].badge,shield)
  els.aboutRole1.onclick()
  els.removeDraft.onclick()
  assert.deepEqual(api.get(),original)
  assertHeader(false,false)

  // A template supplies instructions and provenance without editing the source.
  els.aboutRole0.onclick()
  els.fromRole.onclick()
  els.roleIcon.onclick()
  pickRocket()
  assert.equal(els.roleInstructions.value,original.roles[0].instructions)
  assert.equal(els.roleDescription.value,original.roles[0].description)
  submitRole({name:'copied_explorer', instructions:els.roleInstructions.value,
    description:els.roleDescription.value})
  assert.deepEqual(api.get().roles[1].template,{profile:'',name:'code_explorer'})
  assert.deepEqual(api.get().roles[1].badge,rocket)
  assert.deepEqual(api.get().roles[0],original.roles[0])
  els.aboutRole1.onclick()
  els.removeDraft.onclick()
  assert.deepEqual(badgeMessages(),[])
  assert.deepEqual(api.get(),original)
  assertHeader(false,false)

  els.aboutRole0.onclick()
  els.changeIcon.onclick()
  pickShield(true)
  leaveGuide()
  assert.deepEqual(badgeMessages(),[])
  assert.deepEqual(api.get(),original)
  els.aboutRole0.onclick()
  els.changeIcon.onclick()
  pickShield()
  leaveGuide()
  const source = 'agents/code_explorer.toml'
  assert.deepEqual(badgeMessages(),[{action:'roleBadge',source,...shield}])
  assert.deepEqual(api.get(),original)
  assert.equal(els.save.hidden,true)
  els.aboutRole0.onclick()
  els.changeIcon.onclick()
  els.resetBadge.onclick()
  if (els.badgePicker.open) els.applyBadge.onclick()
  leaveGuide()
  assert.equal(badgeMessages().length,2)
  assert.equal(badgeMessages()[1].source,source)
  assert.notDeepEqual(badgeMessages()[1],badgeMessages()[0])
  assert.deepEqual(api.get(),original)
  assert.equal(els.save.hidden,true)
  assert.deepEqual(messages.slice(start).filter(m => !['dirty','roleBadge'].includes(m.action)),[])
  messages.length = start
}

els.aboutRole0.onclick()
assert.match(els.modal.text,/agents\/code_explorer.toml/)
assert.match(els.modal.text,/Cite the actual callers\./)
els.fromRole.onclick()
assert.equal(els.roleInstructions.value,'Cite the actual callers.')
assert.equal(els.roleDescription.value,'Trace dependencies.')
els.cancelRole.onclick()
assertHeader(false,false)
els.newSpecialist.onclick()
assert.match(els.modal.text,/Available in all profiles/)
for (const values of [{name:'worker'},{name:'CODE_EXPLORER'},{name:'a.b'},{instructions:' '},{description:''},
                      {model:'gpt-0.2-sol',effort:'max'}]) {
  submitRole(values)
  assert.equal(els.modal.open,true)
  assert.equal(els.roleError.hidden,false)
  assert.equal(api.get().roles.length,1)
}
submitRole()
assertHeader(true,false)
assert.equal(api.get().roles[1].new,true)
els.aboutRole1.onclick()
assert.match(els.modal.text,/Edit specialist draft/)
submitRole({name:'changed_name'})
assert.equal(api.get().roles[1].name,'changed_name')
els.aboutRole1.onclick()
els.removeDraft.onclick()
assertHeader(false,false)
els.plus.onclick()
assertHeader(true,false)
const draft = structuredClone(api.get())
const beforeGuide = messages.length
els.aboutRole0.onclick()
assert.equal(els.modal.open,true)
assert.match(els.modal.text,/Trace dependencies\./)
assert.match(els.modal.text,/Use code_explorer to trace/)
assert.match(els.modal.text,/How to use it/)
assert.equal(messages.length,beforeGuide)
els.copyPrompt.onclick()
const copied = messages.at(-1)
assert.equal(copied.action,'copy')
assert.equal(copied.text,els.modal.text.match(/id="examplePrompt">([^<]+)</)[1])
assert.match(els.copyPrompt.text,/Copied/)
els.closeGuide.onclick()
assert.equal(els.modal.open,false)
assert.equal(messages.length,beforeGuide+1)
assert.deepEqual(api.get(),draft)
assert.equal(els.save.hidden,false)
els.aboutRole0.onclick()
assert.match(els.modal.text,/Copy prompt/)
els.closeGuide.onclick()
assert.equal(els.settingsNav,undefined)
assert.match(els.app.text,/Tool catalog/)
assert.doesNotMatch(els.app.text,/id="(?:skill|mcp|plugin)Scope"|Back to Global defaults/)
assert.match(els.app.text,/id="agentsTab".*?id="skillsTab".*?id="mcpsTab".*?id="pluginsTab"/s)
const idx = data.profiles.findIndex(p=>p.name==='everyday')
const path = '/example/Test User/研发 & test/<abc>/SKILL.md'
const baseSkill = {name:'release', title:'Review <A>', short:'Short & useful', description:'Full <script>details</script>',
                   enabled:true, category:'personal', plugin:'', path}
const skills = [
  baseSkill,
  {...baseSkill, category:'plugins', title:'Plugin', name:'notion:draft', plugin:'notion', pluginMarketplace:'garden', path:'/private/hidden/plugin/SKILL.md'},
  {...baseSkill, category:'builtin', title:'Built-in helper', name:'helper', enabled:false, path:'/private/hidden/system/SKILL.md'}
]
const listed = skills.map((s,i) => ({...s,key:'key'+i,groupKey:'preference'+i,editable:true,included:i===1}))
const modulePath = '/example/Test User/Demo "<Tools>"/entry.mjs'
const pluginFile = '/example/Test User/.codex/plugins/cache/tools/1/.mcp.json'
const settingsFile = '/example/Test User/.codex/config.toml'
const servers = [
  {name:'local_demo',key:'direct',category:'personal',transport:'stdio',enabled:true,editable:true,
    description:'Runs <script> for testing & comparison.',endpoint:'',
    locations:[{label:'Launch script',path:modulePath},{label:'Codex settings',path:settingsFile}]},
  {name:'calendar',key:'plugin',category:'plugins',transport:'streamable_http',
    description:'Checks upcoming events.',endpoint:'https://127.0.0.1:1999',
    locations:[{label:'Plugin definition',path:pluginFile},{label:'Codex settings',path:settingsFile}],
    plugin:'tools',pluginMarketplace:'orchard',included:true,enabled:false,editable:true},
  {name:'<managed>',key:'locked',category:'other',transport:'stdio',enabled:false,editable:false}
]
const groupNames = {personal:'Personal',plugins:'Plugins',builtin:'Built-in',other:'Other',
                    custom:'Custom',installed:'Installed'}
function noGroupChange(kind,to) {
  const start = messages.length
  const button = els[kind+'Group'+to]
  assert(button)
  button.onclick?.()
  assert(!els.groupConfirm.open)
  assert(!els.modal.open)
  assert.equal(els.catalogEdit['aria-pressed'],'true')
  assert.equal(messages.length,start)
}
function checkCatalogPill(tone, label) {
  const pill = '<span class="catalog-pill tone-'+tone+'">'+label+'</span>'
  const selected = els.catalogList.text.split('aria-pressed="true"')[1].split('</button>')[0]
  assert(selected.includes(pill), selected)
  assert(els.catalogDetails.text.includes(pill), els.catalogDetails.text)
}
function regroup(kind,item,from,to,decision='move') {
  const start = messages.length
  const list = els[kind+'Results'].text
  const counts = els[kind+'Filters'].text
  const button = kind+'Group'+to
  els[button].onclick()
  assert.equal(els.groupConfirm.open,true)
  assert(!els.modal.open)
  const confirm = els.groupConfirm.text
  const name = (item.title || item.name).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
  assert(confirm.includes(name),confirm)
  assert(confirm.includes(groupNames[from]) && confirm.includes(groupNames[to]),confirm)
  assert.match(confirm,/Move/)
  assert(els.groupTitle && els.groupCancel && els.groupMove)
  assert.equal(messages.length,start)
  assert.equal(els[kind+'Results'].text,list)
  assert.equal(els[kind+'Filters'].text,counts)
  if (decision === 'cancel') els.groupCancel.onclick()
  else if (decision === 'escape') {
    let stopped = false, prevented = false
    els.groupConfirm.onkeydown({key:'Escape',preventDefault(){prevented=true},stopPropagation(){stopped=true}})
    assert(stopped && prevented)
  } else els.groupMove.onclick()
  assert.equal(els.groupConfirm.open,false)
  assert(!els.modal.open)
  assert.equal(els.catalogEdit['aria-pressed'],'true')
  if (decision !== 'move') {
    assert.equal(messages.length,start)
    assert.equal(els[kind+'Results'].text,list)
    assert.equal(els[kind+'Filters'].text,counts)
    return
  }
  assert.deepEqual(messages.slice(start),[{action:kind+'Group',key:item.key,group:to}])
  assert.equal(els[button]['aria-pressed'],'true')
  assert.equal(els[kind+'Group'+from]['aria-pressed'],'false')
  assert.match(els[kind+'Status'].textContent,new RegExp('Moved to '+groupNames[to],'i'))
}
const plugins = [
  {name:'notion',title:'Notes & <docs>',key:'p1',marketplace:'garden',category:'marketplace',
    version:'1.2',description:'Write <notes>',developer:'Example',enabled:true,editable:true,
    skills:['notion:draft'],servers:['<notes_server>']},
  {name:'notion',title:'Notes',key:'p2',marketplace:'other',category:'marketplace',enabled:false,editable:true},
  {name:'reader',title:'Reader',key:'p3',marketplace:'openai-bundled',category:'included',
    included:true,enabled:true,editable:false}
]

const completedReads = new Set()
function readRequest(action,kind) {
  const request = messages.findLast(m=>m.action===action && m.kind===kind)
  assert.equal(typeof request?.id,'number','Expected '+action+' '+(kind || '')+' request')
  assert(!completedReads.has(request.id),'Duplicate reply for '+action+' request '+request.id)
  return request
}
function replyTo(request,payload) {
  completedReads.add(request.id)
  api.receiveInventory(request.id,structuredClone(payload))
}
function inventory(kind,items,scope,extra={}) {
  const request = readRequest(kind)
  assert.equal(request.scope,scope)
  replyTo(request,{[kind]:items,...extra})
}
function search(id,value) {
  els[id].value=value
  els[id].oninput({target:els[id]})
}
function filtered(id,value) {
  els[id].value=value
  els[id].onchange({target:els[id]})
}
function checkSwitch(id,index,on,locked=false) {
  assert.doesNotMatch(els[id+'Results'].text,/id="(?:skill|mcp|plugin)More\d+"|More actions|•••|id="mcpOnly/)
  const control=els[id+'Results'].text.match(new RegExp('id="'+id+'Switch'+index+'"[^>]*'))?.[0]
  assert(control,'Missing '+id+' switch '+index)
  assert(control.includes('aria-checked="'+on+'"'),control)
  assert.equal(/\bdisabled\b/.test(control),locked,control)
}
function checkDirty(value) {
  assert.deepEqual(messages.findLast(m=>m.action==='dirty'),{action:'dirty',value})
  assert.equal(els.draftMark.hidden,!value)
}

// Errors and delayed discovery must not wipe the agent draft or redirect the page.
els.skillsTab.onclick()
assert.equal(els.skills.hidden,false)
assert.equal(els.refreshSkills.disabled,true)
assert.equal(els.app.inert,false)
replyTo(readRequest('skills'),{error:'CLI unavailable'})
assert.match(els.skillWarning.textContent,/CLI unavailable/)
els.refreshSkills.onclick()
inventory('skills',listed,'',{issues:1})
assert.match(els.skillWarning.textContent,/incomplete/)
checkSwitch('skill',0,true,true)
els.skillSwitch0.onclick()
assert.equal(els.toolReview.hidden,true)
els.refreshSkills.onclick()
api.showSettings()
inventory('skills',[],'')
assert.equal(els.editor.hidden,true)
assert.equal(els.settings.hidden,false)
assert.equal(els.clearUndo.disabled,true)
assert.match(els.undoStatus.textContent,/No undo copy/)
assert.equal(els.skillsNav['aria-current'],'false')
assert.equal(els.currentNav['aria-current'],'false')
assert.equal(attr.theme.length,3)
group('theme','light')
assert.deepEqual(messages.at(-1),{action:'theme', value:'light'})
assert.equal(current(),'light')
media.matches=true
media.change()
assert.equal(current(),'light')
group('theme','system')
assert.equal(current(),'dark')
media.matches=false
media.change()
assert.equal(current(),'light')
group('theme','dark')
assert.equal(current(),'dark')
assert.equal(attr.theme.filter(b=>b['aria-pressed']==='true').length,1)
els.currentNav.onclick()
assert.equal(els.editor.hidden,false)

assert.match(els.skillResults.text,/no installed skills/i)
assert.deepEqual(api.get(),draft)

// Group changes are local preferences. Git authorship can suggest a move
// while browsing, and the full group picker appears only in Edit groups.
function acceptCustomSuggestion(kind,item,source) {
  const start = messages.length
  const pill = /catalog-pill tone-orange">Custom</
  const row = () => els.catalogList.text.split('id="catalogItem0"')[1].split('</button>')[0]
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.match(els.catalogDetails.text,/Git author/)
  assert.match(els.catalogDetails.text,/Alex &lt;Dev&gt; &amp; Co/)
  assert.doesNotMatch(els.catalogDetails.text,/<Dev>/)
  assert.match(els.catalogDetails.text,/Suggested group/)
  assert.match(row(),source)
  els.suggestCustom.onclick()
  assert.equal(els.groupConfirm.open,true)
  assert.match(els.groupConfirm.text,/Move to Custom/)
  els.groupCancel.onclick()
  assert.match(row(),source)
  assert.equal(messages.length,start)
  els.suggestCustom.onclick()
  els.groupMove.onclick()
  assert.deepEqual(messages.slice(start),[{action:kind+'Group',key:item.key,group:'custom'}])
  assert.match(row(),pill)
  assert.doesNotMatch(row(),source)
  assert.doesNotMatch(els.catalogDetails.text,source)
  assert.match(els.catalogDetails.text,/<dt>Original source<\/dt><dd>(Personal|Direct setup)<\/dd>/)
  checkCatalogPill('orange','Custom')
  assert(!els.suggestCustom)
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.deepEqual(api.get(),draft)
}
function editCatalogGroup(info) {
  info?.onclick()
  assert.equal(els.catalog.hidden,false)
  assert.doesNotMatch(els.catalogDetails.text,/group-choice/)
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.equal(els.catalogEdit.textContent,'Edit groups')
  els.catalogEdit.onclick()
  assert(!els.modal.open)
  assert.equal(els.catalogEdit['aria-pressed'],'true')
  assert.equal(els.catalogEdit.textContent,'Done')
  assert.match(els.catalogDetails.text,/group-choice/)
  assert.doesNotMatch(els.catalogDetails.text,/<button[^>]*class="tone-/)
  assert.doesNotMatch(els.catalogDetails.text,/role="switch"|Use global|Save tools|Discard|Only this server/)
}
function returnFromGroup() {
  els.currentNav.onclick()
  assert.equal(els.editor.hidden,false)
}
const logo = 'data:image/png;base64,AQ==', darkLogo = 'data:image/svg+xml;base64,Ag=='
{
  const authored = {gitAuthor:'Alex <Dev> & Co',suggestCustom:true}
  const catalogItems = {
    skills:[{...listed[0],...authored},listed[1],{...listed[2],groupKey:''},
      {...listed[1],key:'disabled',groupKey:'other',name:'notion:other',pluginMarketplace:'other',
        title:'Unavailable in this profile',disabledByPlugin:true,enabled:false,editable:false},
      {...listed[0],key:'foreign',groupKey:'foreign',name:'shared',title:'Shared',
        path:'/example/shared/SKILL.md',skillAuthor:'Someone Else <team>'}],
    mcps:[{...servers[0],...authored},...servers.slice(1),
      {...servers[1],key:'notes',plugin:'notion',pluginMarketplace:'garden',name:'<notes_server>'},
      {...servers[0],key:'profile',groupKey:'direct',profile:'everyday',locations:[
        {label:'Profile settings',path:'/example/everyday.config.toml'}]},
      {...servers[0],key:'foreign',name:'another_demo',gitAuthor:'Someone Else'}],
    plugins:[{...plugins[0],icon:logo,iconDark:darkLogo},
      {...plugins[1],icon:'https://example.invalid/ignored.png',iconDark:'data:image/png;base64,broken'},plugins[2]]
  }
  const beforeLoad = messages.length
  els.skillsNav.onclick()
  for (const kind of ['skills','mcps','plugins']) {
    const request = readRequest('catalog',kind)
    assert(!request.scope)
    const rows = catalogItems[kind].map(({enabled,editable,disabledByPlugin,...fields})=>fields)
    replyTo(request,{[kind]:rows})
    if (kind === 'skills') assert.deepEqual(els.catalogItem1.images,[])
  }
  assert.deepEqual(els.catalogItem1.images,[logo,darkLogo])
  assert.deepEqual(els.catalogItem3.images,[]) // Same plugin name, different marketplace.
  assert.deepEqual(els.catalogDetails.images,[]) // Personal skill.
  assert(!messages.slice(beforeLoad).some(m=>['skillGroup','mcpGroup','preview','save'].includes(m.action)))
  assert.match(els.catalogList.text,/catalog-pill tone-teal">Personal</)
  assert.match(els.catalogList.text,/catalog-pill tone-violet">notion@garden</)
  assert.match(els.catalogList.text,/catalog-pill tone-blue">Built-in</)
  assert.match(els.catalogDetails.text,/catalog-pill tone-teal">Personal</)
  acceptCustomSuggestion('skill',listed[0],/catalog-pill tone-teal">Personal</)
  search('catalogSearch','someone else')
  assert(els.catalogItem4 && !els.catalogItem0)
  search('catalogSearch','')
  els.catalogItem4.onclick()
  assert.match(els.catalogDetails.text,/Skill author.*Someone Else &lt;team&gt;.*Listed in SKILL.md/)
  assert.doesNotMatch(els.catalogDetails.text,/Git author|<team>/)
  assert(!els.suggestCustom)
  editCatalogGroup()
  els.catalogItem2.onclick()
  assert.match(els.catalogDetails.text,/id="skillGrouppersonal"[^>]*disabled/)
  noGroupChange('skill','personal')
  els.catalogEdit.onclick()
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.doesNotMatch(els.catalogDetails.text,/group-choice/)
  editCatalogGroup()
  els.mcpsNav.onclick()
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.doesNotMatch(els.catalogDetails.text,/group-choice/)
  assert.match(els.catalogList.text,/catalog-pill tone-slate">Other</)
  acceptCustomSuggestion('mcp',servers[0],/catalog-pill tone-teal">Direct setup</)
  els.catalogItem5.onclick()
  assert.match(els.catalogDetails.text,/Someone Else/)
  assert(!els.suggestCustom)
  els.catalogItem4.onclick()
  assert.match(els.catalogList.text,/catalog-pill tone-orange">Custom · Everyday</)
  checkCatalogPill('orange','Custom · Everyday')
  assert.match(els.catalogDetails.text,/<dt>Original source<\/dt><dd>Direct setup<\/dd>/)
  editCatalogGroup()
  assert.match(els.catalogDetails.text,/id="mcpGroupcustom" aria-pressed="true"/)
  noGroupChange('mcp','custom')
  els.currentNav.onclick()
}
els.refreshSkills.onclick()
inventory('skills',listed,'',{skillGroups:{key0:'custom'}})
els.skillFilter.onclick()
assert.equal(els.skillFilter['aria-expanded'],'true')
els.filtercustom.onclick()
assert(els.skillSwitch0 && !els.skillSwitch1 && !els.skillSwitch2)
editCatalogGroup(els.skillInfo0)
noGroupChange('skill','custom')
regroup('skill',listed[0],'custom','personal')
checkCatalogPill('teal','Personal')
assert.doesNotMatch(els.catalogDetails.text,/Original source|catalog-pill tone-orange/)
returnFromGroup()
els.filterpersonal.onclick()
search('skillSearch','Test USER')
editCatalogGroup(els.skillInfo0)
noGroupChange('skill','personal')
regroup('skill',listed[0],'personal','custom','cancel')
checkCatalogPill('teal','Personal')
regroup('skill',listed[0],'personal','custom')
checkCatalogPill('orange','Custom')
assert.doesNotMatch(els.catalogDetails.text,/catalog-pill tone-teal">Personal</)
regroup('skill',listed[0],'custom','personal')
checkCatalogPill('teal','Personal')
regroup('skill',listed[0],'personal','plugins','cancel')
regroup('skill',listed[0],'personal','plugins','escape')
regroup('skill',listed[0],'personal','plugins')
checkCatalogPill('violet','Plugins')
assert.match(els.catalogDetails.text,/<dt>Original source<\/dt><dd>Personal<\/dd>/)
noGroupChange('skill','plugins')
els.catalogEdit.onclick()
assert(!els.suggestCustom)
returnFromGroup()
assert.equal(els.skillSearch.value,'Test USER')
assert.doesNotMatch(els.skillResults.text,/Review &lt;A&gt;/)
els.filterplugins.onclick()
assert.match(els.skillResults.text,/Review &lt;A&gt;/)
assert.doesNotMatch(els.skillResults.text,/SKILL.md|Built-in helper|notion:draft/)
els.refreshSkills.onclick()
inventory('skills',[listed[1],listed[0],listed[2]],'',{skillGroups:{key0:'plugins'}})
editCatalogGroup(els.skillInfo1)
noGroupChange('skill','plugins')
regroup('skill',listed[0],'plugins','personal')
returnFromGroup()
search('skillSearch','')
els.filterall.onclick()
els.refreshSkills.onclick()
replyTo(readRequest('skills'),{error:'Timed out'})
assert.match(els.skillWarning.textContent,/previous list/)
checkSwitch('skill',0,true,true)
els.refreshSkills.onclick()
inventory('skills',listed,'')
els.skillSwitch1.onclick()
editCatalogGroup(els.skillInfo1)
regroup('skill',listed[1],'plugins','personal')
returnFromGroup()
els.filterpersonal.onclick()
assert.match(els.skillResults.text,/notion/)
assert.doesNotMatch(els.skillResults.text,/private\/hidden|copySkill|revealSkill/)
checkSwitch('skill',1,false)
editCatalogGroup(els.skillInfo1)
regroup('skill',listed[1],'personal','other')
returnFromGroup()
els.filterother.onclick()
editCatalogGroup(els.skillInfo1)
regroup('skill',listed[1],'other','plugins')
returnFromGroup()
assert(!els.filterother)
els.filterall.onclick()
assert.match(els.skillCount.textContent,/1 of 3/)
els.reload.onclick()
assert.match(els.modal.text,/discards unsaved edits across all pages/)
els.cancel.onclick()
checkDirty(true)

els.mcpsTab.onclick()
assert.equal(els.skills.hidden,true)
assert.equal(els.mcps.hidden,false)
inventory('mcps',servers,'',{customKeys:['direct']})
assert(!els.mcpOnly || els.mcpOnly.hidden)
els.mcpFilter.onclick()
assert.equal(els.mcpOptions.hidden,false)
assert.doesNotMatch(els.mcpResults.text,/entry.mjs|<script>|config\.toml/)
checkSwitch('mcp',2,false,true)
els.mcpSwitch2.onclick()
assert.equal(els.mcpsPending.hidden,true)
els.mcpFiltercustom.onclick()
assert(els.mcpSwitch0 && !els.mcpSwitch1)
filtered('mcpSource','personal')
search('mcpSearch','ENTRY.mjs')
assert(els.mcpSwitch0 && !els.mcpSwitch1)
els.mcpFilterinstalled.onclick()
assert(!els.mcpSwitch0 && !els.mcpSwitch1)
filtered('mcpSource','all')
for (const query of ['.mcp.json','events',':1999']) {
  search('mcpSearch',query)
  assert(els.mcpSwitch1 && !els.mcpSwitch0)
}
search('mcpSearch','')
filtered('mcpSource','plugins')
els.mcpSwitch1.onclick()
editCatalogGroup(els.mcpInfo1)
noGroupChange('mcp','installed')
regroup('mcp',servers[1],'installed','custom','cancel')
regroup('mcp',servers[1],'installed','custom','escape')
regroup('mcp',servers[1],'installed','custom')
checkCatalogPill('orange','Custom')
returnFromGroup()
assert(!els.mcpSwitch1)
els.mcpFiltercustom.onclick()
checkSwitch('mcp',1,true)
filtered('mcpSource','all')
els.mcpFilterall.onclick()
assert.match(els.mcpCount.textContent,/2 of 3/)
assert.deepEqual(api.get(),draft)

// Read-only catalog data is independent of staged switches and local groups.
{
  const start = messages.length
  const readOnly = () => {
    assert.equal(els.catalog.hidden,false)
    assert.equal(els.editor.hidden,true)
    assert.equal(els.currentNav['aria-current'],'false')
    assert.equal(els.draftMark.hidden,false)
    assert.doesNotMatch(els.catalogList.text+els.catalogDetails.text,/role-badge tone-(?!slate\b)/)
    assert.doesNotMatch(els.catalogList.text+els.catalogDetails.text,
      /role="switch"|Use global|Save tools|Review tools|Discard|Only this server|id="(?:skill|mcp)Group|<script>|<notes>/)
  }
  els.skillsTab.onclick()
  els.filterpersonal.onclick()
  search('skillSearch','release')
  els.skills.scrollTop=140
  els.editor.onfocusin({target:els.skillInfo0})
  els.skillInfo0.onclick()
  assert.equal(els.skillsNav['aria-current'],'page')
  readOnly()
  assert.match(els.catalogDetails.text,/Full &lt;script&gt;details/)
  assert.match(els.catalogDetails.text,/&lt;abc&gt;.*SKILL.md/)
  els.copySkill0.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:path})
  els.revealSkill0.onclick()
  assert.deepEqual(messages.at(-1),{action:'revealSkill',key:'key0',path})
  filtered('catalogFilter','plugins')
  assert(els.catalogItem1 && els.catalogItem3 && !els.catalogItem0)
  filtered('catalogFilter','')
  search('catalogSearch','unavailable')
  assert.match(els.catalogList.text,/Unavailable in this profile/)
  assert.doesNotMatch(els.catalogList.text,/Review &lt;A&gt;/)
  search('catalogSearch','')
  els.catalogItem0.onkeydown({key:'ArrowDown',preventDefault(){}})
  assert.equal(document.activeElement,els.catalogItem1)
  assert.equal(els.catalogItem0.tabIndex,-1)
  assert.equal(els.catalogItem1.tabIndex,0)
  assert.deepEqual(els.catalogDetails.images,[logo,darkLogo])
  readOnly()
  for (const label of ['notion:draft','garden','Example','1.2','&lt;notes_server&gt;'])
    assert(els.catalogDetails.text.includes(label),label)
  assert.doesNotMatch(els.catalogDetails.text,/private\/hidden|Unavailable in this profile/)
  els.related0.onclick()
  assert.equal(els.mcpsNav['aria-current'],'page')
  assert.match(els.catalogDetails.text,/&lt;notes_server&gt;/)
  assert.deepEqual(els.catalogItem3.images,[logo,darkLogo])
  assert.deepEqual(els.catalogDetails.images,[logo,darkLogo])
  assert.match(els.catalogDetails.text,/garden/)
  els.catalogParent.onclick()
  assert.equal(els.pluginsNav['aria-current'],'page')
  readOnly()
  assert.equal(els.catalogEdit.hidden,true)
  assert.deepEqual(els.catalogItem0.images,[logo,darkLogo])
  assert.deepEqual(els.catalogDetails.images,[logo,darkLogo])
  assert.match(els.catalogList.text,/catalog-pill tone-blue">Included with Codex</)
  assert.match(els.catalogDetails.text,/catalog-pill tone-violet">garden</)
  assert.match(els.catalogDetails.text,/Write &lt;notes&gt;/)
  assert.match(els.catalogDetails.text,/garden/)
  assert.doesNotMatch(els.catalogDetails.text,/Unavailable in this profile/)
  els.related0.onclick()
  assert.equal(els.skillsNav['aria-current'],'page')
  assert.match(els.catalogDetails.text,/notion:draft/)
  els.pluginsNav.onclick()
  filtered('catalogFilter','other')
  assert(els.catalogItem1 && !els.catalogItem0)
  els.catalogItem1.onclick()
  assert.match(els.catalogDetails.text,/other/)
  assert.doesNotMatch(els.catalogDetails.text,/garden|Example|&lt;notes_server&gt;/)
  assert.deepEqual(els.catalogDetails.images,[])
  assert.match(els.catalogDetails.text,/Unavailable in this profile/)
  els.mcpsNav.onclick()
  els.catalogItem0.onclick()
  readOnly()
  assert.deepEqual(els.catalogDetails.images,[]) // Direct MCP.
  assert.match(els.catalogDetails.text,/Launch script/)
  assert.match(els.catalogDetails.text,/&quot;&lt;Tools&gt;&quot;/)
  assert.match(els.catalogDetails.text,/config\.toml/)
  els.copyMcpDetail0.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:modulePath})
  els.revealMcpDetail0.onclick()
  assert.deepEqual(messages.at(-1),{action:'revealMcp',key:'direct',path:modulePath})
  els.catalogItem1.onclick()
  assert.match(els.catalogDetails.text,/Local HTTP/)
  assert.match(els.catalogDetails.text,/Plugin definition/)
  assert(!els.revealMcpDetail0)
  els.copyMcpDetail0.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:servers[1].endpoint})
  els.revealMcpDetail1.onclick()
  assert.deepEqual(messages.at(-1),{action:'revealMcp',key:'plugin',path:pluginFile})
  els.catalogItem4.onclick()
  assert.match(els.catalogDetails.text,/everyday\.config\.toml/)
  assert.doesNotMatch(els.catalogDetails.text,/Launch script/)
  els.catalogRefresh.onclick()
  const late = readRequest('catalog','skills')
  replyTo(readRequest('catalog','mcps'),{mcps:servers,issues:1})
  assert.match(els.catalogWarning.textContent,/incomplete/)
  replyTo(readRequest('catalog','plugins'),{error:'Manifest unavailable'})
  els.pluginsNav.onclick()
  assert.match(els.catalogWarning.textContent,/Manifest unavailable/)
  window.keydown({key:'Escape'})
  replyTo(late,{skills:[]})
  assert.equal(els.editor.hidden,false)
  assert.equal(els.skills.hidden,false)
  assert.equal(document.activeElement,els.skillInfo0)
  assert.equal(els.skills.scrollTop,140)
  assert.equal(els.skillSearch.value,'release')
  assert(els.skillSwitch0 && !els.skillSwitch1)
  assert(!messages.slice(start).some(m=>['save','preview','undo','skillGroup','mcpGroup'].includes(m.action)))
  assert.deepEqual(api.get(),draft)
  search('skillSearch','')
  els.filterall.onclick()
  checkSwitch('skill',1,false)
}

// Discard applies to all three lists without touching the pending agent edit.
els.pluginsTab.onclick()
replyTo(readRequest('plugins'),{error:'Unavailable'})
assert.match(els.pluginWarning.textContent,/Unavailable/)
els.refreshPlugins.onclick()
inventory('plugins',[],'')
assert.match(els.pluginResults.text,/no installed plugins/i)
els.refreshPlugins.onclick()
inventory('plugins',plugins,'',{issues:1})
checkSwitch('plugin',0,true,true)
els.refreshPlugins.onclick()
inventory('plugins',plugins,'')
els.pluginFilter.onclick()
assert.equal(els.pluginOptions.hidden,false)
assert.match(els.pluginResults.text,/Notes &amp; &lt;docs&gt;/)
assert.match(els.pluginResults.text,/notion@garden/)
assert.match(els.pluginResults.text,/notion@other/)
els.pluginFilterincluded.onclick()
assert(!els.pluginSwitch0)
checkSwitch('plugin',2,true,true)
els.pluginFilterall.onclick()
filtered('pluginSource','disabled')
assert(!els.pluginSwitch0 && els.pluginSwitch1 && !els.pluginSwitch2)
filtered('pluginSource','all')
search('pluginSearch','notes_SERVER')
assert(els.pluginSwitch0 && !els.pluginSwitch1)
search('pluginSearch','')
els.pluginSwitch0.onclick()
assert.equal(els.toolReview.textContent,'Review tools (3)')
for (const [from,key,to] of [['plugins','ArrowRight','agents'],['agents','ArrowLeft','plugins'],
                            ['plugins','Home','agents'],['agents','End','plugins']]) {
  let prevented = false
  els[from+'Tab'].onkeydown({key,preventDefault(){prevented=true}})
  assert(prevented)
  assert.equal(document.activeElement,els[to+'Tab'])
  assert.equal(els[to+'Tab'].tabIndex,0)
  assert.equal(els[from+'Tab'].tabIndex,-1)
  assert.equal(els[to+'Tab']['aria-selected'],'true')
  assert.equal(els[to].hidden,false)
}
els.toolDiscard.onclick()
assert.equal(els.toolReview.hidden,true)
assert.deepEqual(api.get(),draft)
checkDirty(true)
els.agentsTab.onclick()
els.reset.onclick()
assertHeader(false,false)

// A response for a named profile cannot replace a newer Global defaults list.
{
  attr.index[idx].onclick()
  els.mcpsTab.onclick()
  const old = readRequest('mcps')
  assert.equal(old.scope,'everyday')
  attr.index[0].onclick()
  assert.equal(els.mcps.hidden,false)
  inventory('mcps',servers,'')
  replyTo(old,{mcps:[{...servers[0],enabled:false}]})
  assert.equal(api.get().name,'')
  checkSwitch('mcp',0,true)
  checkSwitch('mcp',1,false)
  els.mcpSwitch0.onclick()
  checkDirty(true)
  attr.index[idx].onclick()
  els.stay.onclick()
  assert.equal(api.get().name,'')
  checkSwitch('mcp',0,false)
  attr.index[idx].onclick()
  els.reviewTools.onclick()
  assert.deepEqual(messages.at(-1),{action:'preview',scope:'',revision:data.revision,
    tools:{mcps:[{key:'direct',enabled:false}]}})
  api.receive({files:['config.toml']})
  els.cancel.onclick()
  els.toolReview.onclick()
  api.receive({files:['config.toml']})
  els.go.onclick()
  api.receive({...data,undo:true,revision:'saved-global'})
  assert.equal(api.get().name,'')
  checkDirty(false)
  const afterSave = readRequest('mcps')
  els.undo.onclick()
  els.go.onclick()
  assert.deepEqual(messages.at(-1),{action:'undo',revision:'saved-global'})
  api.receive(data)
  inventory('mcps',servers,'')
  replyTo(afterSave,{mcps:[{...servers[0],enabled:false}]})
  checkSwitch('mcp',0,true)
  els.agentsTab.onclick()
}

function blockedOnlyServer(reason) {
  assert.equal(els.mcpOnly.disabled,true)
  assert.match(els.mcpOnly.title,reason)
  els.mcpOnly.onclick()
  assert(!els.modal.open)
}

// A profile-only server can't inherit a global flag. A managed live server
// prevents "Only this server", even if the user has filtered it out.
{
  attr.index[idx].onclick()
  els.mcpsTab.onclick()
  const local = {...servers[0],catalogKey:'here',globalEnabled:null,locations:[{label:'Profile settings',path:'/example/everyday.config.toml'}]}
  inventory('mcps',[local,{...servers[2],enabled:true}],'everyday')
  // A same-named server in another profile has the same editor key. Its
  // catalog entry has a distinct key and must not be selected accidentally.
  els.mcpInfo0.onclick()
  replyTo(readRequest('catalog','mcps'),{mcps:[
    {...local,key:'other',groupKey:'direct',profile:'other',locations:[]},
    {...local,key:'here',groupKey:'direct',profile:'everyday'}]})
  assert.match(els.catalogDetails.text,/everyday\.config\.toml/)
  editCatalogGroup()
  regroup('mcp',{...local,key:'here'},'installed','custom')
  checkCatalogPill('orange','Custom · Everyday')
  els.mcpGroupcustom.focus()
  replyTo(readRequest('catalog','plugins'),{plugins:[]})
  replyTo(readRequest('catalog','skills'),{skills:[]})
  assert.equal(document.activeElement,els.mcpGroupcustom)
  assert.match(els.mcpStatus.textContent,/Moved to Custom/)
  checkCatalogPill('orange','Custom · Everyday')
  returnFromGroup()
  els.mcpFiltercustom.onclick()
  assert(els.mcpSwitch0 && !els.mcpSwitch1)
  els.mcpFilterall.onclick()
  editCatalogGroup(els.mcpInfo0)
  els.catalogRefresh.onclick()
  replyTo(readRequest('catalog','mcps'),{mcps:[servers[0],servers[2]],issues:1})
  assert.equal(els.catalogEdit['aria-pressed'],'false')
  assert.doesNotMatch(els.catalogDetails.text,/group-choice/)
  els.currentNav.onclick()
  els.mcpInfo0.onclick()
  assert.match(els.catalogDetails.text,/unavailable/)
  assert.doesNotMatch(els.catalogDetails.text,/config\.toml|Launch script/)
  els.catalogItem0.onclick()
  assert.match(els.catalogDetails.text,/Launch script/)
  els.catalogItem1.onclick()
  editCatalogGroup()
  assert.match(els.catalogDetails.text,/id="mcpGroupcustom"[^>]*disabled/)
  noGroupChange('mcp','custom')
  els.currentNav.onclick()
  replyTo(readRequest('catalog','plugins'),{plugins:[]})
  replyTo(readRequest('catalog','skills'),{skills:[]})
  search('mcpSearch','local_demo')
  els.mcpSwitch0.onclick()
  assert(!els.mcpInherit0)
  els.new.onclick()
  assert.match(els.modal.text,/discard.*tool edits/i)
  els.cancel.onclick()
  checkDirty(true)
  blockedOnlyServer(/managed server is enabled/)
  search('mcpSearch','')
  els.refreshMCPs.onclick()
  inventory('mcps',[],'everyday')
  assert.match(els.mcpWarning.textContent,/unavailable/)
  assert.equal(els.toolReview.textContent,'Review tools (1)')
  els.toolReview.onclick()
  api.receive({error:'Tool no longer available.'})
  assert.match(els.modal.text,/Tool no longer available/)
  assert.match(els.modal.text,/local_demo/)
  assert.doesNotMatch(els.modal.text,/Save tools/)
  els.revertTool0.onclick()
  checkDirty(false)
  els.agentsTab.onclick()
  els.plus.onclick()
  attr.index[0].onclick()
  assert(els.reviewAgents && els.discardAgents && !els.reviewTools)
  els.reviewAgents.onclick()
  api.receive(call(messages.at(-1)))
  els.cancel.onclick()
  assert.equal(api.get().name,'everyday')
  checkDirty(true)
  attr.index[0].onclick()
  els.discardAgents.onclick()
  assert.equal(api.get().name,'')
  checkDirty(false)
}

// A plugin with unavailable metadata can introduce servers that aren't listed yet.
{
  attr.index[idx].onclick()
  els.pluginsTab.onclick()
  inventory('plugins',plugins,'everyday')
  els.pluginSwitch1.onclick()
  els.mcpsTab.onclick()
  inventory('mcps',[servers[0]],'everyday')
  blockedOnlyServer(/plugin change first/)
  els.toolDiscard.onclick()
  assert.equal(els.mcpOnly.disabled,false)
  els.mcpOnly.onclick()
  assert(els.onlyServer)
  els.cancel.onclick()
  checkDirty(false)
  els.refreshMCPs.onclick()
  blockedOnlyServer(/refresh/i)
  inventory('mcps',servers,'everyday',{issues:1})
  blockedOnlyServer(/refresh/i)
  els.refreshMCPs.onclick()
  inventory('mcps',servers,'everyday')
  search('mcpSearch','calendar')
  assert(!els.mcpSwitch0 && els.mcpSwitch1)
  assert.equal(els.app.text.match(/id="mcpOnly"/g).length,1)
  els.mcpOnly.onclick()
  assert.match(els.modal.text,/value="1"[^>]*>[^<]*calendar/i)
  assert.doesNotMatch(els.modal.text,/&lt;managed&gt;/)
  els.onlyServer.value='1'
  els.go.onclick()
  checkDirty(true)
  search('mcpSearch','')
  checkSwitch('mcp',0,false)
  checkSwitch('mcp',1,true)
  checkSwitch('mcp',2,false,true)
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{mcps:[{key:'direct',enabled:false},{key:'plugin',enabled:true}]})
  api.receive({files:['everyday.config.toml']})
  els.cancel.onclick()
  els.toolDiscard.onclick()
  els.skillsTab.onclick()
  inventory('skills',[listed[0],{...listed[0],key:'alternate',path:'/alternate/release/SKILL.md'}],'everyday')
  els.skillSwitch0.onclick()
  els.skillSwitch1.onclick()
  els.toolReview.onclick()
  api.receive({files:['everyday.config.toml']})
  assert.match(els.modal.text,/aria-label="Revert release · \/alternate\/release\/SKILL.md"/)
  assert.match(els.modal.text,/aria-label="Revert release · \/example\/Test User/)
  els.revertTool1.onclick()
  assert.deepEqual(messages.at(-1).tools.skills,[{key:'key0',enabled:false}])
  api.receive({files:['everyday.config.toml']})
  assert.doesNotMatch(els.modal.text,/alternate/)
  els.cancel.onclick()
  els.toolDiscard.onclick()
  els.agentsTab.onclick()
  attr.index[0].onclick()
}

// Drive both save orders through the real preview, transaction and Undo code.
// Only discovery is stubbed. The frontend never receives the private selectors.
{
  const config = join(home,'config.toml')
  const globalBytes = readFileSync(config)
  const focus = join(home,'focus.config.toml')
  const original = readFileSync(join(home,'everyday.config.toml'))
  const journal = join(home,'.profile-editor-undo.json')
  const skill = {...listed[0],name:'test_analysis',title:'Test analysis',globalEnabled:true}
  const github = {...servers[0],name:'github',title:'GitHub',enabled:false,globalEnabled:false}
  const sheets = {...plugins[0],name:'spreadsheets',title:'Spreadsheets',globalEnabled:true}
  const records = {
    skills:[{...skill,_path:skill.path}],mcps:[github],plugins:[{...sheets,_pluginId:'spreadsheets@garden'}]
  }
  const tools = {skills:[{key:skill.key,enabled:false}],mcps:[{key:github.key,enabled:true}],
    plugins:[{key:sheets.key,enabled:false}]}
  function toolsBackend(message,missingPlugin=false) {
    const source = [
      'import json, sys',
      'from pathlib import Path',
      'from unittest.mock import patch',
      'from backend.editor import request, EditorError',
      'message, records = json.load(sys.stdin)',
      'def discover(home, data, kind, scope, local):',
      '    return records[kind], 0',
      'with patch("backend.library_config.library_records", discover):',
      '    try: print(json.dumps(request(Path(sys.argv[1]), message)))',
      '    except EditorError as e: print(json.dumps({"error":str(e)}))'
    ].join('\n')
    return JSON.parse(execFileSync('python3',['-B','-c',source,home],{cwd:root,encoding:'utf8',
      input:JSON.stringify([message,missingPlugin ? {...records,plugins:[]} : records])}))
  }
  function stageTools() {
    for (const [kind,item,id] of [['mcps',github,'mcp'],['skills',skill,'skill'],['plugins',sheets,'plugin']]) {
      els[kind+'Tab'].onclick()
      inventory(kind,[item],'focus')
      els[id+'Switch0'].onclick()
      assert.equal(String(els[kind+'Pending'].textContent),'1')
    }
    search('pluginSearch','no matching tools')
    assert(!els.pluginSwitch0)
    assert.equal(els.toolReview.textContent,'Review tools (3)')
    checkDirty(true)
  }
  function reviewBatch(revision,expected=tools) {
    const message = messages.at(-1)
    assert.deepEqual(message,{action:'preview',revision,scope:'focus',tools:expected})
    const preview = toolsBackend(message)
    assert.deepEqual(preview,{files:['focus.config.toml'],removed:[]})
    api.receive(preview)
    assert.match(els.modal.text,/Focus/)
    assert.match(els.modal.text,/focus\.config\.toml/)
    assert.match(els.modal.text,/Revert/)
    assert.match(els.modal.text,/credentials.*unencrypted/)
    for (const label of ['On','Off','GitHub','Spreadsheets']) assert(els.modal.text.includes(label),label)
    if (expected.skills) assert.match(els.modal.text,/Test analysis/)
    else assert.doesNotMatch(els.modal.text,/Test analysis/)
    return message
  }
  function saveBatch(revision,fail=false) {
    const message = reviewBatch(revision)
    els.go.onclick()
    assert.deepEqual(messages.at(-1),{...message,action:'save'})
    const saved = toolsBackend(messages.at(-1),fail)
    if (fail) assert(saved.error)
    else assert(!saved.error,saved.error)
    api.receive(saved)
    assert.deepEqual(readFileSync(config),globalBytes)
    return saved
  }
  function confirmAgents(revision) {
    const message = messages.at(-1)
    assert.equal(message.revision,revision)
    assert.equal(message.action,'preview')
    assert.equal(message.profile.name,'focus')
    assert(!message.tools && !message.profile.tools)
    api.receive(call(message))
    els.go.onclick()
    assert.deepEqual(messages.at(-1),{...message,action:'save'})
  }
  function startFocus() {
    writeFileSync(focus,original)
    els.reload.onclick()
    const fresh = call(messages.at(-1))
    api.receive(fresh)
    attr.index[fresh.profiles.findIndex(p=>p.name==='focus')].onclick()
    assert.equal(api.get().name,'focus')
    els.plus.onclick()
    stageTools()
    return fresh.revision
  }
  const first = startFocus()
  const edited = structuredClone(api.get())
  assert.equal(String(els.agentsPending.textContent),'1')
  for (const kind of ['skills','mcps','plugins']) {
    assert.equal(String(els[kind+'Pending'].textContent),'1')
  }
  els.toolReview.onclick()
  reviewBatch(first)
  els.revertTool0.onclick()
  reviewBatch(first,{mcps:tools.mcps,plugins:tools.plugins})
  els.cancel.onclick()
  assert.equal(els.toolReview.textContent,'Review tools (2)')
  assert.deepEqual(api.get(),edited)
  assert.deepEqual(readFileSync(focus),original)
  search('pluginSearch','')
  els.skillsTab.onclick()
  checkSwitch('skill',0,true)
  els.skillSwitch0.onclick()
  els.mcpsTab.onclick()
  els.toolReview.onclick()
  const toolsFirst = saveBatch(first)
  const afterTools = readFileSync(focus,'utf8')
  assert.match(afterTools,/mcp_servers\.github/)
  assert.match(afterTools,/spreadsheets@garden/)
  assert.match(afterTools,/SKILL\.md/)
  assert.equal(els.toolReview.hidden,true)
  assert.deepEqual(api.get(),edited)
  checkDirty(true)
  els.agentsTab.onclick()
  els.save.onclick()
  confirmAgents(toolsFirst.revision)
  api.receive(call(messages.at(-1)))
  assertHeader(false,true)
  assert.match(readFileSync(focus,'utf8'),/spreadsheets@garden/)
  assert.equal(api.get().limit,edited.limit)
  els.undo.onclick()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(readFileSync(focus,'utf8'),afterTools)

  // A pending switch to the empty scope survives two successful reviews.
  // A cancelled or failed review must not redirect a later ordinary save.
  const second = startFocus()
  attr.index[0].onclick()
  for (const id of ['reviewAgents','discardAgents','reviewTools','discardTools','stay']) assert(els[id],id)
  els.stay.onclick()
  assert.deepEqual(api.get(),edited)
  attr.index[0].onclick()
  els.reviewAgents.onclick()
  api.receive(call(messages.at(-1)))
  els.cancel.onclick()
  assert.deepEqual(api.get(),edited)
  attr.index[0].onclick()
  els.reviewAgents.onclick()
  confirmAgents(second)
  api.receive({error:'Could not write agents.'})
  els.go.onclick()
  assert.deepEqual(api.get(),edited)
  assert.deepEqual(readFileSync(focus),original)
  attr.index[0].onclick()
  els.reviewAgents.onclick()
  confirmAgents(second)
  const agentsFirst = call(messages.at(-1))
  api.receive(agentsFirst)
  assert.equal(api.get().name,'focus')
  assert.equal(els.modal.open,true)
  assert(els.reviewTools && !els.reviewAgents)
  const agentBytes = readFileSync(focus)
  const previousUndo = readFileSync(journal)
  els.reviewTools.onclick()
  saveBatch(agentsFirst.revision,true)
  els.go.onclick()
  assert.equal(api.get().name,'focus')
  assert.deepEqual(readFileSync(focus),agentBytes)
  assert.deepEqual(readFileSync(journal),previousUndo)
  checkDirty(true)
  assert.equal(els.toolReview.textContent,'Review tools (3)')
  els.agentsTab.onclick()
  assert.equal(els.apply.hidden,true)
  els.pluginsTab.onclick()
  search('pluginSearch','')
  attr.index[0].onclick()
  els.reviewTools.onclick()
  const combined = saveBatch(agentsFirst.revision)
  assert.equal(api.get().name,'')
  assert.equal(els.plugins.hidden,false)
  assert.notDeepEqual(readFileSync(focus),agentBytes)
  checkDirty(false)
  els.undo.onclick()
  assert.match(els.modal.text,/Focus/)
  els.go.onclick()
  assert.deepEqual(messages.at(-1),{action:'undo',revision:combined.revision})
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().name,'')
  assert.deepEqual(readFileSync(focus),agentBytes)
  assert.deepEqual(readFileSync(config),globalBytes)
  assert(!existsSync(journal))
  els.agentsTab.onclick()

  // Discarding the agent group leaves the tools reviewable until resolved.
  startFocus()
  attr.index[idx].onclick()
  els.discardAgents.onclick()
  assert.equal(api.get().name,'focus')
  assert.equal(api.get().limit,edited.limit-1)
  els.stay.onclick()
  assert.equal(els.toolReview.textContent,'Review tools (3)')
  search('pluginSearch','')
  attr.index[idx].onclick()
  els.discardTools.onclick()
  assert.equal(api.get().name,'everyday')
  assert.equal(els.plugins.hidden,false)
  checkDirty(false)
  assert.deepEqual(readFileSync(focus),original)
  els.agentsTab.onclick()
  attr.index[0].onclick()
  rmSync(focus)
  els.reload.onclick()
  api.receive(call(messages.at(-1)))
}

// Match the parent by marketplace. Keep a staged child preference while its
// parent is off, then require rediscovery when that parent is turned back on.
{
  const active = plugins.map(s=>({...s,enabled:true,overridden:false,globalEnabled:true}))
  const child = {...servers[1],plugin:'notion',pluginMarketplace:'garden',globalEnabled:false}
  const sibling = {...child,key:'other',name:'other',pluginMarketplace:'other',enabled:true}
  attr.index[idx].onclick()
  els.mcpsTab.onclick()
  inventory('mcps',[child,sibling],'everyday')
  els.mcpSwitch0.onclick()
  els.pluginsTab.onclick()
  inventory('plugins',active,'everyday')
  els.pluginSwitch0.onclick()
  els.mcpsTab.onclick()
  checkSwitch('mcp',0,false,true)
  checkSwitch('mcp',1,true)
  blockedOnlyServer(/plugin change first/)
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{mcps:[{key:'plugin',enabled:true}],plugins:[{key:'p1',enabled:false}]})
  api.receive({files:['everyday.config.toml']})
  assert.match(els.modal.text,/notion@garden/)
  assert.match(els.modal.text,/when .*enabled/i)
  assert(els.revertTool0 && els.revertTool1)
  els.go.onclick()
  api.receive({...data,revision:'plugin-off',undo:true})
  inventory('mcps',[{...child,editable:false,disabledByPlugin:true,pluginGlobalEnabled:true},sibling],'everyday')
  checkSwitch('mcp',0,false,true)
  els.pluginsTab.onclick()
  inventory('plugins',[{...active[0],enabled:false,overridden:true},...active.slice(1)],'everyday')
  els.pluginInherit0.onclick()
  els.mcpsTab.onclick()
  checkSwitch('mcp',0,false,true)
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{plugins:[{key:'p1',enabled:null}]})
  api.receive({files:['everyday.config.toml']})
  els.go.onclick()
  api.receive({...data,revision:'plugin-on',undo:true})
  inventory('mcps',[{...child,enabled:true,overridden:true},sibling],'everyday')
  checkSwitch('mcp',0,true)
  els.mcpInherit0.onclick()
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{mcps:[{key:'plugin',enabled:null}]})
  api.receive({files:['everyday.config.toml']})
  assert.match(els.modal.text,/global/i)
  els.cancel.onclick()
  els.toolDiscard.onclick()
  els.skillsTab.onclick()
  inventory('skills',[{...listed[0],overridden:true,globalEnabled:false}],'everyday')
  els.skillInherit0.onclick()
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{skills:[{key:'key0',enabled:null}]})
  api.receive({error:'Missing skill'})
  els.go.onclick()
  checkDirty(true)
  attr.index[0].onclick()
  els.discardTools.onclick()
  els.agentsTab.onclick()
  els.reload.onclick()
  api.receive(call(messages.at(-1)))
}

// A new profile reads saved global defaults. Only this server must pin even
// matching inherited values and cover servers hidden by the search.
{
  els.new.onclick()
  els.name.value='travel'
  els.go.onclick()
  els.mcpsTab.onclick()
  inventory('mcps',servers,'')
  search('mcpSearch','local_demo')
  assert(!els.mcpSwitch1)
  assert.equal(els.mcpOnly.disabled,false)
  els.mcpOnly.onclick()
  assert.match(els.modal.text,/local_demo/)
  assert.doesNotMatch(els.modal.text,/&lt;managed&gt;/)
  els.onlyServer.value='0'
  els.go.onclick()
  search('mcpSearch','')
  els.skillsTab.onclick()
  inventory('skills',listed,'')
  els.skillSwitch0.onclick()
  els.pluginsTab.onclick()
  inventory('plugins',plugins,'')
  els.pluginSwitch0.onclick()
  assert.equal(els.toolReview.hidden,true)
  els.save.onclick()
  const preview = messages.at(-1)
  assert.equal(preview.action,'preview')
  assert.equal(preview.profile.name,'travel')
  assert(!preview.tools && !preview.overwrite)
  assert.deepEqual(preview.profile.tools,{skills:[{key:'key0',enabled:false}],
    mcps:[{key:'direct',enabled:true},{key:'plugin',enabled:false}],plugins:[{key:'p1',enabled:false}]})
  api.receive({files:['travel.config.toml']})
  assert.match(els.modal.text,/Install Travel/)
  assert.match(els.modal.text,/local_demo/)
  assert.match(els.modal.text,/Skills · release/)
  assert.match(els.modal.text,/Plugins · notion@garden/)
  assert.equal(els.modal.text.match(/id="revertTool\d+"/g).length,4)
  els.cancel.onclick()
  els.agentsTab.onclick()
  els.new.onclick()
  assert.match(els.modal.text,/keeps its model, agent and tool choices/)
  els.name.value='trip'
  els.go.onclick()
  els.save.onclick()
  assert.equal(messages.at(-1).profile.name,'trip')
  assert.deepEqual(messages.at(-1).profile.tools,preview.profile.tools)
  api.receive({files:['trip.config.toml']})
  els.go.onclick()
  assert.equal(messages.at(-1).action,'save')
  assert.equal(messages.at(-1).profile.name,'trip')
  assert.deepEqual(messages.at(-1).profile.tools,preview.profile.tools)
  api.receive({error:'Could not install profile.'})
  els.go.onclick()
  checkDirty(true)
  els.reset.onclick()
  assertHeader(false,false)
}
attr.index[idx].onclick()
assert.equal(api.get().name,'everyday')
assertHeader(false,true)
const originalLimit = api.get().limit
els.limit.valueAsNumber=originalLimit+1
els.limit.oninput()
assertHeader(true,true)
els.limit.valueAsNumber=originalLimit
els.limit.oninput()
assertHeader(false,true)
els.limit.valueAsNumber=0
els.limit.oninput()
assert.equal(els.save.hidden,true)
assert.equal(els.saved.hidden,true)
assert.equal(els.limitError.hidden,false)
els.limit.onblur()
assertHeader(false,true)
assert.deepEqual(attr.effort.map(e=>e.dataset.effort),['low','medium','high','xhigh','max'])
assert.deepEqual(attr.mode.map(e=>e.dataset.mode),['standard','ultra','persistent'])
assert.doesNotMatch(els.app.text,/<option value="(ultra|persistent)"/)
group('effort','low')
assertHeader(true,true)
group('mode','ultra')
assert.match(els.app.text,/Auto · Extra high/)
assert.equal(api.get().ultraEffort,'')
group('effort','medium')
group('mode','persistent')
assert.equal(api.get().effort,'persistent')
assert.equal(api.get().ultraEffort,'')
assert.equal(attr.effort.length,0)
assert.match(els.app.text,/Codex manages reasoning/)
group('mode','standard')
assert.equal(api.get().effort,'low')
group('mode','ultra')
assert.equal(api.get().ultraEffort,'medium')
group('effort','')
assert.equal(api.get().ultraEffort,'')
group('mode','persistent')
els.lead.onchange({target:{value:'gpt-0.2-sol'}})
assert.equal(api.get().effort,'medium')
assert.match(els.app.text,/data-mode="persistent"[^>]*disabled/)
assertHeader(true,true)
els.reset.onclick()
assertHeader(false,true)
els.apply.onclick()
assert.equal(messages.at(-1).profile.name,'')
api.receive({files:[]})
els.new.onclick()
els.name.value='mobile'
els.go.onclick()
assert.equal(els.deleteProfile,undefined)
assertHeader(true,true)
assert.match(els.app.text,/>Review profile<\/button>/)
group('mode','ultra')
group('effort','high')
els.plus.onclick()
els.m0.onchange({target:{value:'gpt-0.3-astra'}})
els.save.onclick()
let m = messages.at(-1)
assert.equal(m.action,'preview')
assert.equal(m.profile.effort,'ultra')
assert.equal(m.profile.ultraEffort,'high')
assert.equal(m.profile.name,'mobile')
assert.equal(m.profile.limit,originalLimit+1)
assert.equal(m.profile.roles[0].model,'gpt-0.3-astra')
const preview = call(m)
assert(preview.files.includes('mobile.config.toml'))
api.receive(preview)
assert.match(els.modal.text,/GPT-0.3 Astra · Ultra · High/)
assert(els.modal.text.includes('limit '+(originalLimit+1)))
assert.match(els.modal.text,/copy of the current Codex model list/)
els.go.onclick()
assert.equal(messages.at(-1).action,'save')
assert.equal(messages.at(-1).overwrite,false)
api.receive(call(messages.at(-1)))
assertHeader(false,true)
assert.equal(api.get().ultraEffort,'high')
assert.equal(api.theme(),'dark')
const catalog=join(home,'profile-editor-catalogs/profile-mobile.json')
assert(existsSync(catalog))
group('effort','')
els.save.onclick()
api.receive(call(messages.at(-1)))
assert.match(els.modal.text,/Remove profile-editor-catalogs/)
els.go.onclick()
api.receive(call(messages.at(-1)))
assert(!existsSync(catalog))
const beforeUndo = messages.length
els.undo.onclick()
assert.match(els.modal.text,/removes files created by that save/)
els.cancel.onclick()
assert.equal(messages.length,beforeUndo)
assert(!existsSync(catalog))
els.undo.onclick()
els.go.onclick()
api.receive(call(messages.at(-1)))
assertHeader(false,true)
assert.equal(api.get().ultraEffort,'high')
assert(existsSync(catalog))
// Applying an inheriting profile to global defaults must keep the original Ultra pin.
els.apply.onclick()
api.receive(call(messages.at(-1)))
els.go.onclick()
api.receive(call(messages.at(-1)))
assertHeader(false,false)
assert.equal(api.get().catalogEffort,'high')
attr.index[idx].onclick()
group('mode','ultra')
assert.match(els.app.text,/Inherit · High/)
els.save.onclick()
api.receive(call(messages.at(-1)))
els.go.onclick()
api.receive(call(messages.at(-1)))
els.apply.onclick()
const inherited = messages.at(-1)
assert.equal(inherited.profile.ultraEffort,'high')
const inheritedPreview = call(inherited)
assert.deepEqual(inheritedPreview.removed,[])
api.receive(inheritedPreview)
if (inheritedPreview.files.length) {
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().catalogEffort,'high')
}
function reviewAndSave() {
  els.save.onclick()
  assert(messages.at(-1).profile.roles.every(role=>!Object.hasOwn(role,'badge')))
  const preview = call(messages.at(-1))
  assert(!preview.error,preview.error)
  api.receive(preview)
  assert.match(els.modal.text,/New specialist/)
  assert.match(els.modal.text,/Check &lt;release&gt; &quot;readiness&quot;/)
  assert(!els.modal.text.includes('<release>'))
  els.go.onclick()
  assert(messages.at(-1).profile.roles.every(role=>!Object.hasOwn(role,'badge')))
  const saved = call(messages.at(-1))
  assert(!saved.error,saved.error)
  api.receive(saved)
  return saved
}
attr.index[0].onclick()
els.newSpecialist.onclick()
submitRole({name:'global_release'})
let savedState = reviewAndSave()
assert(savedState.profiles.every(p=>p.roles.some(role=>role.name==='global_release'&&!role.new)))
attr.index[idx].onclick()
els.newSpecialist.onclick()
assert.match(els.modal.text,/only in Everyday/)
els.roleIcon.onclick()
els.glyphRocket.onclick()
els.colorTeal.onclick()
els.applyBadge.onclick()
submitRole({model:'gpt-0.2-sol',effort:'medium'})
const beforeBadgeSave = messages.length
els.save.onclick()
api.receive({error:'Could not write files.'})
els.go.onclick()
assert(!messages.slice(beforeBadgeSave).some(m=>m.action==='roleBadge'))
savedState = reviewAndSave()
const localRole = profile => profile.roles.find(role=>role.name==='release_auditor')
assert.equal(localRole(api.get()).source,'profile-editor-roles/everyday/release_auditor.toml')
const localBadge = {icon:'rocket',color:'teal'}
assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
assert.deepEqual(messages.slice(beforeBadgeSave).filter(m=>m.action==='roleBadge'),
  [{action:'roleBadge',source:localRole(api.get()).source,...localBadge}])
assert.doesNotMatch(readFileSync(join(home,localRole(api.get()).source),'utf8'),/badge|rocket|teal/)
assert.equal(savedState.profiles.filter(localRole).length,1)
els.apply.onclick()
assert(!localRole(messages.at(-1).profile))
api.receive({files:[]})
els.new.onclick()
els.name.value='from_everyday'
els.go.onclick()
assert.equal(localRole(api.get()).new,true)
assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
const beforeCopy = messages.length
els.save.onclick()
api.receive(call(messages.at(-1)))
els.go.onclick()
assert.equal(messages.at(-1).action, 'save')
api.receive({error:'Simulated write error after confirmation.'})
els.go.onclick()
assert.equal(messages.slice(beforeCopy).some(m=>m.action==='roleBadge'),false)
assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
assert(!existsSync(join(home,'from_everyday.config.toml')))
savedState = reviewAndSave()
assert.equal(localRole(api.get()).source,'profile-editor-roles/from_everyday/release_auditor.toml')
assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
assert.equal(savedState.profiles.filter(localRole).length,2)
els.undo.onclick()
els.go.onclick()
api.receive(call(messages.at(-1)))
assert(!existsSync(join(home,'from_everyday.config.toml')))
assert(existsSync(join(home,'profile-editor-roles/everyday/release_auditor.toml')))

// Test the same staging, preview, cancel, save, and undo path for all three scopes.
const selectProfile = name => attr.index[call({action:'load'}).profiles.findIndex(p=>p.name===name)].onclick()
const roleIndex = name => api.get().roles.findIndex(r=>r.name===name)
function removeAndUndo(name, expected, restored, summary) {
  const index = roleIndex(name)
  const named = !!api.get().name
  const remove = () => els['removeRole'+index].onclick()
  remove()
  assertHeader(true,named)
  assert.equal(api.get().roles[index].remove,true)
  assert.equal(els['m'+index],undefined)
  els['restoreRole'+index].onclick()
  assertHeader(false,named)
  remove()
  const stage = () => {
    els.save.onclick()
    const preview = call(messages.at(-1))
    assert.deepEqual(preview.removed,[restored])
    api.receive(preview)
    assert.match(els.modal.text,summary)
    assert.match(els.modal.text,/Confirm removal/)
    assert(!els.modal.text.includes('include a copy of their instructions'))
    assert(existsSync(join(home,restored)))
  }
  stage()
  els.cancel.onclick()
  assert.equal(api.get().roles[index].remove,true)
  stage()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().roles.find(r=>r.name===name)?.source,expected)
  assert(!existsSync(join(home,restored)))
  els.undo.onclick()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().roles.find(r=>r.name===name)?.source,restored)
  assert(existsSync(join(home,restored)))
}
selectProfile('everyday')
// Appearance and copied launch text are local. Renaming the Codex profile is
// reviewed separately and must carry pending edits and private role icons.
{
  const submit = () => els.profileForm.onsubmit({preventDefault(){}})
  const options = () => messages.filter(m => m.action === 'profileOptions')
  const start = options().length
  const config = join(home,'everyday.config.toml')
  const original = readFileSync(config)
  const flags = '--no-daemon --cd "<sample> & work"'
  const launch = 'codex -p everyday '+flags
  const badge = {icon:'plane',color:'sky'}
  function pickPlane() {
    els.profileIcon.onclick()
    els.iconSearch.oninput({target:{value:'travel'}})
    assert.match(els.iconGrid.text,/glyphPlane/)
    els.glyphPlane.onclick()
    els.colorSky.onclick()
    els.applyBadge.onclick()
  }
  els.editProfile.onclick()
  assert.equal(els.profileName.value,'everyday')
  assert.equal(els.profileCommand.textContent,'codex -p everyday')
  els.profileIcon.onclick()
  els.glyphSun.onclick()
  els.applyBadge.onclick()
  els.profileName.value='holiday'
  els.profileName.oninput()
  assert.match(els.profileIcon.text,/Sun · Violet/)
  pickPlane()
  els.cancelProfile.onclick()
  assert.equal(options().length,start)
  els.editProfile.onclick()
  for (const name of ['','../trip','Mobile','Everyday']) {
    els.profileName.value=name
    submit()
    assert.equal(els.modal.open,true)
    assert.equal(els.profileError.hidden,false)
  }
  els.profileName.value='everyday'
  els.profileFlags.value='cmd\nsecond command'
  submit()
  assert.match(els.profileError.textContent,/single line/)
  for (const invalid of ['codex -p other', '-p other', '--cd ~/Trips --profile=other', '--profile other', '--cd ~/Tri\u200bps']) {
    els.profileFlags.value=invalid
    submit()
    assert.equal(els.profileError.hidden,false)
    assert.equal(els.modal.open,true)
  }
  els.profileFlags.value=flags
  els.profileFlags.oninput()
  assert.equal(els.profileCommand.textContent,launch)
  pickPlane()
  submit()
  assertHeader(false,true)
  assert.deepEqual(options().at(-1),{action:'profileOptions',name:'everyday',options:{...badge,flags}})
  assert.deepEqual(readFileSync(config),original)
  assert.match(els.app.text,/&lt;sample&gt; &amp; work/)
  assert(els.app.text.includes(api.paths.plane))
  els.copy.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:launch})
  els.editProfile.onclick()
  els.profileName.value='taken'
  els.profileName.oninput()
  submit()
  api.receive({error:'Already in use'})
  assert.deepEqual(messages.at(-1),{action:'dirty', value:false})
  els.go.onclick()
  assert.equal(api.get().name,'everyday')
  els.plus.onclick()
  const limit = api.get().limit
  els.mcpsTab.onclick()
  inventory('mcps',servers,'everyday')
  els.mcpSwitch0.onclick()
  els.agentsTab.onclick()
  function rename() {
    els.editProfile.onclick()
    els.profileName.value='travel'
    els.profileName.oninput()
    assert.equal(els.profileCommand.textContent,launch.replace('everyday','travel'))
    submit()
    const msg = messages.at(-1)
    assert.deepEqual(msg.renameProfile,{from:'everyday',to:'travel'})
    assert.equal(msg.action,'preview')
    assert(!JSON.stringify(msg).includes('sample'))
    api.receive(call(msg))
    assert.match(els.modal.text,/Rename Everyday to Travel/)
    assert.match(els.modal.text,/Write travel.config.toml/)
    assert.match(els.modal.text,/Remove everyday.config.toml/)
    assert.deepEqual(readFileSync(config),original)
  }
  rename()
  els.cancel.onclick()
  assert.equal(api.get().name,'everyday')
  assert.equal(options().length,start+1)
  rename()
  els.go.onclick()
  const result = call(messages.at(-1))
  api.loadBadges({})
  api.loadProfileOptions({})
  api.receive(result)
  assert.equal(api.get().name,'travel')
  assert.equal(api.get().limit,limit)
  assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
  assert.deepEqual(options().at(-1).options,{...badge,flags})
  assert(!existsSync(config))
  els.mcpsTab.onclick()
  inventory('mcps',servers,'travel')
  assert.equal(els.toolReview.hidden,false)
  els.toolReview.onclick()
  assert.deepEqual(messages.at(-1).tools,{mcps:[{key:'direct',enabled:false}]})
  assert.equal(messages.at(-1).scope,'travel')
  api.receive({files:['travel.config.toml']})
  assert.match(els.modal.text,/travel\.config\.toml/)
  assert.match(els.modal.text,/codex -p travel --no-daemon/)
  els.cancel.onclick()
  els.toolDiscard.onclick()
  els.agentsTab.onclick()
  els.reset.onclick()
  assertHeader(false,true)
  els.undo.onclick()
  els.go.onclick()
  api.loadBadges({'profile-editor-roles/everyday/release_auditor.toml':localBadge})
  api.loadProfileOptions({everyday:{...badge,flags}})
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().name,'everyday')
  assert.deepEqual(readFileSync(config),original)
  els.editProfile.onclick()
  els.resetFlags.onclick()
  els.profileIcon.onclick()
  els.resetBadge.onclick()
  els.applyBadge.onclick()
  submit()
  assert.deepEqual(options().at(-1).options,{})
  els.copy.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:'codex -p everyday'})

  els.new.onclick()
  els.name.value='new_trip'
  els.go.onclick()
  els.editProfile.onclick()
  pickPlane()
  els.profileName.value='Engineering'
  els.profileFlags.value='--cd ~/Trips'
  els.profileFlags.oninput()
  assert.equal(els.profileCommand.textContent,'codex -p engineering --cd ~/Trips')
  submit()
  assert.equal(api.get().name,'Engineering')
  const count=options().length
  els.save.onclick()
  const preview=messages.at(-1)
  assert(!JSON.stringify(preview).includes('--cd ~/Trips'))
  api.receive(call(preview))
  assert.match(els.modal.text,/codex -p engineering --cd ~\/Trips/)
  assert.equal(options().length,count)
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.deepEqual(options().at(-1),{action:'profileOptions',name:'Engineering',options:{...badge,flags:'--cd ~/Trips'}})
  assert.equal(api.get().name,'Engineering')
  assert.match(els.app.text,/codex -p engineering --cd ~\/Trips/)
  els.copy.onclick()
  assert.deepEqual(messages.at(-1),{action:'copy',text:'codex -p engineering --cd ~/Trips'})
  els.undo.onclick()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  selectProfile('everyday')
}
els['removeRole'+roleIndex('global_release')].onclick()
assert.match(els.modal.text,/Inherited from Global defaults/)
els.cancel.onclick()
assert.equal(api.get().name,'everyday')
removeAndUndo('release_auditor',undefined,'profile-editor-roles/everyday/release_auditor.toml',/from Everyday only/)
assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
// Deleting an installed profile previews only saved files. Cancel keeps the draft.
{
  const config = join(home,'everyday.config.toml')
  const role = join(home,'profile-editor-roles/everyday/release_auditor.toml')
  const saved = readFileSync(config)
  els.plus.onclick()
  const draft = structuredClone(api.get())
  els.mcpsTab.onclick()
  inventory('mcps',servers,'everyday')
  els.mcpSwitch0.onclick()
  els.agentsTab.onclick()
  function previewDeletion() {
    els.deleteProfile.onclick()
    const msg = messages.at(-1)
    assert.equal(msg.action,'preview')
    assert.equal(msg.deleteProfile,'everyday')
    assert(!msg.profile)
    api.receive(call(msg))
    assert.match(els.modal.text,/Delete Everyday\?/)
    assert.match(els.modal.text,/Unsaved edits/)
    assert.match(els.modal.text,/everyday\.config\.toml/)
    assert.match(els.modal.text,/profile-editor-roles\/everyday\/release_auditor\.toml/)
    assert.match(els.modal.text,/Delete profile/)
    assert.equal(els.go.className,'destructive')
    assert.deepEqual(readFileSync(config),saved)
    assert(existsSync(role))
  }
  previewDeletion()
  const count = messages.length
  els.cancel.onclick()
  assert.equal(messages.length,count)
  assert.deepEqual(api.get(),draft)
  assert.equal(els.mcpsPending.hidden,false)
  previewDeletion()
  els.go.onclick()
  assert.equal(messages.at(-1).action,'save')
  assert.equal(messages.at(-1).deleteProfile,'everyday')
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().name,'')
  checkDirty(false)
  assert.equal(els.mcpsPending.hidden,true)
  assert.equal(els.deleteProfile,undefined)
  assert.match(els.toast.textContent,/Everyday deleted/)
  assert(!existsSync(config) && !existsSync(role))
  els.undo.onclick()
  els.go.onclick()
  api.receive(call(messages.at(-1)))
  assert.equal(api.get().name,'everyday')
  assert.equal(api.get().limit,draft.limit-1)
  assert.deepEqual(readFileSync(config),saved)
  assert(existsSync(role))
  assert.deepEqual(api.roleBadge(localRole(api.get())),localBadge)
}
selectProfile('mobile')
removeAndUndo('code_explorer','agents/code_explorer.toml','profile-editor-roles/mobile/code_explorer.toml',/Use global specialist/)
els['removeRole'+roleIndex('code_explorer')].onclick()
els.new.onclick()
els.name.value='copy_without_override'
els.go.onclick()
assert(!api.get().roles.some(r=>r.remove))
assert.equal(api.get().roles[roleIndex('code_explorer')].source,'agents/code_explorer.toml')
els.reset.onclick()
selectProfile('')
removeAndUndo('global_release',undefined,'agents/global_release.toml',/from Global defaults.*Everyday/)
// Removing the undo copy is separate from restoring it. Never discard an open draft.
{
  const journal = join(home,'.profile-editor-undo.json')
  const config = join(home,'config.toml')
  els.plus.onclick()
  els.save.onclick()
  api.receive(call(messages.at(-1)))
  assert.match(els.modal.text,/credentials.*unencrypted/)
  els.go.onclick()
  const result = call(messages.at(-1))
  api.receive(result)
  const saved = readFileSync(config)
  assert(existsSync(journal))
  els.plus.onclick()
  const draft = structuredClone(api.get())
  api.showSettings()
  assert.equal(els.clearUndo.disabled,false)
  const count = messages.length
  els.clearUndo.onclick()
  assert.match(els.modal.text,/won’t be able to undo/)
  els.cancel.onclick()
  assert.equal(messages.length,count)
  assert(existsSync(journal))
  els.clearUndo.onclick()
  els.go.onclick()
  assert.deepEqual(messages.at(-1),{action:'clearUndo',revision:result.revision,undoVersion:result.undoVersion})
  api.receive(call(messages.at(-1)))
  assert(!existsSync(journal))
  assert.deepEqual(readFileSync(config),saved)
  assert.equal(els.settings.hidden,false)
  assert.equal(els.clearUndo.disabled,true)
  assert.equal(els.undo.disabled,true)
  assert.match(els.undoStatus.textContent,/No undo copy/)
  els.currentNav.onclick()
  assert.deepEqual(api.get(),draft)
  assert.equal(els.save.hidden,false)
  assert(!messages.some(m=>m.action==='copy' && m.text.includes('private-example-value')))
}
// Compare only saved settings, without disturbing either draft in Global defaults.
{
  const draft = structuredClone(api.get())
  const named = [
    {...servers[1], enabled:true, overridden:true, globalEnabled:false},
    {...servers[0], overridden:true, globalEnabled:true},
    {...servers[2], overridden:false, globalEnabled:false},
    {...servers[0], name:'local_only', key:'only', enabled:false, globalEnabled:null}
  ]
  els.mcpsTab.onclick()
  inventory('mcps',servers,'')
  els.mcpSwitch0.onclick()
  const start = messages.length
  const reads = () => messages.slice(start).filter(m=>m.action==='overview')
  function reply(scope, kind, result) {
    const request = reads().findLast(m=>m.scope===scope && m.kind===kind)
    assert.equal(typeof request?.id,'number', 'Expected '+kind+' request for '+(scope || 'global defaults'))
    api.receiveOverview(request.id,result)
  }
  const differences = checked => {
    els.overviewDifferences.checked = checked
    els.overviewDifferences.onchange({target:els.overviewDifferences})
  }
  const compare = value => els.overviewCompare.onchange({target:{value}})
  const searchOverview = value => els.overviewSearch.oninput({target:{value}})
  const rows = () => els.overviewRows.text
  const count = card => card.text.replace(/<[^>]+>/g,' ')
  function assertSingleProfile() {
    assert.equal(els.overviewComparison.hidden,false)
    assert.equal(els.overviewCompareToggle['aria-checked'],'false')
    assert.equal(els.overviewCompare.hidden,true)
    assert.equal(els.overviewFilter.hidden,true)
    assert.equal(els.overviewDifferences.checked,false)
    assert.equal(els.overviewHead.text.match(/<th>/g).length,3)
    assert.doesNotMatch(els.overviewSummary.textContent,/differ|match/)
  }
  els.overviewNav.onclick()
  assert.equal(els.overview.hidden,false)
  assert.equal(els.overviewScope.value,'')
  assertSingleProfile()
  assert.deepEqual(reads().map(m=>m.scope),['','',''])
  els.overviewScope.onchange({target:{value:'everyday'}})
  assert.equal(els.overviewScope.value,'everyday')
  assert.equal(new Set(reads().map(m=>m.id)).size,4)
  reply('','skills',{skills:listed.map((s,i)=>i === 1 ? {...s,enabled:false} : s)})
  reply('everyday','mcps',{mcps:named})
  reply('','mcps',{mcps:servers})
  reply('everyday','skills',{skills:[
    {...listed[1],key:'profile-plugin',overridden:false,globalEnabled:true},
    {...listed[1],enabled:false,disabledByPlugin:true,editable:false,overridden:true}
  ]})
  reply('','plugins',{plugins})
  reply('everyday','plugins',{plugins:plugins.map((s,i)=>i ? s : {...s,enabled:false,overridden:true})})
  assert.match(count(els.overviewMcps),/\b2\s+of\s+4\b/)
  assert.match(count(els.overviewSkills),/\b1\s+of\s+2\b/)
  assert.match(rows(),/&lt;managed&gt;/)
  assertSingleProfile()
  assert.doesNotMatch(rows(),/Unavailable/)
  els.overviewSkills.onclick()
  assert.doesNotMatch(rows(),/Review &lt;A&gt;|Built-in helper|Unavailable/)
  assert.match(rows(),/Disabled by plugin/)
  els.overviewMcps.onclick()

  // The picker starts unselected. Global defaults is a real choice with an empty name.
  const single = rows()
  els.overviewCompareToggle.onclick()
  assert.equal(els.overviewCompareToggle['aria-checked'],'true')
  assert.equal(els.overviewCompare.hidden,false)
  assert.match(els.overviewCompare.text,/<option[^>]*disabled/)
  assert.doesNotMatch(els.overviewCompare.text,/value="everyday"/)
  assert.equal(els.overviewFilter.hidden,true)
  assert.equal(rows(),single)
  compare('')
  assert.equal(els.overviewFilter.hidden,false)
  assert.match(els.overviewHead.text,/<th>Global defaults<\/th>/)
  assert.match(els.overviewSummary.textContent,/differ/)
  els.overviewScope.onchange({target:{value:''}})
  assert.equal(els.overviewCompare.value,'everyday')
  els.overviewScope.onchange({target:{value:'everyday'}})
  assert.equal(els.overviewCompare.value,'')
  for (const label of ['Inherited','Override','Profile only','Unavailable']) assert(rows().includes(label))
  assert.doesNotMatch(rows(),/entry.mjs|<script>|127\.0\.0\.1/)
  differences(true)
  assert.match(rows(),/calendar/i)
  assert.match(rows(),/local_only/)
  assert.doesNotMatch(rows(),/local_demo|managed/) // An explicit pin can equal the global value.
  searchOverview('CALEN')
  assert.match(rows(),/calendar/i)
  assert.doesNotMatch(rows(),/local_only/)
  searchOverview('')
  differences(false)
  els.overviewSkills.onclick()
  assert.match(rows(),/Unavailable/)
  assert.match(rows(),/Profile only/)
  assert.doesNotMatch(rows(),/Inherited/)
  assert.doesNotMatch(rows(),/SKILL\.md/)
  differences(true)
  assert.match(rows(),/Disabled by plugin/) // Different from a skill disabled individually.
  els.overviewPlugins.onclick()
  assert.match(count(els.overviewPlugins),/\b1\s+of\s+3\b/)
  assert.match(rows(),/notion@garden/)
  assert.match(rows(),/notion@other/)
  assert.match(rows(),/Notes &amp; &lt;docs&gt;/)
  differences(true)
  assert.match(rows(),/Override/)
  assert.doesNotMatch(rows(),/notion@other/)
  els.overviewRoles.onclick()
  assert.match(rows(),/Shared/)
  differences(true)
  assert.match(rows(),/Release auditor/i)
  assert.doesNotMatch(rows(),/Code explorer/i)
  differences(false)
  assert.equal(reads().length,6)

  // Switching comparison targets and leaving comparison both retire pending results.
  els.overviewSkills.onclick()
  const compared = rows()
  compare('mobile')
  compare('')
  reply('mobile','skills',{skills:[]})
  assert.equal(rows(),compared)

  els.overviewMcps.onclick()
  searchOverview('local')
  differences(true)
  assert.doesNotMatch(rows(),/local_demo/)
  compare('mobile')
  assert.match(els.overviewHead.text,/<th>Mobile<\/th>/)
  els.overviewCompareToggle.onclick()
  assertSingleProfile()
  assert.equal(els.overviewRefresh.disabled,false)
  assert.match(rows(),/local_demo/)
  assert.doesNotMatch(rows(),/calendar/i)
  const previous = rows()
  reply('mobile','mcps',{error:'Late failure'})
  reply('mobile','plugins',{plugins:[]})
  assert.equal(rows(),previous)
  assert.doesNotMatch(els.overviewWarning.textContent || '',/Late failure/)
  searchOverview('')
  els.overviewCompareToggle.onclick()
  assert.equal(els.overviewFilter.hidden,true)
  assert.equal(rows(),single)
  compare('')
  els.overviewScope.onchange({target:{value:'mobile'}})
  els.overviewRoles.onclick()
  differences(true)
  assert.match(rows(),/Code explorer/i)
  assert.doesNotMatch(rows(),/Global release/i)
  els.overviewMcps.onclick()
  els.overviewRefresh.onclick()
  reply('','mcps',{mcps:servers})
  reply('mobile','mcps',{error:'CLI unavailable'})
  assert.match(els.overviewWarning.textContent,/CLI unavailable/)
  assert.doesNotMatch(rows(),/local_only/)
  reply('','skills',{skills:listed})
  reply('mobile','skills',{skills:[],issues:1})
  els.overviewSkills.onclick()
  assert.match(els.overviewWarning.textContent,/incomplete/)
  assert.doesNotMatch(els.overviewSummary.textContent,/differ|match/)
  assert.doesNotMatch(rows(),/Unavailable|Review &lt;A&gt;/)
  // A failed Global defaults read blocks comparison but not the profile's own list.
  reply('mobile','plugins',{plugins})
  reply('','plugins',{error:'Defaults unavailable'})
  els.overviewPlugins.onclick()
  assert.match(rows(),/List unavailable/)
  els.overviewCompareToggle.onclick()
  assertSingleProfile()
  assert.match(els.overviewWarning.textContent,/verify inheritance/)
  assert.match(rows(),/notion@garden/)
  els.overviewCompareToggle.onclick()
  compare('everyday')
  els.currentNav.onclick()
  els.overviewNav.onclick()
  assertSingleProfile()
  assert.equal(els.overviewScope.value,'')
  els.currentNav.onclick()
  assert(!messages.slice(start).some(m=>['save','preview','undo'].includes(m.action)))
  assert.deepEqual(api.get(),draft)
  assert.equal(els.editor.hidden,false)
  assert.equal(els.mcps.hidden,false)
  els.toolReview.onclick()
  assert.equal(messages.at(-1).scope,'')
  assert.deepEqual(messages.at(-1).tools,{mcps:[{key:'direct',enabled:false}]})
  api.receive({files:['config.toml']})
  assert.match(els.modal.text,/local_demo/)
  els.cancel.onclick()
}
console.log('Passed profile tabs, independent agent and tool saves, switching, Undo, catalog group editing, context comparison, Finder requests, specialists and appearance in an isolated Codex home.')
