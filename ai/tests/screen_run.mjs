// 시험용: front-end의 화면 코드를 고치지 않고 불러와 DB에서 읽은 문서로 돌린다. 내장 모듈만 쓴다.
// 사용: node screen_run.mjs <front-end 폴더>  (표준 입력: {doc, actions} JSON, 표준 출력: 결과 JSON)
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import vm from 'node:vm'

const root = process.argv[2]
const unescape = (text) => text.replace(/&(amp|lt|gt|quot|#39);/g, (_, name) => ({ amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'" }[name]))
const attribute = (tag, name) => { const found = tag.match(new RegExp(`\\s${name}="([^"]*)"`)); return found && unescape(found[1]) }

// 그린 HTML에 실제로 있는 id만 찾아 주는 작은 DOM
let html = ''
let elements = {}
const app = { set innerHTML(value) { html = value; elements = {} } }
const document = {
  documentElement: { dataset: {} }, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [],
  getElementById(id) {
    if (id === 'app') return app
    const tag = html.match(new RegExp(`<[^>]*\\sid="${id}"[^>]*>`))?.[0]
    if (!tag) return null
    return elements[id] ??= { id, value: attribute(tag, 'value') ?? '', disabled: /\sdisabled[\s>]/.test(tag),
<<<<<<< HEAD
      isConnected: true, focus() {}, remove() {}, addEventListener() {}, elements: { image: {}, locator: {}, spec: {} } }
=======
      isConnected: true, focus() {}, remove() {}, scrollIntoView() {}, addEventListener() {}, elements: tag.startsWith('<form') ? fields(id) : {} }
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
  },
}
// 브라우저처럼 폼에 그려진 칸(고른 option, 체크한 칸)을 읽는다: {이름: {value, readOnly}}
function fields(id) {
  const found = {}
  const body = html.slice(html.indexOf(`id="${id}"`), html.indexOf('</form>'))
  const add = (tag, value) => { found[attribute(tag, 'name')] = { value, readOnly: /\sreadonly[\s>]/.test(tag) } }
  for (const [tag] of body.matchAll(/<input[^>]*>/g)) {
    const box = attribute(tag, 'type') === 'checkbox'
    if (!box || /\schecked[\s>]/.test(tag)) add(tag, box ? 'on' : attribute(tag, 'value'))
  }
  for (const [, tag, text] of body.matchAll(/(<textarea[^>]*>)([\s\S]*?)<\/textarea>/g)) add(tag, unescape(text))
  for (const [, tag, list] of body.matchAll(/(<select[^>]*>)([\s\S]*?)<\/select>/g)) {
    const options = [...list.matchAll(/<option[^>]*>/g)].map(([option]) => option)
    add(tag, attribute(options.find((option) => /\sselected[\s>]/.test(option)) ?? options[0], 'value'))
  }
  return found
}
class FormData {
  constructor(form) { this.values = Object.fromEntries(Object.entries(form.elements).map(([name, field]) => [name, field.value])) }
  get(name) { return this.values[name] ?? null }
  has(name) { return name in this.values }
}
const storage = () => { const data = {}; return { getItem: (key) => data[key] ?? null, setItem: (key, value) => { data[key] = String(value) }, clear() {} } }

const context = vm.createContext({
  document, FormData, structuredClone, setTimeout, clearTimeout, console,
  location: { protocol: 'http:', hash: '#/review', search: '' }, localStorage: storage(), sessionStorage: storage(),
  scrollY: 0, scrollTo() {}, addEventListener() {}, fetch() { throw new Error('시험에서는 서버를 부르지 않는다') },
})
context.window = context
for (const name of ['pages/prototype/data.js', 'services/prototype-api.js', 'components/prototype-ui.js',
  'pages/prototype/screens/review.js', 'pages/prototype/screens/edit.js']) {
  vm.runInContext(readFileSync(join(root, name), 'utf8'), context, { filename: name })
}
vm.runInContext(`
  function render() { const page = Pages[location.hash.slice(1)]; document.getElementById('app').innerHTML = page.render(); page.mount() }
  function go(path) { throw new Error('예상하지 못한 화면 이동: ' + path) }`, context)

// 아래 함수는 화면 코드와 같은 전역에서 돈다
async function drive(text) {
  const { doc, actions } = JSON.parse(text)
  const settle = () => new Promise((done) => setTimeout(done, 0))
  const el = (id) => { const found = document.getElementById(id); if (!found) throw new Error('화면에 없음: ' + id); return found }
  const press = async (id, event) => { if (el(id).disabled) throw new Error('누를 수 없음: ' + id); await el(id).onclick(event); await settle() }
  let saves = 0
  Api.review = async (id, steps, revision) => { saves++; return { ...reviewState.doc, outline: JSON.parse(JSON.stringify(steps)), revision: revision + 1 } }
  Store.job = { id: doc.id }
  reviewState = { ...freshReview(), doc }

  const items = reviewItems()
  const review = (items.length ? items : [null]).map((_, index) => { reviewState.index = index; return Pages['/review'].render() })
  reviewState.index = 0
  const edit = doc.outline.map((_, index) => { editState.step = index + 1; return Pages['/edit'].render() })

  for (const action of actions) {
    const before = saves
    if (action.do === 'edit') {
      location.hash = '#/edit'
      editState.step = action.step + 1
      render()
      const form = el('step-editor')
      for (const [name, value] of Object.entries(action.typed)) {
        const field = form.elements[name] ??= {} // 체크하지 않은 칸은 폼에 없다
        field.value = value
        if (!field.readOnly) field.onchange?.()
      }
      await form.onsubmit({ preventDefault() {}, submitter: {} })
      await settle()
    } else {
      location.hash = '#/review'
      const index = reviewItems().findIndex((item) => item.issue === action.issue)
      if (index < 0) throw new Error('항목이 없음: ' + action.issue)
      reviewState.index = index
      if (action.do === 'confirm') {
<<<<<<< HEAD
        if (action.value === undefined) reviewState.choice = reviewItems()[index].candidates[0][0]
        render()
        if (action.value !== undefined) el('typed').oninput({ target: { value: action.value } })
=======
        const item = reviewItems()[index], step = reviewState.doc.outline[item.stepIndex], field = fixField(step, item.field)
        Object.assign(reviewState, action.value === undefined ? { choice: '0' } : { choice: 'change', field, typed: fieldValue(step, field) })
        render()
        if (action.value !== undefined) { el('typed').value = action.value; el('typed').oninput() }
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
        await press('next')
      } else {
        render()
        await press('hold')
        el('holdWhy').value = action.why
        el('holdWhy').oninput()
        await press('holdOk')
      }
    }
    if (saves !== before + 1 || reviewState.error) throw new Error('저장되지 않음: ' + (reviewState.error || action.do))
  }
  return JSON.stringify({
    items: items.map(({ apply, ...item }) => item), review, edit,
    outline: reviewState.doc.outline.map(({ id, together, from_image, fix_reading, ...step }) => step), // 서버가 저장하는 모양
    left: reviewItems().map(({ issue, held }) => ({ issue, held })), after: (location.hash = '#/review', Pages['/review'].render()),
  })
}
const result = await vm.runInContext(`(${drive})`, context)(readFileSync(0, 'utf8'))
process.stdout.write(result)
