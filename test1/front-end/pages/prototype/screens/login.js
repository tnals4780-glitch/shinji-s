// COM_LOGIN_01 로그인. 직원은 사원 번호, 관리자는 관리자 ID를 쓴다.
// 관리자가 초기화한 임시 비밀번호로 들어오면 새 비밀번호를 정하게 한다.
Pages['/login'] = {
  title: '로그인',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box" id="form">
          <div class="login-title">${BRAND_LOGO}</div>
          <div class="sub center">매뉴얼로 교육영상과 퀴즈를 만들어요</div>
          ${loginNote ? `<div class="notice green small" role="status">${esc(loginNote)}</div>` : ''}
          ${justJoined ? `<div class="notice ${justJoined.waiting ? 'orange' : 'green'} small" role="status" id="joined">${esc(justJoined.name)} 님, ${justJoined.waiting ? '가입 신청을 받았어요. 회사 관리자가 승인하면 로그인할 수 있어요.' : '가입했어요. 비밀번호를 넣고 로그인해 주세요.'}</div>` : ''}
          <label>사원 번호 또는 관리자 ID<input id="number" placeholder="예: 00012" autocomplete="username" autocapitalize="off" spellcheck="false" maxlength="64" value="${esc(justJoined?.number || '')}" autofocus /></label>
          <label>비밀번호<input id="pw" type="password" placeholder="비밀번호" autocomplete="current-password" /></label>
          <div id="initial" class="new-password" hidden>
            <div class="notice orange small">임시 비밀번호예요. 앞으로 쓸 새 비밀번호를 정해 주세요.</div>
            <label>새 비밀번호<input id="nextPw" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>새 비밀번호 확인<input id="repeatPw" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          ${showPassword()}
          <div class="error" id="error" role="alert"></div>
          <button class="btn primary big" id="submit" disabled>로그인</button>
          <div class="center small login-links"><a href="#/pwfind">비밀번호를 잊었나요?</a> · 처음이신가요? <a href="#/signup"><b>회원가입</b></a></div>
          ${LIVE ? '' : '<p class="hint">시제품 계정: 관리자 admin, 직원 00012, 정지된 직원 00015, 승인 대기 직원 00017. 비밀번호는 아무거나 돼요. x는 실패 예시, xxxxx는 여러 번 틀려 잠시 막힌 예시예요.</p>'}
        </form>
      </main>`
  },
  mount() {
    const $ = (id) => document.getElementById(id)
    // 빈 칸이면 로그인 버튼을 누를 수 없다
    const check = () => { $('submit').disabled = !($('number').value.trim() && $('pw').value.trim()) }
    // 번호나 비밀번호를 다시 고치면 새 비밀번호 칸은 닫는다
    const edited = () => { $('initial').hidden = true; $('submit').textContent = '로그인'; check() }
    $('number').oninput = edited
    $('pw').oninput = edited
    if (justJoined) $('pw').focus()
    loginNote = '' // 한 번만 보여 준다

    $('form').onsubmit = async (e) => {
      e.preventDefault()
      const asking = !$('initial').hidden, next = $('nextPw').value
      const problem = asking ? passwordProblem(next, $('repeatPw').value) : ''
      if (problem) { $('error').textContent = problem; return }
      $('submit').disabled = true
      try {
        const me = await Members.login($('number').value.trim(), $('pw').value, asking ? next : undefined)
        justJoined = null
        enterTeamHome(me)
      } catch (err) {
        $('error').textContent = err.code === 'new_password' ? '' : err.message
        // 가입 승인을 기다리는 중: 틀린 것이 아니므로 빨간 오류 대신 안내로 보여 준다
        if (err.code === 'waiting') $('error').innerHTML = `<div class="notice orange small" id="waitingNote">${esc(err.message)}</div>`
        if (err.code === 'new_password') {
          $('initial').hidden = false
          $('submit').textContent = '비밀번호 바꾸고 로그인'
          $('nextPw').focus()
        }
        $('submit').disabled = false
      }
    }
  },
}

// 로그인 화면으로 보내면서 한 번 보여 줄 말
let loginNote = sessionStorage.getItem('login-note') || ''
sessionStorage.removeItem('login-note')

// 방금 가입한 사람 { number, name }. 로그인 화면에 번호를 채워 준다
let justJoined = null

// 비밀번호 규칙. 문제가 없으면 빈 글
function passwordProblem(password, repeat) {
  if (password.length < 12 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) return '비밀번호는 영문과 숫자를 섞어 12자 이상이에요.'
  return password === repeat ? '' : '비밀번호가 서로 달라요.'
}

// 서버의 역할 이름을 화면의 두 역할로 바꾼다
const teamMember = (me) => ({ name: '', manager: me.name || me.username, number: me.username, role: me.role === 'admin' ? 'admin' : 'worker' })

function enterTeamHome(me) {
  Store.company = teamMember(me)
  afterLogin()
}

// 로그인 전에 열려던 화면이 있으면 그리로 돌아간다(역할에 맞지 않는 화면은 router.js가 막는다)
function afterLogin() {
  const back = sessionStorage.getItem('after-login')
  sessionStorage.removeItem('after-login')
  go(back || homePath())
}
