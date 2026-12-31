// 여러 화면에서 같이 쓰는 부품 (머리글, 단계 표시, 회색 자리표시)

// ── 다크 모드 (화면 테마 전환) ──────────────────────────────
// 처음에는 기기 설정(밝게/어둡게)을 따르고, 사용자가 버튼을 누르면 그 선택을 이 브라우저에 기억한다.
function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
}

// 미니게임은 2026-12-23에 화면 흐름에서 뺐다. 코드는 그대로 두었으니 true로 바꾸면 모든 화면에 다시 나온다.
// 서버는 지금도 미니게임을 함께 만들고, 게시할 때 셋(영상·미니게임·퀴즈)이 다 준비됐는지 본다.
const SHOW_GAME = false
const MADE_ITEMS = SHOW_GAME ? '영상·미니게임·퀴즈' : '영상·퀴즈'

const THEME_KEY = 'wisync-theme'
let chosenTheme = null // 저장소를 못 쓰는 환경에서도 이번 화면에서는 고른 값이 유지되게
function currentTheme() {
  if (chosenTheme) return chosenTheme
  let saved = null; try { saved = localStorage.getItem(THEME_KEY) } catch (e) {}
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}
function applyTheme(t) { document.documentElement.dataset.theme = t }
applyTheme(currentTheme()) // 화면을 그리기 전에 먼저 적용해 깜빡임을 막는다

// 머리글 오른쪽 끝의 해·달 버튼. 지금이 밝은 화면이면 달(어둡게), 어두운 화면이면 해(밝게)를 보여 준다.
function themeToggle(extra = '') {
  const dark = currentTheme() === 'dark'
  const label = dark ? '라이트 모드로 바꾸기' : '다크 모드로 바꾸기'
  const icon = dark
    ? '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><g stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"/></g></svg>'
    : '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="currentColor"/></svg>'
  return `<button type="button" class="theme-toggle ${extra}" data-theme-toggle aria-label="${label}" title="${label}">${icon}</button>`
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-theme-toggle]')
  if (!b) return
  const next = currentTheme() === 'dark' ? 'light' : 'dark'
  chosenTheme = next
  try { localStorage.setItem(THEME_KEY, next) } catch (e) {}
  applyTheme(next)
  document.querySelectorAll('[data-theme-toggle]').forEach((x) => { x.outerHTML = themeToggle(x.classList.contains('float') ? 'float' : '') })
})

// 글 복사. 성공하면 true. 같은 와이파이의 다른 기기에서 http 주소로 열면 clipboard가 없어 예전 방식으로 복사한다
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true } catch (e) {}
  const box = Object.assign(document.createElement('textarea'), { value: text, readOnly: true, className: 'copy-box' })
  document.body.append(box)
  box.select()
  let done = false
  try { done = document.execCommand('copy') } catch (e) {}
  box.remove()
  return done
}

// 표 복사. 엑셀이 00012를 12로, 4/8을 날짜로 바꾸지 않게 모든 칸을 글자로 적은 표도 함께 넣는다
async function copyTable(rows) {
  const text = rows.map((row) => row.join('\t')).join('\n')
  const html = `<meta charset="utf-8"><table>${rows.map((row) => `<tr>${row.map((cell) => `<td style="mso-number-format:'\\@'">${esc(cell)}</td>`).join('')}</tr>`).join('')}</table>`
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'text/plain': new Blob([text], { type: 'text/plain' }), 'text/html': new Blob([html], { type: 'text/html' }) })])
    return true
  } catch (e) {}
  const put = (e) => { e.preventDefault(); e.clipboardData.setData('text/plain', text); e.clipboardData.setData('text/html', html) }
  document.addEventListener('copy', put)
  try { return await copyText(text) } finally { document.removeEventListener('copy', put) }
}

// 비밀번호 보기. 같은 양식의 비밀번호 칸을 모두 보이게 하고, 보낼 때는 다시 가린다
const showPassword = () => '<label class="check small show-password"><input type="checkbox" data-show-password /> 비밀번호 보기</label>'
const maskPasswords = (form, show) => form.querySelectorAll('input[type=password], input[data-shown]').forEach((input) => {
  input.type = show ? 'text' : 'password'
  input.toggleAttribute('data-shown', show)
})
document.addEventListener('change', (e) => { if (e.target.matches('[data-show-password]')) maskPasswords(e.target.form, e.target.checked) })
document.addEventListener('submit', (e) => {
  const box = e.target.querySelector('[data-show-password]')
  if (box) { box.checked = false; maskPasswords(e.target, false) }
}, true)

// 회사 로고. 밝은 화면은 남색 글자, 다크 모드는 흰 글자 (그림은 styles/prototype.css에서 고른다)
const BRAND_LOGO = '<span class="brand-logo" role="img" aria-label="WI-Sync"></span>'

// 역할은 둘. 관리자(admin): 매뉴얼 변환·게시·직원 관리, 작업자(worker): 학습과 AI 매뉴얼 도우미(게시한 매뉴얼만)
// 지금 서버의 educator·learner는 작업자로 본다.
const isAdmin = () => Store.company?.role === 'admin'
// 관리자가 "직원 화면 보기"를 누르면 직원에게 보이는 메뉴로 바뀐다. 보이는 화면만 바뀌고 권한은 그대로다.
// 누를 때 보던 관리 화면을 이 탭에 적어 두었다가 돌아갈 때 연다
const STAFF_VIEW = 'staff-view'
const inStaffView = () => isAdmin() && Boolean(sessionStorage.getItem(STAFF_VIEW))
const showsAdmin = () => isAdmin() && !inStaffView()
const homePath = () => (showsAdmin() ? '/home' : '/learn/video')
document.addEventListener('click', (e) => {
  if (!e.target.closest('[data-view]') || e.detail > 1) return // 두 번 눌러도 제자리로 돌아오지 않는다
  const change = () => {
    const back = sessionStorage.getItem(STAFF_VIEW)
    if (back) sessionStorage.removeItem(STAFF_VIEW)
    else sessionStorage.setItem(STAFF_VIEW, /^#\/(learn|me)/.test(location.hash) ? '/home' : location.hash.slice(1))
    const path = back || homePath()
    if (location.hash === '#' + path) render()
    else go(path)
  }
  if (unsaved) askUnsaved(change)
  else change()
})

// 로그인 후 머리글
function header() {
  const c = Store.company || { name: '' }
  const group = (id, title, path, items) => `<div class="menu-group"><button type="button" class="menu-top ${on(path)}" data-menu aria-expanded="false" aria-controls="${id}">${title} <span class="caret" aria-hidden="true"></span></button>
          <div class="submenu" id="${id}">${items.map(([p, t]) => `<a href="#${p}" class="${on(p)}">${t}</a>`).join('')}</div></div>`
  const on = (p) => (location.hash.startsWith('#' + p) ? 'active' : '')
  return `
    <header class="topbar">
      <a href="#${homePath()}" class="logo">${BRAND_LOGO}</a>
      ${c.name ? `<span class="role">${esc(c.name)}</span>` : ''}
      <nav class="menu">
        ${showsAdmin() ? `<a href="#/home" class="${on('/home') || on('/upload') || on('/review') || on('/preview') || on('/publish') || on('/download') || on('/edit')}">매뉴얼 변환</a>` : ''}
        ${showsAdmin() ? `<a href="#/ask" class="${on('/ask')}" title="AI 매뉴얼 도우미"><span>AI <span class="wide-only">매뉴얼 </span>도우미</span></a>` : ''}
        ${group('learnMenu', '학습', '/learn', [['/learn/video', '영상'], ['/learn/quiz', '퀴즈']])}
        ${isAdmin() ? '' : `<a href="#/ask" class="${on('/ask')}" title="AI 매뉴얼 도우미"><span>AI <span class="wide-only">매뉴얼 </span>도우미</span></a>`}
        ${showsAdmin() ? `<a href="#/results" class="${on('/results')}">학습 결과</a>
        ${group('adminMenu', '관리', '/admin', [['/admin/members', '직원 관리'], ['/admin/server', '서버 상태']])}` : ''}</nav>
      <div class="spacer"></div>
      ${isAdmin() ? `<button type="button" class="view-switch" data-view>${inStaffView() ? '관리 화면으로' : '직원 화면 보기'}</button>` : ''}
      <a href="#/me" class="me" id="meLink" title="내 정보">${esc(c.manager || '')} 님</a>
      <a href="#/login" class="logout" id="logout">로그아웃</a>
      ${themeToggle()}
    </header>`
}

// 상단 메뉴의 하위 목록(학습, 관리). 누르면 열리고, 바깥을 누르거나 Esc를 누르면 닫힌다.
document.addEventListener('click', (e) => {
  const top = e.target.closest('[data-menu]')
  document.querySelectorAll('[data-menu]').forEach((b) => b.setAttribute('aria-expanded', String(b === top && b.getAttribute('aria-expanded') !== 'true')))
})
document.addEventListener('keydown', (e) => {
  const open = e.key === 'Escape' && document.querySelector('[data-menu][aria-expanded="true"]')
  if (open) { open.setAttribute('aria-expanded', 'false'); open.focus() }
})

// 열린 창(.modal-back): Tab은 창 안에서만 돌고, Esc는 취소 버튼을 누른 것과 같다
document.addEventListener('keydown', (e) => {
  const box = !e.defaultPrevented && document.querySelector('.modal-back:not([hidden])')
  if (!box) return
  if (e.key === 'Escape') return box.querySelector('[data-esc]')?.click()
  if (e.key !== 'Tab') return
  const all = [...box.querySelectorAll('a[href], button, input, select, textarea, [tabindex="0"]')].filter((x) => !x.disabled && x.getClientRects().length)
  if (!all.length) return
  const at = all.indexOf(document.activeElement), end = e.shiftKey ? 0 : all.length - 1
  if (at !== -1 && at !== end) return
  e.preventDefault()
  all[e.shiftKey ? all.length - 1 : 0].focus()
})

// 변환 4단계 (업로드 → 내용 확인 → 미리보기 → 게시). 지나온 내용 확인과 미리보기는 눌러서 다시 연다
function steps(current) {
  const list = ['① 매뉴얼 업로드', '② 내용 확인', '③ 미리보기', '④ 게시']
  return `<div class="steps">${list
    .map((s, i) => {
      const path = i < current && ['', '/review', '/preview'][i]
      return `<div class="${i === current ? 'now' : i < current ? 'done' : ''}">${path ? `<a href="#${path}">${s}</a>` : s}</div>`
    })
    .join('')}</div>`
}

function ph(label, cls = '') {
  return `<div class="ph ${cls}">${label}</div>`
}

// 로그인을 끝내고 로그인 화면으로 간다. note는 로그인 화면에 한 번 보여 줄 말.
// back은 다시 로그인하면 열 화면. 페이지를 새로 불러와 앞 사람의 퀴즈 결과나 대화가 이 탭에 남지 않게 한다.
let leaving = false
function endSession(note = '', back = '') {
  if (leaving) return
  sessionStorage.clear()
  if (!LIVE) { loginNote = note; Store.company = null; return go('/login') }
  leaving = true
  unsaved = null
  if (note) sessionStorage.setItem('login-note', note)
  if (back) sessionStorage.setItem('after-login', back)
  history.replaceState(null, '', location.pathname + '#/login')
  location.reload()
}

// 로그아웃 버튼 연결 (로그인 후 화면마다 호출)
function bindLogout() {
  const el = document.getElementById('logout')
  if (el) el.onclick = async (event) => {
    event.preventDefault()
    const out = async () => { if (LIVE) await Api.logout(); endSession() }
    if (unsaved) askUnsaved(out)
    else out()
  }
}

// ── 저장하지 않고 나가기 막기 ──
// 고치는 화면이 { save(), drop() }을 넣어 두면, 다른 화면으로 가거나 창을 닫기 전에 묻는다. save(나갈 때 할 일)는 저장했으면 true를 준다.
let unsaved = null
function askUnsaved(next) {
  document.getElementById('unsavedAsk')?.remove()
  const before = document.activeElement
  document.body.insertAdjacentHTML('beforeend', `<div class="modal-back" id="unsavedAsk" role="dialog" aria-modal="true" aria-labelledby="unsavedTitle"><div class="modal">
    <h2 id="unsavedTitle">저장하지 않은 내용이 있어요</h2><p class="muted">저장하지 않고 나가면 고친 내용이 사라져요.</p>
    <div class="modal-btns"><button class="btn" type="button" id="unsavedStay">계속 고치기</button><button class="btn danger-line" type="button" id="unsavedDrop">저장하지 않고 나가기</button><button class="btn primary" type="button" id="unsavedSave">저장하고 나가기</button></div></div></div>`)
  const box = document.getElementById('unsavedAsk'), $ = (id) => document.getElementById(id)
  const close = () => { box.remove(); if (before?.isConnected) before.focus() }
  $('unsavedStay').onclick = close
  $('unsavedDrop').onclick = () => { unsaved?.drop(); unsaved = null; close(); next() }
  $('unsavedSave').onclick = async () => {
    box.querySelectorAll('button').forEach((b) => (b.disabled = true))
    const saved = !unsaved || await unsaved.save(next)
    close()
    if (saved) { unsaved = null; next() } // 저장하지 못했으면 이유가 화면에 보인다
  }
  box.onkeydown = (e) => {
    if (e.key === 'Escape') return close()
    if (e.key !== 'Tab') return
    const buttons = [...box.querySelectorAll('button')], at = buttons.indexOf(document.activeElement)
    e.preventDefault()
    buttons[(at + (e.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus()
  }
  $('unsavedStay').focus()
}
window.addEventListener('beforeunload', (e) => { if (unsaved) e.preventDefault() })
