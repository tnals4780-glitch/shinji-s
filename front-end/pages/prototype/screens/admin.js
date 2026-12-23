// ADM_MEMBER_01 회원 관리 · ADM_JOB_01 변환 작업 현황 · ADM_SERVER_01 서버 상태
// 서버 관리자 계정(role: server_admin)으로 로그인했을 때만 열린다. 아직 서버 기능이 없어 예시 값으로 그린다.
// 지금 서버에는 server_admin 역할이 없어서, 서버에 연결하면(LIVE) 기존 admin 계정에도 보여 준다. 역할이 생기면 그 조건을 지운다.
// 회사 매뉴얼 내용은 보여 주지 않고 작업 이름과 상태만 보여 준다.
const ADMIN_TABS = [['/admin/members', '회원 관리'], ['/admin/jobs', '변환 작업 현황'], ['/admin/server', '서버 상태']]
const NO_API = '<div class="notice orange small" id="noApi"><b>서버 기능 없음</b> · 화면만 먼저 만들었어요. 아래 내용은 예시이고, 버튼을 눌러도 서버에는 반영되지 않아요.' + (LIVE ? ' 서버 관리자 계정도 아직 없어서 기존 관리자(admin) 계정에 보여 드려요.' : '') + '</div>'
const isServerAdmin = () => Store.company?.role === 'server_admin' || (LIVE && Store.company?.role === 'admin')

const adminState = {
  q: '', memberFilter: 'all', jobFilter: 'all', ask: null, error: '', done: '',
  members: [
    { name: '김민수', email: 'minsu.kim@example.com', joined: '2026.12.20', verified: true, last: '12.23 09:12', on: true },
    { name: '이영희', email: 'yh.lee@example.com', joined: '2026.12.21', verified: true, last: '12.22 17:40', on: true },
    { name: '박철수', email: 'cs.park@example.com', joined: '2026.12.22', verified: false, last: '12.22 14:05', on: true },
    { name: '정하늘', email: 'sky.jung@example.com', joined: '2026.12.18', verified: true, last: '12.19 10:31', on: false },
  ],
  jobs: [
    { name: '배전반 결선 작업지침서', rev: 'Rev.4', who: '김민수', at: '12.23 09:20', state: 'run', label: '변환 중 45%', why: '' },
    { name: '분전함 점검 작업지침서', rev: 'Rev.1', who: '이영희', at: '12.23 09:24', state: 'wait', label: '대기 · 앞에 1개', why: '' },
    { name: '모터 정렬 작업지침서', rev: 'Rev.2', who: '박철수', at: '12.22 16:02', state: 'fail', label: '변환 실패', why: '글자를 읽을 수 없는 스캔본', retry: false },
    { name: '절연 커버 장착 작업지침서', rev: 'Rev.1', who: '김민수', at: '12.22 15:30', state: 'fail', label: '생성 실패', why: 'AI 모델 응답 시간 초과', retry: true },
    { name: '판넬 조립 작업지침서', rev: 'Rev.3', who: '이영희', at: '12.22 11:15', state: 'done', label: '끝남', why: '' },
  ],
  logs: [
    { at: '12.22 10:05', who: 'server-admin', what: '이용 정지', target: '정하늘', why: '퇴사로 계정 사용 중지' },
    { at: '12.21 13:20', who: 'server-admin', what: '재설정 메일', target: '이영희', why: '비밀번호 분실 문의' },
  ],
}

function adminPage(title, sub, body) {
  if (!isServerAdmin()) return `${header()}<main class="page narrow"><h1>서버 관리자만 볼 수 있어요</h1><p class="sub">서버 관리자 계정으로 로그인해 주세요.</p><a class="btn" href="#/home">변환 작업으로</a></main>`
  return `${header()}<main class="page admin">
    <nav class="adm-tabs" aria-label="서버 관리 메뉴">${ADMIN_TABS.map(([p, t]) => `<a href="#${p}"${location.hash === '#' + p ? ' class="on" aria-current="page"' : ''}>${t}</a>`).join('')}</nav>
    <h1>${title}</h1><p class="sub">${sub}</p>${NO_API}${body}</main>`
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
    stop: ['이용을 정지할까요?', '정지하면 바로 로그아웃되고 다시 로그인할 수 없어요. 올린 작업은 보관 기간대로 지워져요.', '이용 정지', 'danger'],
    open: ['정지를 해제할까요?', '해제하면 쓰던 비밀번호로 다시 로그인할 수 있어요.', '정지 해제', 'primary'],
    mail: ['재설정 메일을 보낼까요?', '가입한 이메일로 30분 동안 쓸 수 있는 링크를 보내요. 관리자는 비밀번호를 볼 수 없어요.', '메일 보내기', 'primary'],
  }[a.kind]
  return `<div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="askTitle"><div class="modal">
    <h2 id="askTitle">${T[0]}</h2><p>${esc(m.name)} · ${esc(m.email)}</p><p class="muted">${T[1]}</p>
    <label>사유 (필수, 처리 기록에 남아요)<input id="why" maxlength="100"></label><div class="error" role="alert">${adminState.error}</div>
    <div class="modal-btns"><button class="btn" id="askCancel">취소</button><button class="btn ${T[3]}" id="askOk">${T[2]}</button></div></div></div>`
}
const nowLabel = () => { const d = new Date(), z = (n) => String(n).padStart(2, '0'); return `${z(d.getMonth() + 1)}.${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}` }

// 표 안쪽만 따로 그린다. 검색 칸을 다시 그리면 한글 입력이 중간에 끊긴다.
function memberRows() {
  const s = adminState, q = s.q.trim().toLowerCase()
  const rows = s.members.map((m, i) => ({ ...m, i })).filter((m) => (m.name + ' ' + m.email).toLowerCase().includes(q) &&
    (s.memberFilter === 'all' || (s.memberFilter === 'on') === m.on))
  return rows.map((m) => `<tr><td data-l="이름"><strong>${esc(m.name)}</strong></td><td data-l="이메일">${esc(m.email)}</td><td data-l="가입일">${m.joined}</td><td data-l="이메일 인증">${m.verified ? '완료' : '안 함'}</td><td data-l="마지막 로그인">${m.last}</td>
        <td data-l="상태"><span class="badge ${m.on ? 'green' : 'red'}">${m.on ? '이용 중' : '정지'}</span></td>
        <td data-l="관리"><span class="adm-act"><button class="link" data-ask="${m.on ? 'stop' : 'open'}" data-i="${m.i}" aria-label="${esc(m.name)} ${m.on ? '이용 정지' : '정지 해제'}">${m.on ? '이용 정지' : '정지 해제'}</button><button class="link" data-ask="mail" data-i="${m.i}" aria-label="${esc(m.name)} 재설정 메일">재설정 메일</button></span></td></tr>`).join('') || '<tr><td colspan="7">맞는 회원이 없어요. 이름이나 이메일을 다시 확인해 주세요.</td></tr>'
}

Pages['/admin/members'] = {
  title: '회원 관리',
  render() {
    const s = adminState
    return adminPage('회원 관리', '가입한 회원을 찾고, 이용을 정지하거나 비밀번호 재설정 메일을 보내요.', `
      <div class="adm-bar"><label class="adm-search">회원 찾기<input id="q" type="search" placeholder="이름 또는 이메일" value="${esc(s.q)}"></label>
      ${chips('memberFilter', s.memberFilter, [['all', `전체 ${s.members.length}`], ['on', `이용 중 ${s.members.filter((m) => m.on).length}`], ['off', `정지 ${s.members.filter((m) => !m.on).length}`]])}</div>
      ${s.done ? `<div class="notice green small" role="status">${esc(s.done)}</div>` : ''}
      <div class="table-wrap" id="memberTable"><table class="table"><thead><tr><th>이름</th><th>이메일</th><th>가입일</th><th>이메일 인증</th><th>마지막 로그인</th><th>상태</th><th>관리</th></tr></thead>
      <tbody>${memberRows()}</tbody></table></div>
      ${logTable(s.logs.filter((l) => l.what !== '다시 시도'))}${askBox()}`)
  },
  mount() {
    bindLogout(); if (!isServerAdmin()) return
    const s = adminState, $ = (id) => document.getElementById(id)
    $('q').oninput = (e) => { s.q = e.target.value; document.querySelector('#memberTable tbody').innerHTML = memberRows(); bindRows() }
    document.querySelectorAll('#memberFilter [data-f]').forEach((b) => (b.onclick = () => { s.memberFilter = b.dataset.f; render() }))
    const bindRows = () => document.querySelectorAll('[data-ask]').forEach((b) => (b.onclick = () => { s.ask = { kind: b.dataset.ask, i: Number(b.dataset.i) }; s.error = ''; s.done = ''; render(); $('why').focus() }))
    bindRows()
    if (!s.ask) return
    $('askCancel').onclick = () => { s.ask = null; render() }
    $('askOk').onclick = () => {
      const why = $('why').value.trim()
      if (!why) { s.error = '사유를 적어 주세요.'; render(); return document.getElementById('why').focus() }
      const m = s.members[s.ask.i], what = { stop: '이용 정지', open: '정지 해제', mail: '재설정 메일' }[s.ask.kind]
      if (s.ask.kind !== 'mail') m.on = s.ask.kind === 'open'
      s.logs.unshift({ at: nowLabel(), who: Store.company.manager, what, target: m.name, why }); s.ask = null
      s.done = `${m.name} · ${what} 처리한 모습이에요. (예시, 서버에는 반영되지 않아요)`; render()
    }
  },
}

Pages['/admin/jobs'] = {
  title: '변환 작업 현황',
  render() {
    const s = adminState, n = (k) => s.jobs.filter((j) => j.state === k).length
    const tone = { wait: 'gray', run: 'blue', fail: 'red', done: 'green' }
    const rows = s.jobs.map((j, i) => ({ ...j, i })).filter((j) => s.jobFilter === 'all' || j.state === s.jobFilter)
    return adminPage('변환 작업 현황', '모든 회원의 작업이 어디까지 됐는지 봐요. 매뉴얼 내용은 보이지 않고 작업 이름과 상태만 나와요.', `
      <div class="summary" id="jobSummary">${[['대기', 'wait'], ['변환 중', 'run'], ['실패', 'fail'], ['오늘 끝남', 'done']].map(([t, k]) => `<div class="card"><span class="muted small">${t}</span><strong class="huge">${n(k)}</strong></div>`).join('')}</div>
      ${chips('jobFilter', s.jobFilter, [['all', '전체'], ['wait', '대기'], ['run', '변환 중'], ['fail', '실패'], ['done', '끝남']])}
      ${s.done ? `<div class="notice green small" role="status">${esc(s.done)}</div>` : ''}
      <div class="table-wrap" id="jobTable"><table class="table"><thead><tr><th>작업 이름</th><th>회원</th><th>올린 때</th><th>상태</th><th>실패 이유</th><th>관리</th></tr></thead>
      <tbody>${rows.map((j) => `<tr><td data-l="작업 이름"><span><strong>${esc(j.name)}</strong> ${j.rev}</span></td><td data-l="회원">${esc(j.who)}</td><td data-l="올린 때">${j.at}</td><td data-l="상태"><span class="badge ${tone[j.state]}">${j.label}</span></td>
        <td data-l="실패 이유">${esc(j.why) || '-'}</td><td data-l="관리">${j.state !== 'fail' ? '-' : j.retry ? `<button class="link" data-retry="${j.i}">다시 시도</button>` : '<span class="muted small">회원이 새 PDF로 올려야 해요</span>'}</td></tr>`).join('') || '<tr><td colspan="6">이 상태인 작업이 없어요.</td></tr>'}</tbody></table></div>
      ${s.logs.some((l) => l.what === '다시 시도') ? logTable(s.logs.filter((l) => l.what === '다시 시도')) : ''}`)
  },
  mount() {
    bindLogout(); if (!isServerAdmin()) return
    const s = adminState
    document.querySelectorAll('#jobFilter [data-f]').forEach((b) => (b.onclick = () => { s.jobFilter = b.dataset.f; render() }))
    document.querySelectorAll('[data-retry]').forEach((b) => (b.onclick = () => {
      const j = s.jobs[Number(b.dataset.retry)]
      Object.assign(j, { state: 'wait', label: '대기 · 앞에 2개', why: '' })
      s.logs.unshift({ at: nowLabel(), who: Store.company.manager, what: '다시 시도', target: j.name, why: '-' })
      s.done = `${j.name} 작업을 다시 대기 줄에 넣은 모습이에요. (예시, 서버에는 반영되지 않아요)`; render()
    }))
  },
}

Pages['/admin/server'] = {
  title: '서버 상태',
  render() {
    const card = (id, t, tone, state, body) => `<section class="card" id="${id}"><div class="row-between"><h2>${t}</h2><span class="badge ${LIVE ? 'gray' : tone}">${LIVE ? `예시 · ${state}` : state}</span></div>${body}</section>`
    return adminPage('서버 상태', '저장 공간과 연결, 자동 삭제가 잘 되는지 한 화면에서 확인해요.', `
      <div class="adm-bar"><span class="muted small" id="checked">마지막 확인 12.23 09:30</span><button class="btn" id="again" type="button">다시 확인</button></div>
      <div class="adm-grid">
      ${card('disk', '저장 공간', 'orange', '확인 필요', '<div class="bar"><div data-w="82%"></div></div><p>100GB 중 82GB 사용 · 18GB 남음</p><p class="muted small">80%를 넘으면 노란 표시, 95%를 넘으면 새 업로드를 막아요.</p>')}
      ${card('model', 'AI 모델', 'green', '연결됨', '<p>응답 1.8초</p><p class="muted small">끊기면 새 작업은 대기 줄에서 기다려요.</p>')}
      ${card('db', '데이터베이스', 'green', '연결됨', '<p>마지막 백업 12.23 03:00</p><p class="muted small">끊기면 로그인과 저장이 모두 멈춰요.</p>')}
      ${card('sweep', '7일 자동 삭제', 'green', '켜짐', '<p>마지막 실행 12.23 09:20 · 2개 삭제</p><p class="muted small">10분마다 실행해요. 30분 넘게 실행되지 않으면 빨간 표시로 바뀌어요.</p>')}
      </div>`)
  },
  mount() {
    bindLogout(); if (!isServerAdmin()) return
    document.getElementById('again').onclick = () => { document.getElementById('checked').textContent = `마지막 확인 ${nowLabel()} (예시)` }
  },
}
