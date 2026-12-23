// COM_LOGIN_01 로그인 (이메일·비밀번호)
Pages['/login'] = {
  title: '로그인',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box" id="form">
          <div class="login-title">${BRAND_LOGO}</div>
          <div class="sub center">매뉴얼을 교육 콘텐츠로 바꿔 드려요</div>
          <label>이메일<input id="email" type="email" placeholder="name@example.com" autocomplete="username" autofocus /></label>
          <label>비밀번호<input id="pw" type="password" placeholder="비밀번호" /></label>
          <div id="initial" hidden>
            <label>새 비밀번호 (문자와 숫자 포함 12자 이상)<input id="nextPw" type="password" autocomplete="new-password" /></label>
            <label>새 비밀번호 확인<input id="repeatPw" type="password" autocomplete="new-password" /></label>
          </div>
          <div id="loginNote" role="status"></div>
          <div class="error" id="error"></div>
          <button class="btn primary big" id="submit" disabled>로그인</button>
          <div class="center small login-links"><a href="#/pwfind">비밀번호 찾기</a> · 처음이신가요? <a href="#/signup"><b>회원가입</b></a></div>
          <p class="hint">${LIVE
            ? '회원가입하고 이메일 인증을 마친 뒤, 관리자가 승인하면 로그인할 수 있어요.'
            : '시제품 계정: 관리자 admin@example.com, 작업자 worker@example.com, 승인 대기 wait@example.com. 비밀번호는 아무거나 돼요. x는 실패 예시, xxxxx는 여러 번 틀려 잠시 막힌 예시예요.'}</p>
        </form>
      </main>`
  },
  mount() {
    const email = document.getElementById('email')
    const pw = document.getElementById('pw')
    const submit = document.getElementById('submit')
    // 빈 칸이면 로그인 버튼을 누를 수 없다
    if (signupInfo()) email.value = signupInfo().email // 방금 가입한 이메일을 다시 치지 않게
    // 아직 로그인할 수 없는 계정이면 이유를 알려 준다
    const note = (state) => {
      const text = {
        verify: '이메일 인증을 먼저 마쳐 주세요. <a href="#/verify" class="link">이메일 인증 화면 열기</a>',
        wait: '관리자의 승인을 기다리는 중이에요. 승인되면 로그인할 수 있어요.',
        no: '가입이 거절됐어요. 회사 관리자에게 문의해 주세요.',
        off: '이용이 정지된 계정이에요. 회사 관리자에게 문의해 주세요.',
      }[state]
      document.getElementById('loginNote').innerHTML = text ? `<div class="notice ${state === 'no' || state === 'off' ? 'red' : 'orange'} small">${text}</div>` : ''
    }
    if (!LIVE && signupInfo()) note(memberByEmail(signupInfo().email)?.state)
    const check = () => { submit.disabled = !(email.value.trim() && pw.value.trim()) }
    email.oninput = check
    pw.oninput = check

    document.getElementById('form').onsubmit = async (e) => {
      e.preventDefault()
      if (LIVE) {
        // 실제 로그인: POST /api/login → 세션 쿠키
        submit.disabled = true
        try {
          const initial = document.getElementById('initial')
          const next = document.getElementById('nextPw').value
          if (!initial.hidden && (!next || next !== document.getElementById('repeatPw').value)) {
            throw new Error('새 비밀번호를 두 번 동일하게 입력하세요.')
          }
          const me = await Api.login(email.value.trim(), pw.value, initial.hidden ? undefined : next)
          enterTeamHome(me)
        } catch (err) {
          if (err.status === 409) {
            document.getElementById('initial').hidden = false
            submit.textContent = '암호 변경 후 로그인'
          }
          document.getElementById('loginNote').innerHTML = ''
          document.getElementById('error').textContent = err.code ? '' : err.message
          if (err.code) { // 비밀번호는 맞지만 아직 쓸 수 없는 계정
            if (err.code === 'verify') verifyState = { step: 'sent', email: email.value.trim(), again: false }
            note(err.code)
          }
          submit.disabled = false
        }
        return
      }
      if (pw.value === 'xxxxx') {
        document.getElementById('error').textContent = '잠시 로그인할 수 없어요. 10분 뒤 다시 시도하거나 비밀번호 찾기를 이용해 주세요.'
        return
      }
      if (pw.value === 'x') {
        document.getElementById('error').textContent = '이메일 또는 비밀번호가 맞지 않아요.'
        return
      }
      const member = memberByEmail(email.value.trim())
      if (!member) { document.getElementById('error').textContent = '이메일 또는 비밀번호가 맞지 않아요.'; return }
      if (member.state !== 'on') {
        document.getElementById('error').textContent = ''
        if (member.state === 'verify') verifyState = { step: 'sent', email: member.email, again: false }
        return note(member.state)
      }
      member.last = nowLabel()
      Store.company = { name: '', manager: member.name, email: member.email, role: member.role }
      afterLogin()
    }
  },
}

// 서버의 역할 이름을 화면의 두 역할로 바꾼다
const teamMember = (me) => ({ name: '', manager: me.name || me.username, email: me.username, role: me.role === 'admin' ? 'admin' : 'worker' })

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
