// ADM_MEMBER_01 직원 관리 · ADM_SERVER_01 서버 상태
// 관리자(role: admin)만 연다. router.js가 작업자를 학습 화면으로 보낸다.
// 직원 관리는 서버(LIVE)에서 GET /api/members, POST /api/members/action을 쓴다. 서버 상태는 아직 예시 값이다.
// 직원 상태: verify 이메일 인증 전 → wait 승인 대기 → on 이용 중 / no 거절, on ↔ off 정지
const NO_API = '<div class="notice orange small" id="noApi"><b>서버 기능 없음</b> · 화면만 먼저 만들었어요. 아래 내용은 예시이고, 버튼을 눌러도 서버에는 반영되지 않아요.</div>'
const MEMBER_STATE = { verify: ['인증 전', 'gray'], wait: ['승인 대기', 'yellow'], on: ['이용 중', 'green'], off: ['정지', 'red'], no: ['거절', 'red'] }

const adminState = {
  q: '', memberFilter: 'all', ask: null, error: '', done: '',
  members: LIVE ? [] : [
    { name: '최지우', email: 'wait@example.com', role: 'worker', joined: '2026.12.23', last: '-', state: 'wait' },
    { name: '김관리', email: 'admin@example.com', role: 'admin', joined: '2026.12.18', last: '12.23 09:12', state: 'on' },
    { name: '이영희', email: 'worker@example.com', role: 'worker', joined: '2026.12.21', last: '12.22 17:40', state: 'on' },
    { name: '정하늘', email: 'stop@example.com', role: 'worker', joined: '2026.12.18', last: '12.19 10:31', state: 'off' },
  ],
  logs: LIVE ? [] : [{ at: '12.22 10:05', who: '김관리', what: '이용 정지', target: '정하늘', why: '퇴사로 계정 사용 중지' }],
}
// 이메일로 직원 찾기. 가입한 뒤 새로고침해도 방금 가입한 사람은 목록에 다시 넣는다(시제품)
function memberByEmail(email) {
  const key = String(email || '').toLowerCase()
  const mine = signupInfo()
  if (mine && mine.email.toLowerCase() === key && !adminState.members.some((m) => m.email.toLowerCase() === key)) {
    adminState.members.push({ name: mine.name, email: mine.email, role: 'worker', joined: todayLabel(), last: '-', state: 'verify' })
  }
  return adminState.members.find((m) => m.email.toLowerCase() === key)
}

// 서버의 직원 목록과 처리 기록을 화면 모양으로 바꿔 담는다
async function loadMembers() {
  const got = await Api.members()
  adminState.members = got.members.map((m) => ({ ...m, joined: ymd(m.joined), last: m.last ? nowLabel(m.last) : '-' }))
  adminState.logs = got.logs.map((l) => ({ ...l, at: nowLabel(l.at) }))
}

function adminPage(title, sub, body, live = false) {
  return `${header()}<main class="page admin"><h1>${title}</h1><p class="sub">${sub}</p>${live ? '' : NO_API}${body}</main>`
}
function chips(id, now, list) {
  return `<div class="adm-chips" id="${id}">${list.map(([k, t]) => `<button type="button" class="btn small" data-f="${k}" aria-pressed="${now === k}">${t}</button>`).join('')}</div>`
}
function logTable(list) {
  return `<section class="card" id="logs"><h2>처리 기록</h2><div class="table-wrap"><table class="table"><thead><tr><th>일시</th><th>처리한 사람</th><th>한 일</th><th>대상</th><th>사유</th></tr></thead>
    <tbody>${list.map((l) => `<tr><td data-l="일시">${l.at}</td><td data-l="처리한 사람">${esc(l.who)}</td><td data-l="한 일">${l.what}</td><td data-l="대상">${esc(l.target)}</td><td data-l="사유">${esc(l.why)}</td></tr>`).join('')}</tbody></table></div></section>`
}
function askBox() {
  const a = adminState.ask
  if (!a) return ''
  const m = adminState.members[a.i]
  const T = {
    no: ['가입을 거절할까요?', '거절하면 로그인할 수 없어요. 나중에 다시 승인할 수 있어요.', '거절', 'danger'],
    stop: ['이용을 정지할까요?', '정지하면 바로 로그아웃되고 다시 로그인할 수 없어요. 학습 기록은 남아요.', '이용 정지', 'danger'],
    open: ['정지를 해제할까요?', '해제하면 쓰던 비밀번호로 다시 로그인할 수 있어요.', '정지 해제', 'primary'],
    mail: ['재설정 메일을 보낼까요?', '가입한 이메일로 30분 동안 쓸 수 있는 링크를 보내요. 관리자는 비밀번호를 볼 수 없어요.', '메일 보내기', 'primary'],
  }[a.kind]
  return `<div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="askTitle"><div class="modal">
    <h2 id="askTitle">${T[0]}</h2><p>${esc(m.name)} · ${esc(m.email)}</p><p class="muted">${T[1]}</p>
    <label>사유 (필수, 처리 기록에 남아요)<input id="why" maxlength="100"></label><div class="error" role="alert">${adminState.error}</div>
    <div class="modal-btns"><button class="btn" id="askCancel">취소</button><button class="btn ${T[3]}" id="askOk">${T[2]}</button></div></div></div>`
}
const todayLabel = () => { const d = new Date(), z = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}.${z(d.getMonth() + 1)}.${z(d.getDate())}` }
const nowLabel = (seconds) => { const d = seconds ? new Date(seconds * 1000) : new Date(), z = (n) => String(n).padStart(2, '0'); return `${z(d.getMonth() + 1)}.${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}` }

// 표 안쪽만 따로 그린다. 검색 칸을 다시 그리면 한글 입력이 중간에 끊긴다.
// 승인 대기인 직원을 맨 위에 둔다
function memberRows() {
  const s = adminState, q = s.q.trim().toLowerCase()
  const act = (m, kind, label) => `<button class="link" ${kind === 'ok' ? 'data-ok' : `data-ask="${kind}"`} data-i="${m.i}" aria-label="${esc(m.name)} ${label}">${label}</button>`
  const mail = LIVE ? [] : [['mail', '재설정 메일']] // 서버에 비밀번호 재설정이 생기면 LIVE에서도 보여 준다
  const ACTS = {
    wait: [['ok', '승인'], ['no', '거절']], no: [['ok', '승인']], verify: [],
    on: [['stop', '이용 정지'], ...mail], off: [['open', '정지 해제'], ...mail],
  }
  const rows = s.members.map((m, i) => ({ ...m, i })).filter((m) => (m.name + ' ' + m.email).toLowerCase().includes(q) && (s.memberFilter === 'all' || s.memberFilter === m.state))
    .sort((a, b) => (b.state === 'wait') - (a.state === 'wait'))
  return rows.map((m) => `<tr><td data-l="이름"><strong>${esc(m.name)}</strong></td><td data-l="이메일">${esc(m.email)}</td><td data-l="역할">${m.role === 'admin' ? '관리자' : '작업자'}</td><td data-l="가입일">${m.joined}</td><td data-l="마지막 로그인">${m.last}</td>
        <td data-l="상태"><span class="badge ${MEMBER_STATE[m.state][1]}">${MEMBER_STATE[m.state][0]}</span></td>
        <td data-l="관리">${m.role === 'admin' ? '-' : `<span class="adm-act">${ACTS[m.state].map(([k, l]) => act(m, k, l)).join('') || '-'}</span>`}</td></tr>`).join('') || `<tr><td colspan="7">${q ? '맞는 직원이 없어요. 이름이나 이메일을 다시 확인해 주세요.' : '이 상태인 직원이 없어요.'}</td></tr>`
}

Pages['/admin/members'] = {
  title: '직원 관리',
  render() {
    const s = adminState, n = (k) => s.members.filter((m) => m.state === k).length
    return adminPage('직원 관리', '가입한 직원을 승인하고, 이용을 정지할 수 있어요.', `
      <div class="adm-bar"><label class="adm-search">직원 찾기<input id="q" type="search" placeholder="이름 또는 이메일" value="${esc(s.q)}"></label>
      ${chips('memberFilter', s.memberFilter, [['all', `전체 ${s.members.length}`], ['wait', `승인 대기 ${n('wait')}`], ['on', `이용 중 ${n('on')}`], ['off', `정지 ${n('off')}`]])}</div>
      ${s.done ? `<div class="notice green small" role="status">${esc(s.done)}</div>` : ''}
      <div class="table-wrap" id="memberTable"><table class="table"><thead><tr><th>이름</th><th>이메일</th><th>역할</th><th>가입일</th><th>마지막 로그인</th><th>상태</th><th>관리</th></tr></thead>
      <tbody>${memberRows()}</tbody></table></div>
      <div class="error" role="alert">${s.ask ? '' : esc(s.error)}</div>
      ${logTable(s.logs)}${askBox()}`, LIVE)
  },
  async mount() {
    this.bind()
    if (!LIVE) return
    // 서버: 화면을 열 때마다 목록을 새로 받는다. 화면 안에서 다시 그릴 때는 bind만 부른다
    Object.assign(adminState, { ask: null, done: '', error: '' })
    try { await loadMembers() } catch (err) { adminState.error = err.message }
    if (location.hash === '#/admin/members') this.redraw()
  },
  redraw() {
    document.getElementById('app').innerHTML = this.render()
    this.bind()
  },
  bind() {
    bindLogout()
    const s = adminState, $ = (id) => document.getElementById(id)
    const render = LIVE ? () => Pages['/admin/members'].redraw() : window.render
    $('q').oninput = (e) => { s.q = e.target.value; document.querySelector('#memberTable tbody').innerHTML = memberRows(); bindRows() }
    document.querySelectorAll('#memberFilter [data-f]').forEach((b) => (b.onclick = () => { s.memberFilter = b.dataset.f; render() }))
    const send = async (m, kind, why) => {
      try { s.done = (await Api.memberAction(m.email, kind, why)).done; s.error = '' } catch (err) { s.done = ''; s.error = err.message }
      s.ask = null
      await loadMembers().catch(() => {})
      if (location.hash === '#/admin/members') render()
    }
    const log = (what, m, why) => { s.logs.unshift({ at: nowLabel(), who: Store.company.manager, what, target: m.name, why }); s.done = `${m.name} · ${what} 처리한 모습이에요. (예시, 서버에는 반영되지 않아요)` }
    const bindRows = () => {
      document.querySelectorAll('[data-ask]').forEach((b) => (b.onclick = () => { s.ask = { kind: b.dataset.ask, i: Number(b.dataset.i) }; s.error = ''; s.done = ''; render(); $('why').focus() }))
      document.querySelectorAll('[data-ok]').forEach((b) => (b.onclick = () => { const m = s.members[Number(b.dataset.i)]; if (LIVE) { b.disabled = true; return send(m, 'ok', '') } m.state = 'on'; log('가입 승인', m, '-'); render() }))
    }
    bindRows()
    if (!s.ask) return
    $('askCancel').onclick = () => { s.ask = null; render() }
    $('askOk').onclick = () => {
      const why = $('why').value.trim()
      if (!why) { s.error = '사유를 적어 주세요.'; render(); return document.getElementById('why').focus() }
      const m = s.members[s.ask.i], kind = s.ask.kind
      if (LIVE) { $('askOk').disabled = true; return send(m, kind, why) }
      const [what, state] = { no: ['가입 거절', 'no'], stop: ['이용 정지', 'off'], open: ['정지 해제', 'on'], mail: ['재설정 메일', m.state] }[kind]
      m.state = state; log(what, m, why); s.ask = null; render()
    }
  },
}

Pages['/admin/server'] = {
  title: '서버 상태',
  render() {
    const card = (id, t, tone, state, body) => `<section class="card" id="${id}"><div class="row-between"><h2>${t}</h2><span class="badge ${LIVE ? 'gray' : tone}">${LIVE ? `예시 · ${state}` : state}</span></div>${body}</section>`
    return adminPage('서버 상태', '저장 공간과 연결 상태를 확인해요.', `
      <div class="adm-bar"><span class="muted small" id="checked">마지막 확인 12.23 09:30</span><button class="btn" id="again" type="button">다시 확인</button></div>
      <div class="adm-grid">
      ${card('disk', '저장 공간', 'orange', '확인 필요', '<div class="bar"><div data-w="82%"></div></div><p>100GB 중 82GB 사용 · 18GB 남음</p><p class="muted small">80%를 넘으면 노란 표시, 95%를 넘으면 새 업로드를 막아요. 쓰지 않는 자료는 변환 작업에서 지워 주세요.</p>')}
      ${card('model', 'AI 모델', 'green', '연결됨', '<p>응답 1.8초</p><p class="muted small">끊기면 새 작업은 대기 줄에서 기다려요.</p>')}
      ${card('db', '데이터베이스', 'green', '연결됨', '<p>마지막 백업 12.23 03:00</p><p class="muted small">끊기면 로그인과 저장이 모두 멈춰요.</p>')}
      </div>`)
  },
  mount() {
    bindLogout()
    document.getElementById('again').onclick = () => { document.getElementById('checked').textContent = `마지막 확인 ${nowLabel()} (예시)` }
  },
}
