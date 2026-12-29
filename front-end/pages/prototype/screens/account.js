// COM_PWFIND_01 비밀번호 찾기: 메일을 쓰지 않으므로 관리자에게 초기화를 부탁하는 방법을 알려 준다
Pages['/pwfind'] = {
  title: '비밀번호 찾기',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <div class="login-box" id="pwfind">
          ${BRAND_LOGO}
          <h1 class="login-title">비밀번호를 잊었나요?</h1>
          <p class="sub">회사 관리자가 새로 만들어 줄 수 있어요.</p>
          <ol class="how">
            <li>회사 관리자에게 사원 번호를 알려 주고 비밀번호 초기화를 부탁하세요.</li>
            <li>관리자가 알려 준 임시 비밀번호로 로그인하세요.</li>
            <li>바로 이어서 나오는 칸에 앞으로 쓸 새 비밀번호를 정하세요.</li>
          </ol>
          <p class="muted small">관리자는 직원 관리에서 "비밀번호 초기화"를 누르면 돼요. 관리자가 비밀번호를 잊었다면 다른 관리자가 초기화해 줄 수 있어요. 다른 관리자가 없으면 프로그램을 설치한 서버 담당자에게 알려 주세요.</p>
          <a href="#/login" class="btn primary big">로그인으로 돌아가기</a>
        </div>
      </main>`
  },
}

// COM_MYINFO_01 내 정보: 내 계정 확인, 내 퀴즈 점수(직원), 비밀번호 변경, 다른 기기 로그아웃
const SAMPLE_ME = { department: '생산1팀', joined: new Date('2026-12-21T10:00').getTime() / 1000, last: new Date('2026-12-23T08:55').getTime() / 1000, devices: 2 }
const SAMPLE_SCORES = [{ process: '판넬 조립 작업지침서', version: 'Rev.3', score: 5, total: 5, created: new Date('2026-12-22T17:40').getTime() / 1000 },
  { process: '판넬 조립 작업지침서', version: 'Rev.3', score: 3, total: 5, created: new Date('2026-12-22T17:31').getTime() / 1000 }]
const meState = { more: null, scores: null, note: '', showAll: false }

function meInfo() {
  const c = Store.company, m = meState.more || {}
  const line = (name, value) => `<div class="row-between"><span class="muted">${name}</span><strong>${value}</strong></div>`
  return line(isAdmin() ? '관리자 ID' : '사원 번호', esc(c.number))
    + (isAdmin() ? '' : line('이름', esc(c.manager)) + line('부서', esc(m.department) || '…'))
    + line('역할', isAdmin() ? '관리자' : '직원')
    + line('가입일', m.joined ? ymd(m.joined) : '…') + line('마지막 로그인', m.last ? nowLabel(m.last) : '…')
}
function meScores() {
  const rows = meState.scores
  if (!rows) return '<p class="muted" role="status">불러오는 중…</p>'
  if (!rows.length) return '<p class="muted">아직 푼 퀴즈가 없어요. <a class="link" href="#/learn/quiz">퀴즈 보러 가기</a></p>'
  const shown = meState.showAll ? rows : rows.slice(0, 5)
  return `<ul class="me-scores">${shown.map((r) => `<li class="row-between"><span>${esc(r.process)} <span class="muted small">${esc(r.version)} · ${nowLabel(r.created)}</span></span>
    <strong>${r.score} / ${r.total}${r.score === r.total ? ' <span class="badge green">완료</span>' : ''}</strong></li>`).join('')}</ul>
    ${rows.length > shown.length ? `<button class="btn" type="button" id="moreScores">모두 보기 (${rows.length}번)</button>` : ''}`
}
function meDevices() {
  const n = meState.more?.devices
  if (!n) return '<p class="muted">…</p>'
  return n > 1 ? `<p>지금 이 기기 말고 ${n - 1}곳에 더 로그인돼 있어요.</p><button class="btn" type="button" id="logoutOthers">다른 기기 모두 로그아웃</button>`
    : '<p class="muted">지금 이 기기에만 로그인돼 있어요.</p>'
}

Pages['/me'] = {
  title: '내 정보',
  render() {
    const s = meState
    return `
      ${header()}
      <main class="page narrow">
        <h1>내 정보</h1>
        <p class="sub">${isAdmin() ? '담당자가 바뀌면 <a class="link" href="#/admin/members">직원 관리</a>에서 새 관리자를 추가하고 넘길 수 있어요.' : '이름이나 부서가 다르면 회사 관리자에게 알려 주세요.'}</p>
        <div id="meNote">${s.note ? `<div class="notice green small" role="status">${esc(s.note)}</div>` : ''}</div>
        <div class="card form" id="info">${meInfo()}</div>
        ${isAdmin() ? '' : `<section class="card form" id="scores"><h2>내 퀴즈 점수</h2><div id="scoreList">${meScores()}</div></section>`}
        <form class="card form" id="pwCard" novalidate>
          <h2>비밀번호 변경</h2>
          <input type="text" autocomplete="username" value="${esc(Store.company.number)}" hidden />
          <label>지금 비밀번호<input id="pw0" type="password" autocomplete="current-password" /></label>
          <div class="two">
            <label>새 비밀번호<input id="pw1" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>새 비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          ${showPassword()}
          <p class="muted small">바꾸면 다른 기기의 로그인은 모두 끝나요.</p>
          <div class="error" id="error" role="alert"></div>
          <button class="btn primary" id="pwSave">비밀번호 바꾸기</button>
        </form>
        <section class="card form" id="devices"><h2>로그인한 기기</h2><div id="deviceList">${meDevices()}</div></section>
      </main>`
  },
  async mount() {
    bindLogout()
    const s = meState, $ = (id) => document.getElementById(id)
    // 안내는 한 번만 보여 주고, 다른 화면에 다녀오면 사라진다
    Object.assign(s, { more: null, scores: null, note: '', showAll: false })
    // 불러온 칸만 바꾼다. 그사이 적던 비밀번호가 지워지지 않게 한다
    const fill = () => {
      if (!$('pwCard')) return
      $('info').innerHTML = meInfo()
      $('deviceList').innerHTML = meDevices()
      if ($('scoreList')) $('scoreList').innerHTML = meScores()
      if ($('moreScores')) $('moreScores').onclick = () => { s.showAll = true; fill() }
      if ($('logoutOthers')) $('logoutOthers').onclick = async () => {
        $('logoutOthers').disabled = true
        try {
          if (LIVE) await Api.logoutOthers()
          s.more.devices = 1
          $('meNote').innerHTML = '<div class="notice green small" role="status">다른 기기에서 모두 로그아웃했어요.</div>'
        } catch (err) { $('error').textContent = err.message }
        fill()
      }
    }
    // 화면을 다시 그리지 않고 틀린 칸 바로 아래에 알린다. 적어 둔 비밀번호와 보던 자리가 그대로 남는다
    const wrong = (id, text) => {
      const box = $('error'), input = $(id)
      box.textContent = text
      ;(input.closest('.two') || input.closest('label')).after(box)
      input.setAttribute('aria-invalid', 'true')
      input.focus()
      box.scrollIntoView({ block: 'nearest' })
    }
    $('pwCard').onsubmit = async (e) => {
      e.preventDefault()
      $('error').textContent = ''
      ;['pw0', 'pw1', 'pw2'].forEach((id) => $(id).removeAttribute('aria-invalid'))
      if (!$('pw0').value) return wrong('pw0', '지금 비밀번호를 넣어 주세요.')
      const problem = passwordProblem($('pw1').value, $('pw2').value)
      if (problem) return wrong('pw1', problem)
      $('pwSave').disabled = true
      try {
        if (LIVE) await Api.changePassword($('pw0').value, $('pw1').value)
        s.note = '비밀번호를 바꿨어요. 다른 기기의 로그인은 모두 끝냈어요.'
      } catch (err) {
        if (!$('pwCard')) return
        $('pwSave').disabled = false
        if (err.status === 400) return wrong(/^지금 비밀번호/.test(err.message) ? 'pw0' : 'pw1', err.message)
        $('pwSave').before($('error')) // 연결이 끊겼을 때처럼 틀린 칸이 없는 오류는 버튼 위에
        $('error').textContent = err.message
        return
      }
      if (location.hash === '#/me') render()
    }
    try {
      const [more, scores] = await Promise.all([LIVE ? Api.me() : { ...SAMPLE_ME }, isAdmin() ? [] : LIVE ? Api.results() : SAMPLE_SCORES])
      Object.assign(s, { more, scores: scores.filter((r) => r.kind !== 'game') })
      fill()
    } catch (err) { if ($('error')) $('error').textContent = err.message }
  },
}
