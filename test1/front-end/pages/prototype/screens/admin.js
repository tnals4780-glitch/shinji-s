// ADM_MEMBER_01 직원 관리 · ADM_SERVER_01 서버 상태
// 관리자(role: admin)만 연다. router.js가 작업자를 학습 화면으로 보낸다.
// 직원 관리는 서버(LIVE)에서 /api/members, 서버 상태는 /api/status를 쓴다. 파일로 열면 아래 SampleMembers와 SAMPLE_STATUS를 쓴다.
// 직원 상태: none 가입 전 → wait 가입 승인 대기 → on 이용 중 ↔ off 정지, left 퇴사. 거절하면 wait → none
const NO_API = '<div class="notice orange small" id="noApi"><b>예시 화면</b> · 파일로 열어서 예시 값이 나와요. 버튼을 눌러도 서버에는 반영되지 않아요.</div>'
const MEMBER_STATE = { none: ['가입 전', 'gray'], wait: ['승인 대기', 'orange'], on: ['이용 중', 'green'], off: ['정지', 'red'], left: ['퇴사', 'gray'] }
const MEMBER_ACTS = { none: ['edit', 'leave', 'remove'], wait: ['approve', 'reject'], on: ['edit', 'stop', 'reset', 'leave'], off: ['edit', 'open', 'reset', 'leave'], left: ['back'] }
// 할 일 → [버튼, 물어볼 말, 설명, 버튼 색]
const MEMBER_ASK = {
  stop: ['이용 정지', '이용을 정지할까요?', '정지하면 바로 로그아웃되고 다시 로그인할 수 없어요. 학습 기록은 남아요.', 'danger'],
  open: ['정지 해제', '정지를 해제할까요?', '해제하면 쓰던 비밀번호로 다시 로그인할 수 있어요.', 'primary'],
  reset: ['비밀번호 초기화', '비밀번호를 초기화할까요?', '쓰던 비밀번호와 로그인은 바로 끝나요. 다음 화면에 나오는 임시 비밀번호를 본인에게만 알려 주세요.', 'primary'],
  leave: ['퇴사 처리', '퇴사 처리할까요?', '바로 로그아웃되고 가입과 로그인을 할 수 없어요. 학습 기록은 남아요.', 'danger'],
  back: ['퇴사 취소', '퇴사를 취소할까요?', '다시 재직 중으로 바꿔요. 가입했던 직원은 정지 상태로 돌아오니 이어서 정지를 해제해 주세요.', 'primary'],
  approve: ['가입 승인', '가입을 승인할까요?', '사원 번호와 이름이 가입한 본인이 맞는지 확인해 주세요. 승인하면 본인이 가입할 때 정한 비밀번호로 바로 로그인할 수 있어요.', 'primary'],
  reject: ['가입 거절', '가입을 거절할까요?', '본인이 아닌 사람이 가입했을 때 눌러 주세요. 가입 신청과 비밀번호만 지우고 직원 등록은 남아서, 본인이 같은 사원 번호로 다시 가입할 수 있어요.', 'danger'],
  edit: ['고치기'],
  remove: ['등록 삭제', '등록을 지울까요?', '아직 가입하지 않은 직원이라 남는 기록이 없어요. 필요하면 다시 등록하면 돼요.', 'danger'],
  hand: ['넘기기', '관리자를 넘길까요?', '넘기면 내 관리자 계정은 바로 정지되고 로그아웃돼요. 올린 매뉴얼과 학습 결과는 그대로 남아 새 관리자가 이어서 관리해요. 되돌리려면 새 관리자가 정지를 해제해 주면 돼요.', 'danger'],
}
// 관리자끼리 할 수 있는 일. 내 계정은 넘기기만 된다
const adminActs = (m) => (m.number === Store.company.number ? ['hand'] : m.state === 'on' ? ['stop', 'reset'] : ['open'])
// 넘겨받을 수 있는 관리자: 이용 중이고, 임시 비밀번호를 본인 것으로 바꾼 사람
const heirs = () => adminState.members.filter((m) => m.role === 'admin' && m.state === 'on' && !m.temporary && m.number !== Store.company.number)
const MAX_ROWS = 200 // 한 번에 보여 줄 직원 수. 나머지는 찾기로 본다

const adminState = { q: '', memberFilter: 'all', ask: null, error: '', done: '', busy: false, members: [], logs: [], more: new Set() } // more: 휴대폰에서 펼쳐 둔 직원

// ── 예시 직원 (파일로 열었을 때). 서버와 같은 모양으로 답한다 ──
const SampleMembers = (() => {
  const at = (text) => new Date(text).getTime() / 1000
  const person = (number, name, department, state, joined, last, role = 'learner') => ({ number, name, department, role, state, joined: joined ? at(joined) : null, last: last ? at(last) : null })
  const members = [
    person('admin', 'admin', '', 'on', '2026-12-18T09:00', '2026-12-23T09:12', 'admin'),
    person('manager', 'manager', '', 'on', '2026-12-20T09:00', '2026-12-22T11:20', 'admin'),
    person('00012', '가상다', '생산1팀', 'on', '2026-12-21T10:00', '2026-12-22T17:40'),
    person('00013', '가상까', '생산1팀', 'on', '2026-12-21T10:20', '2026-12-22T08:05'),
    person('00014', '가상따', '생산2팀', 'none'),
    person('00015', '가상라', '생산2팀', 'off', '2026-12-18T13:00', '2026-12-19T10:31'),
    person('00016', '가상마', '품질팀', 'left', '2026-12-18T13:10', '2026-12-18T15:00'),
    person('00017', '가상바', '설비팀', 'wait', '2026-12-23T08:40'),
  ]
  const logs = [{ at: at('2026-12-22T10:05'), who: 'admin', what: '이용 정지', target: '가상라', why: '분실한 사원증 확인 중' }]
  const fail = (message, code) => { throw Object.assign(new Error(message), { code }) }
  const find = (number) => members.find((m) => m.number === String(number).toLowerCase() || m.number === number)
  return {
    async members() { return { members: members.map((m) => ({ ...m })), waiting: members.filter((m) => m.state === 'wait').length, logs: [...logs] } },
    async login(number, password, next) {
      if (password === 'xxxxx') fail('잠시 로그인할 수 없어요. 10분 뒤 다시 시도해 주세요.')
      const m = find(number)
      if (!m || m.state === 'none' || password === 'x') fail('사원 번호 또는 비밀번호가 맞지 않아요.')
      if (m.state === 'wait') fail('가입 신청을 받았어요. 관리자 승인을 기다리고 있어요. 승인되면 로그인할 수 있어요.', 'waiting')
      if (m.state !== 'on') fail('이용이 정지된 계정이에요. 회사 관리자에게 문의해 주세요.', 'off')
      if (m.temporary && !next) fail('임시 비밀번호예요.', 'new_password')
      m.temporary = false
      m.last = Date.now() / 1000
      return { username: m.number, name: m.name, role: m.role }
    },
    async signup({ number }) {
      const m = find(number)
      if (!m || m.role === 'admin') fail('등록되지 않은 사원 번호예요. 번호를 다시 확인해 주세요. 맞는 번호라면 회사 관리자에게 등록을 요청해 주세요.')
      if (m.state === 'left') fail('가입할 수 없는 사원 번호예요. 회사 관리자에게 문의해 주세요.')
      if (m.state !== 'none') fail('이미 가입한 사원 번호예요. 비밀번호를 잊었거나 직접 가입한 적이 없다면 회사 관리자에게 알려 주세요.')
      Object.assign(m, { state: 'wait', joined: Date.now() / 1000 })
      return { username: m.number, name: m.name, waiting: true }
    },
    async addMember({ number, name, department }) {
      if (find(number)) fail('이미 등록된 사원 번호예요.')
      members.push(person(number, name, department, 'none'))
      return { done: `${name} 직원을 등록한 모습이에요. (예시)` }
    },
    async editMember({ number, new_number, name, department }) {
      if (new_number !== number && find(new_number)) fail('이미 쓰고 있는 번호예요. 다른 직원이나 관리자 ID와 같지 않은지 확인해 주세요.')
      Object.assign(find(number), { number: new_number, name, department })
      return { done: `${name} 님의 정보를 고친 모습이에요. (예시)` }
    },
    async addAdmin(id) {
      if (find(id)) fail('이미 있는 관리자 ID이거나 사원 번호와 같아요. 다른 ID로 정해 주세요.')
      members.push({ ...person(id, id, '', 'on', new Date().toISOString(), null, 'admin'), temporary: true })
      return { done: `관리자를 추가한 모습이에요: ${id} (예시)`, password: String('화면 예시 전용') }
    },
    async importMembers(file, approval) {
      if (!approval) return { saved: false, approval: 'sample', count: { insert: 2, update: 0, unchanged: 0 }, departments: ['설비팀'], problems: [], problem_count: 0, mixed_lengths: false, examples: [{ number: '00021', name: '가상가' }, { number: '00022', name: '가상빠' }] }
      if (!find('00021')) members.push(person('00021', '가상가', '생산1팀', 'none'), person('00022', '가상빠', '설비팀', 'none'))
      return { saved: true, done: '직원 2명을 새로 등록한 모습이에요. (예시)' }
    },
    async memberAction(number, action, why) {
      if (action === 'hand') {
        find(Store.company.number).state = 'off'
        return { done: `관리자를 ${number}에게 넘긴 모습이에요. (예시)` }
      }
      const m = find(number), joined = m.joined
      m.state = { stop: 'off', open: 'on', reset: m.state, leave: 'left', back: joined ? 'off' : 'none', approve: 'on', reject: 'none' }[action]
      m.temporary = action === 'reset' || m.temporary
      if (action === 'reject') m.joined = null // 계정을 지워 기록을 남길 대상이 없다
      else if (joined && action !== 'back') logs.unshift({ at: Date.now() / 1000, who: Store.company.manager, what: MEMBER_ASK[action][0], target: m.name, why })
      return { done: `${m.name} 님을 처리한 모습이에요: ${MEMBER_ASK[action][0]} (예시)`, password: action === 'reset' ? String('화면 예시 전용') : '' }
    },
  }
})()
const Members = LIVE ? Api : SampleMembers

async function loadMembers() {
  Object.assign(adminState, await Members.members())
}

function adminPage(title, sub, body, live = false, side = '') {
  return `${header()}<main class="page admin"><div class="title-row"><div><h1>${title}</h1><p class="sub">${sub}</p></div>${side}</div>${live ? '' : NO_API}${body}</main>`
}
function chips(id, now, list) {
  return `<div class="adm-chips" id="${id}">${list.map(([k, t]) => `<button type="button" class="btn small" data-f="${k}" aria-pressed="${now === k}">${t}</button>`).join('')}</div>`
}
function logTable(list) {
  return `<section class="card" id="logs"><h2>처리 기록</h2><div class="table-wrap"><table class="table"><thead><tr><th>일시</th><th>처리한 사람</th><th>한 일</th><th>대상</th><th>사유</th></tr></thead>
    <tbody>${list.map((l) => `<tr><td data-l="일시">${nowLabel(l.at)}</td><td data-l="처리한 사람">${esc(l.who)}</td><td data-l="한 일">${l.what}</td><td data-l="대상">${esc(l.target)}</td><td data-l="사유">${esc(l.why)}</td></tr>`).join('') || `<tr><td colspan="5" class="muted">${adminState.loaded ? '아직 처리한 일이 없어요.' : adminState.error ? '불러오지 못했어요.' : '불러오는 중…'}</td></tr>`}</tbody></table></div></section>`
}
const nowLabel = (seconds) => { const d = seconds ? new Date(seconds * 1000) : new Date(), z = (n) => String(n).padStart(2, '0'); return `${z(d.getMonth() + 1)}.${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}` }

// ── 창: 직원 한 명 처리, 직원 등록, 명단 파일, 임시 비밀번호 ──
function memberDialog() {
  const s = adminState, a = s.ask
  if (!a) return ''
  const error = `<div class="error" id="askError" role="alert">${esc(s.error)}</div>`
  const frame = (title, body, buttons) => `<div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="askTitle"><form class="modal" id="askForm" novalidate>
    <h2 id="askTitle">${title}</h2>${body}<div class="modal-btns">${buttons}</div></form></div>`
  const cancel = '<button class="btn" type="button" id="askCancel" data-esc>취소</button>'
  const ok = (label, tone = 'primary') => `<button class="btn ${tone}" id="askOk" ${s.busy ? 'disabled' : ''}>${label}</button>`
  const who = (m) => `<p>${m.role === 'admin' ? '관리자' : esc(m.name)} · ${esc(m.number)}</p>`
  if (a.kind === 'password') {
    return frame('임시 비밀번호를 전해 주세요', `${who(a.member)}
      <p class="temp-password" id="tempPassword">${esc(a.password)}</p>
      <p class="muted">이 창을 닫으면 다시 볼 수 없어요. 본인에게만 알려 주세요. 처음 로그인할 때 본인이 새 비밀번호를 정해요.</p>`,
    `<button class="btn" type="button" id="copyPassword">복사</button><button class="btn primary" type="button" id="askCancel">전했어요</button>`)
  }
  if (a.kind === 'add' || a.kind === 'edit') {
    const edit = a.kind === 'edit', joined = edit && a.member.state !== 'none'
    const teams = [...new Set(s.members.map((m) => m.department).filter(Boolean))].sort()
    return frame(edit ? '직원 정보 고치기' : '직원 등록', `<p class="muted">${joined ? '이미 가입해서 사원 번호는 바꿀 수 없어요.' : '등록한 직원은 사원 번호로 가입 신청을 하고, 관리자가 승인하면 로그인할 수 있어요.'}</p>
      <label>사원 번호<input id="addNumber" maxlength="64" placeholder="예: 00012 (앞자리 0까지)" autocomplete="off" value="${esc(a.number || '')}"${joined ? ' disabled' : ''}></label>
      <label>이름<input id="addName" maxlength="120" autocomplete="off" value="${esc(a.name || '')}"></label>
      <label>부서<input id="addDepartment" maxlength="64" list="teams" autocomplete="off" value="${esc(a.department || '')}"></label>
      <datalist id="teams">${teams.map((t) => `<option value="${esc(t)}">`).join('')}</datalist>${error}`, cancel + ok(edit ? '저장' : '등록'))
  }
  if (a.kind === 'admin') {
    return frame('관리자 추가', `<p class="muted">매뉴얼과 직원을 함께 관리할 사람이에요. 사원 번호와 다른 관리자 ID를 정하면 임시 비밀번호가 나와요.</p>
      <label>관리자 ID<input id="adminId" maxlength="64" placeholder="예: line2-admin" autocomplete="off" autocapitalize="off" spellcheck="false" value="${esc(a.id || '')}"></label>
      <p class="muted small">영문 소문자로 시작하는 3자 이상이에요. 숫자와 . _ - 도 쓸 수 있어요.</p>${error}`, cancel + ok('추가'))
  }
  if (a.kind === 'hand' && !heirs().length) {
    return frame('넘겨받을 관리자가 없어요', `<p>먼저 "관리자 추가"로 새 담당자의 계정을 만들어 주세요. 새 담당자가 로그인해 비밀번호를 정하면 넘길 수 있어요.</p>`,
      '<button class="btn primary" type="button" id="askCancel" data-esc>확인</button>')
  }
  if (a.kind === 'import') return frame('명단 파일 올리기', importBody(a) + error, cancel + (a.check?.approval ? ok(a.check.count.insert + a.check.count.update ? `${a.check.count.insert + a.check.count.update}명 저장` : '저장') : ''))
  if (a.kind === 'remove' && s.can_remove === false) {
    return frame('이 서버에서는 지울 수 없어요', `${who(a.member)}<p>회사 데이터베이스를 쓰는 서버라서 화면에서는 직원 등록을 지울 수 없어요. 그만둔 직원이면 "퇴사 처리"를, 번호나 이름이 틀렸다면 "고치기"를 눌러 주세요.</p>`,
      '<button class="btn primary" type="button" id="askCancel" data-esc>확인</button>')
  }
  const [label, title, text, tone] = MEMBER_ASK[a.kind]
  return frame(title, `${who(a.member)}<p class="muted">${text}</p>
    ${a.kind === 'hand' ? `<label>넘겨받을 관리자<select id="heir">${heirs().map((m) => `<option ${a.heir === m.number ? 'selected' : ''}>${esc(m.number)}</option>`).join('')}</select></label>` : ''}
    ${['remove', 'reject'].includes(a.kind) ? '' : `<label>${a.kind === 'approve' ? '메모 (선택, 처리 기록에 남아요)' : `사유 (필수${a.member.joined && a.kind !== 'back' ? ', 처리 기록에 남아요' : ''})`}<input id="why" maxlength="90" autocomplete="off" value="${esc(a.why || '')}"></label>`}${error}`, cancel + ok(label, tone))
}

function importBody(a) {
  const c = a.check
  const pick = `<label class="btn" for="importFile">${a.file ? '다른 파일 고르기' : 'CSV 파일 고르기'}</label><input type="file" id="importFile" accept=".csv,text/csv" class="hidden-file">`
  const guide = `<p class="muted">엑셀 첫 줄에 <b>사원 번호, 이름, 부서</b>를 적고 "CSV UTF-8"로 저장해 올려 주세요. <button class="link" type="button" id="template">양식 받기</button></p>`
  if (!c) return `${guide}<div class="import-pick">${pick}${busyText()}</div>`
  if (c.problem_count) {
    return `<p><b>${esc(a.file.name)}</b></p><div class="notice red small">고쳐야 할 곳이 ${c.problem_count}개 있어요. 아직 아무것도 저장하지 않았어요.</div>
      <ul class="import-list small">${c.problems.map((p) => `<li>${p.line}번째 줄 · ${esc(p.reason)}</li>`).join('')}</ul><div class="import-pick">${pick}</div>`
  }
  return `<p><b>${esc(a.file.name)}</b></p>
    <ul class="import-list"><li>새로 등록 <b>${c.count.insert}명</b></li><li>이름이나 부서 바꾸기 <b>${c.count.update}명</b></li><li>그대로 <b>${c.count.unchanged}명</b></li>
    ${c.departments.length ? `<li>새 부서 <b>${c.departments.map(esc).join(', ')}</b></li>` : ''}</ul>
    ${c.updates?.length ? `<div class="notice orange small" id="importUpdates"><strong>정보가 바뀌는 직원이에요. 다른 사람과 번호가 바뀌지 않았는지 확인해 주세요.</strong>
      <ul>${c.updates.map((u) => `<li>${esc(u.number)} ${u.name[0] === u.name[1] ? esc(u.name[0]) : `이름 <b>${esc(u.name[0])} → ${esc(u.name[1])}</b>`}${u.department[0] === u.department[1] ? '' : ` · 부서 ${esc(u.department[0])} → ${esc(u.department[1])}`}</li>`).join('')}</ul></div>` : ''}
    ${c.examples.length ? `<p class="muted small">예: ${c.examples.map((e) => `${esc(e.number)} ${esc(e.name)}`).join(' · ')}</p>` : ''}
    ${c.mixed_lengths ? '<div class="notice orange small">사원 번호의 자릿수가 서로 달라요. 엑셀에서 앞자리 0이 빠지지 않았는지 확인해 주세요.</div>' : ''}
    <p class="muted small">파일에 없는 직원은 그대로 남아요. 퇴사한 직원은 목록에서 따로 처리해 주세요.</p><div class="import-pick">${pick}</div>`
}
const busyText = () => (adminState.busy ? '<span class="muted small" role="status">확인하는 중…</span>' : '')

// 숫자로만 된 사원 번호에서 가장 많은 자릿수. 앞의 0이 빠진 번호를 찾을 때 쓴다
function usualLength(members) {
  const count = {}
  for (const m of members) if (m.role !== 'admin' && /^\d+$/.test(m.number)) count[m.number.length] = (count[m.number.length] || 0) + 1
  return Number(Object.keys(count).sort((a, b) => count[b] - count[a])[0] || 0)
}

// 표 안쪽만 따로 그린다. 검색 칸을 다시 그리면 한글 입력이 중간에 끊긴다.
function memberRows() {
  const s = adminState, q = s.q.trim().toLowerCase()
  const rows = s.members.filter((m) => `${m.name} ${m.number} ${m.department}`.toLowerCase().includes(q) && (s.memberFilter === 'all' || s.memberFilter === m.state))
  const button = (m, kind) => `<button class="link" type="button" data-ask="${kind}" data-n="${esc(m.number)}" aria-label="${esc(m.name)} ${MEMBER_ASK[kind][0]}">${MEMBER_ASK[kind][0]}</button>`
  const empty = !s.loaded ? (s.error ? '불러오지 못했어요.' : '불러오는 중…') : q ? '맞는 직원이 없어요. 이름, 사원 번호, 부서를 다시 확인해 주세요.' : '이 상태인 직원이 없어요.'
  return rows.slice(0, MAX_ROWS).map((m) => `<tr class="${s.more.has(m.number) ? 'open' : ''}"><td data-l="사원 번호">${esc(m.number)}</td><td data-l="이름"><strong>${m.role === 'admin' ? `관리자${m.number === Store.company.number ? ' (나)' : ''}` : esc(m.name)}</strong></td><td data-l="부서">${esc(m.department) || '-'}</td>
        <td data-l="가입일">${m.joined ? ymd(m.joined) : '-'}</td><td data-l="마지막 로그인">${m.last ? nowLabel(m.last) : '-'}</td>
        <td data-l="상태"><span class="badge ${MEMBER_STATE[m.state][1]}">${MEMBER_STATE[m.state][0]}</span><button class="link more" type="button" data-more="${esc(m.number)}" aria-expanded="${s.more.has(m.number)}" aria-label="${esc(m.name)} 자세히">${s.more.has(m.number) ? '접기' : '펼치기'}</button></td>
        <td data-l="관리"><span class="adm-act">${(m.role === 'admin' ? adminActs(m) : MEMBER_ACTS[m.state]).map((kind) => button(m, kind)).join('')}</span></td></tr>`).join('')
    + (rows.length > MAX_ROWS ? `<tr><td colspan="7" class="muted">${rows.length}명 중 ${MAX_ROWS}명만 보여요. 직원 찾기로 좁혀 주세요.</td></tr>` : '')
    || `<tr><td colspan="7" class="muted">${empty}</td></tr>`
}

Pages['/admin/members'] = {
  title: '직원 관리',
  render() {
    const s = adminState, n = (k) => s.members.filter((m) => m.state === k).length
    const people = s.members.filter((m) => m.role !== 'admin').length
    return adminPage('직원 관리', '직원을 등록하면 사원 번호로 가입 신청을 하고, 관리자가 승인하면 로그인할 수 있어요.', `
      ${s.done ? `<div class="notice green small" role="status">${esc(s.done)}</div>` : ''}
      ${s.error && !s.ask ? `<div class="notice red small" role="alert">${esc(s.error)}</div>` : ''}
      ${n('wait') ? `<div class="notice orange small" id="waitingNote" role="status"><strong>가입 승인을 기다리는 직원이 ${n('wait')}명 있어요.</strong> 사원 번호와 이름이 본인이 맞는지 확인하고 승인해 주세요.${s.memberFilter === 'wait' ? '' : ' <button class="link" type="button" id="showWaiting">승인 대기만 보기</button>'}</div>` : ''}
      ${s.loaded && !people ? '<div class="notice orange small" id="noPeople">아직 등록한 직원이 없어요. 직원을 등록해야 가입할 수 있어요.</div>' : ''}
      <div class="adm-bar"><label class="adm-search">직원 찾기<input id="q" type="search" placeholder="이름, 사원 번호, 부서" value="${esc(s.q)}"></label>
      ${chips('memberFilter', s.memberFilter, [['all', `전체 ${s.members.length}`], ...Object.keys(MEMBER_STATE).map((k) => [k, `${MEMBER_STATE[k][0]} ${n(k)}`])])}</div>
      <div class="table-wrap" id="memberTable"><table class="table"><thead><tr><th>사원 번호</th><th>이름</th><th>부서</th><th>가입일</th><th>마지막 로그인</th><th>상태</th><th>관리</th></tr></thead>
      <tbody>${memberRows()}</tbody></table></div>
      ${logTable(s.logs)}${memberDialog()}`, LIVE, `<div class="adm-new"><button class="btn" type="button" id="importOpen">명단 파일 올리기</button><button class="btn" type="button" id="adminOpen">관리자 추가</button><button class="btn primary" type="button" id="addOpen">+ 직원 등록</button></div>`)
  },
  async mount() {
    // 화면을 열 때마다 목록을 새로 받는다. 화면 안에서 다시 그릴 때는 redraw만 부른다
    Object.assign(adminState, { ask: null, done: '', error: '', busy: false })
    this.bind()
    try { await loadMembers(); adminState.loaded = true } catch (err) { adminState.error = err.message }
    this.redraw()
  },
  redraw() {
    if (location.hash !== '#/admin/members') return
    const keep = document.activeElement?.id
    document.getElementById('app').innerHTML = this.render()
    this.bind()
    const el = adminState.ask ? (keep && document.getElementById(keep)) || document.querySelector('#askForm input:not([type=file]):not(:disabled), #askForm .btn') : null
    if (el) el.focus()
    else if (this.from) { document.querySelector(this.from)?.focus(); this.from = '' } // 창을 닫으면 누른 버튼으로 돌아간다
  },
  bind() {
    bindLogout()
    const s = adminState, $ = (id) => document.getElementById(id)
    const redraw = () => this.redraw()
    const open = (ask) => { this.from = ask.member ? `[data-ask="${ask.kind}"][data-n="${CSS.escape(ask.member.number)}"]` : `#${ask.kind}Open`; Object.assign(s, { ask, error: '', done: '', busy: false }); redraw() }
    const bindRows = () => {
      document.querySelectorAll('[data-ask]').forEach((b) => (b.onclick = () => {
        const member = s.members.find((m) => m.number === b.dataset.n)
        open({ kind: b.dataset.ask, member, ...(b.dataset.ask === 'edit' && { number: member.number, name: member.name, department: member.department }) })
      }))
      document.querySelectorAll('[data-more]').forEach((b) => (b.onclick = () => {
        const on = !s.more.has(b.dataset.more)
        s.more[on ? 'add' : 'delete'](b.dataset.more)
        b.closest('tr').classList.toggle('open', on)
        b.setAttribute('aria-expanded', on)
        b.textContent = on ? '접기' : '펼치기'
      }))
    }
    $('q').oninput = (e) => { s.q = e.target.value; document.querySelector('#memberTable tbody').innerHTML = memberRows(); bindRows() }
    document.querySelectorAll('#memberFilter [data-f]').forEach((b) => (b.onclick = () => { s.memberFilter = b.dataset.f; redraw() }))
    if ($('showWaiting')) $('showWaiting').onclick = () => { s.memberFilter = 'wait'; redraw() }
    $('addOpen').onclick = () => open({ kind: 'add' })
    $('importOpen').onclick = () => open({ kind: 'import' })
    $('adminOpen').onclick = () => open({ kind: 'admin' })
    bindRows()
    const a = s.ask
    if (!a) return

    $('askCancel').onclick = () => { s.ask = null; s.error = ''; redraw() }
    // 서버에 보내고, 되면 창을 닫고 목록을 새로 받는다. 안 되면 창에 이유를 보여 준다
    const send = async (work) => {
      s.busy = true; s.error = ''; redraw()
      try {
        const got = await work()
        if (a.kind === 'hand') {
          return endSession(got.done)
        }
        s.ask = got.password ? { kind: 'password', member: a.member, password: got.password } : null
        s.done = got.done
        await loadMembers().catch(() => {})
      } catch (err) { s.error = err.message; if (a.kind === 'import') a.check = null }
      s.busy = false
      redraw()
    }
    const fail = (text, id) => { $('askError').textContent = text; $(id)?.focus() }
    $('askForm').onsubmit = (e) => {
      e.preventDefault()
      if (s.busy) return
      if (a.kind === 'add' || a.kind === 'edit') {
        Object.assign(a, { number: $('addNumber').value.trim(), name: $('addName').value.trim(), department: $('addDepartment').value.trim() })
        const blank = [['number', 'addNumber'], ['name', 'addName'], ['department', 'addDepartment']].find(([key]) => !a[key])
        if (blank) return fail('사원 번호, 이름, 부서를 모두 적어 주세요.', blank[1])
        const usual = usualLength(s.members.filter((m) => m !== a.member))
        if (a.number !== a.member?.number && a.sure !== a.number && /^\d+$/.test(a.number) && a.number.length < usual) {
          a.sure = a.number // 맞는 번호면 한 번 더 눌러 등록한다
          return fail(`다른 직원의 번호는 ${usual}자리인데 ${a.number.length}자리예요. 앞의 0이 빠지지 않았나요? 이 번호가 맞으면 한 번 더 눌러 주세요.`, 'addNumber')
        }
        if (a.kind === 'edit') return send(() => Members.editMember({ number: a.member.number, new_number: a.number, name: a.name, department: a.department }))
        return send(() => Members.addMember({ number: a.number, name: a.name, department: a.department }))
      }
      if (a.kind === 'admin') {
        a.id = $('adminId').value.trim().toLowerCase()
        if (!/^[a-z][a-z0-9_.-]{2,63}$/.test(a.id)) return fail('영문 소문자로 시작하는 3자 이상으로 적어 주세요. 영문, 숫자, . _ - 만 쓸 수 있어요.', 'adminId')
        a.member = { number: a.id, name: a.id, role: 'admin' }
        return send(() => Members.addAdmin(a.id))
      }
      if (a.kind === 'import') return a.check?.approval && send(() => Members.importMembers(a.file, a.check.approval))
      if (a.kind === 'password') return
      if (a.kind === 'remove' || a.kind === 'reject') return send(() => Members.memberAction(a.member.number, a.kind, ''))
      if (!$('why')) return
      a.why = $('why').value.trim()
      a.heir = $('heir')?.value
      if (!a.why && a.kind !== 'approve') return fail('사유를 적어 주세요.', 'why')
      send(() => Members.memberAction(a.heir || a.member.number, a.kind, a.why))
    }
    if ($('copyPassword')) $('copyPassword').onclick = async () => {
      const done = await copyText(a.password)
      if ($('copyPassword')) $('copyPassword').textContent = done ? '✓ 복사했어요' : '직접 옮겨 적어 주세요'
    }
    if ($('template')) $('template').onclick = () => {
      // 맨 앞의 표시(BOM)가 있어야 엑셀이 한글을 바르게 연다
      const link = Object.assign(document.createElement('a'), { download: '직원 명단 양식.csv', href: URL.createObjectURL(new Blob(['\ufeff사원 번호,이름,부서\r\n'], { type: 'text/csv' })) })
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    }
    if ($('importFile')) $('importFile').onchange = async (e) => {
      if (!e.target.files[0]) return
      if (/\.(xlsx?|xlsm|xlsb)$/i.test(e.target.files[0].name)) {
        Object.assign(a, { file: null, check: null })
        s.error = '엑셀 파일은 그대로 올릴 수 없어요. 엑셀에서 "다른 이름으로 저장"을 누르고 파일 형식을 "CSV UTF-8"로 골라 저장한 뒤 그 파일을 올려 주세요.'
        return redraw()
      }
      Object.assign(a, { file: e.target.files[0], check: null }); s.error = ''; s.busy = true; redraw()
      try { a.check = await Members.importMembers(a.file) } catch (err) { s.error = err.message }
      s.busy = false
      if (s.ask === a) redraw()
    }
  },
}

// ── 서버 상태 ──
const SAMPLE_STATUS = {
  checked: new Date('2026-12-23T09:30').getTime() / 1000, disk: { total: 100e9, free: 18e9, percent: 82, files: 6.4e9, busy: 80, full: 95 },
  database: { version: '17.12', size: 48e6, milliseconds: 2, own: true }, llm: { connected: false, manuals: 2, courses: 0 }, addresses: ['http://192.168.0.10:8000'],
  backup: { last: new Date('2026-12-23T09:00').getTime() / 1000, count: 5, missing: 0, folder: '예시 백업', apart: true, problem: '', keep: 14 },
}
// 윈도우 탐색기와 같은 값이 나오게 1024 단위로 센다
const sizeLabel = (bytes) => (bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)}GB` : `${(bytes / 1024 ** 2).toFixed(1)}MB`)
const serverState = { now: null, error: '', down: false }

function serverCards({ disk, database, llm, addresses, backup }) {
  const card = (id, title, tone, state, body) => `<section class="card" id="${id}"><div class="row-between"><h2>${title}</h2><span class="badge ${tone}">${state}</span></div>${body}</section>`
  const diskState = disk.percent >= disk.full ? ['red', '가득 참'] : disk.percent >= disk.busy ? ['orange', '확인 필요'] : ['green', '여유 있음']
  const waiting = [llm.manuals && `매뉴얼 정리 ${llm.manuals}개`, llm.courses && `교육 자료 ${llm.courses}개`].filter(Boolean).join(', ')
  return card('disk', '저장 공간', ...diskState, `<div class="bar"><div data-w="${Math.min(disk.percent, 100)}%"></div></div>
      <p>${sizeLabel(disk.total)} 중 ${sizeLabel(disk.total - disk.free)} 사용 (${disk.percent}%) · ${sizeLabel(disk.free)} 남음</p><p>WI-Sync의 PDF와 영상 ${sizeLabel(disk.files)}</p>
      <p class="muted small">서버 PC의 디스크 전체 기준이에요. ${disk.full}%를 넘으면 새로 올릴 수 없어요. 공간이 모자라면 서버 담당자에게 알려 주세요. 매뉴얼을 지워도 학습 기록을 증명할 PDF와 영상은 남아서 공간이 줄지 않아요.</p>`)
    + card('db', '데이터베이스', 'green', '연결됨', `<p>PostgreSQL ${esc(database.version)} · 응답 ${database.milliseconds < 1 ? '1ms 미만' : `${database.milliseconds}ms`} · 저장한 크기 ${sizeLabel(database.size)}</p>
      <p class="muted small">${database.own ? '이 서버 PC에 저장해요.' : '회사의 데이터베이스에 저장해요. 백업은 데이터베이스 담당자에게 확인해 주세요.'}</p>`)
    + (backup ? card('backup', '자동 백업', ...(backup.problem ? ['red', '백업 못 함'] : !backup.last ? ['gray', '준비 중'] : backup.apart && !backup.missing ? ['green', '백업됨'] : ['orange', '확인 필요']), `
      ${backup.problem ? `<p>${esc(backup.problem)}</p>` : ''}<p>${backup.last ? `마지막 백업 ${nowLabel(backup.last)} · ${backup.count}개 보관 중` : '아직 백업이 없어요.'}</p><p class="server-address">${esc(backup.folder)}</p>
      ${backup.missing ? `<p>PDF나 영상 ${backup.missing}개를 찾지 못해 백업에 넣지 못했어요. 서버 담당자에게 알려 주세요.</p>` : ''}
      <p class="muted small">${backup.apart ? '' : '서버와 같은 디스크에 있어서 디스크가 고장 나면 함께 사라져요. USB나 다른 디스크의 폴더로 바꿔 주세요. '}서버가 켜져 있으면 하루에 한 번 데이터베이스와 PDF·영상을 함께 백업하고, 최근 ${backup.keep}개를 남겨요.</p>`) : '')
    + card('model', 'AI 연결', llm.problem ? 'red' : llm.connected ? 'green' : 'gray', llm.problem ? '쓸 수 없음' : llm.connected ? '연결됨' : '연결 대기', `${llm.problem ? `<p>${esc(llm.problem)}</p>` : ''}<p>${waiting ? `기다리거나 만드는 중: ${waiting}` : '기다리는 매뉴얼이 없어요.'}</p>
      <p class="muted small">${llm.problem ? '게시한 자료의 학습은 지금도 돼요.' : llm.connected ? (llm.content ? '매뉴얼 정리와 영상·퀴즈 만들기를 할 수 있어요.' : '매뉴얼 정리를 할 수 있어요. 영상·퀴즈 만들기는 아직 연결되지 않았어요.') : '연결되면 올려 둔 매뉴얼을 이어서 정리해요. 게시한 자료의 학습은 지금도 돼요.'}</p>`)
    + card('address', '접속 주소', addresses.length ? 'green' : 'gray', addresses.length ? '다른 기기도 접속' : '이 PC에서만',
      addresses.length ? `${addresses.map((one) => `<p class="server-address"><strong>${esc(one)}</strong> <button class="link" type="button" data-copy="${esc(one)}">복사</button></p>`).join('')}
      <p class="muted small">같은 와이파이의 PC와 휴대폰에서 열 수 있어요. 열리지 않으면 서버 PC의 윈도우 방화벽에서 Python을 허용했는지 확인해 주세요.</p>`
        : '<p class="muted small">다른 PC나 휴대폰에서도 열려면 서버의 자료 폴더에 있는 .env에 WISYNC_HOST=0.0.0.0을 적고 서버를 다시 켜 주세요.</p>')
}

Pages['/admin/server'] = {
  title: '서버 상태',
  render() {
    const s = serverState
    return adminPage('서버 상태', '저장 공간과 연결 상태를 확인해요.', `
      <div class="adm-bar"><span class="muted small" id="checked" role="status">${s.now ? `마지막 확인 ${nowLabel(s.now.checked)}` : s.error ? '' : '확인하는 중…'}</span><button class="btn" id="again" type="button">다시 확인</button></div>
      ${s.error ? `<div class="notice red small" role="alert" id="serverError">${esc(s.error)}${s.down ? ' 끊긴 동안에는 로그인과 저장이 모두 멈춰요.' : ''}</div>` : ''}
      ${s.now ? `<div class="adm-grid">${serverCards(s.now)}</div>` : ''}`, LIVE)
  },
  async mount() {
    Object.assign(serverState, { now: null, error: '' })
    this.bind()
    await this.check()
  },
  async check() {
    try {
      const now = LIVE ? await Api.status() : { ...SAMPLE_STATUS, checked: serverState.now ? Date.now() / 1000 : SAMPLE_STATUS.checked }
      Object.assign(serverState, { now, error: '' })
    } catch (err) {
      Object.assign(serverState, { now: null, down: err.status === 503, error: err.status ? err.message : '서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.' })
    }
    if (location.hash !== '#/admin/server') return
    document.getElementById('app').innerHTML = this.render()
    document.querySelectorAll('[data-w]').forEach((el) => (el.style.width = el.dataset.w))
    this.bind()
  },
  bind() {
    bindLogout()
    const again = document.getElementById('again')
    again.onclick = () => { again.disabled = true; this.check() }
    document.querySelectorAll('[data-copy]').forEach((b) => (b.onclick = async () => { b.textContent = (await copyText(b.dataset.copy)) ? '✓ 복사했어요' : '직접 옮겨 적어 주세요' }))
  },
}
