// COM_SIGNUP_01 회원가입 (일반 회원가입) → 이메일 인증(#/verify) → 관리자 승인(#/admin/members) → 로그인
// 직원이 직접 가입하고, 회사 관리자가 승인해야 로그인할 수 있다. 가입한 직원은 작업자가 된다.
Pages['/signup'] = {
  title: '회원가입',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box wide" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">회원가입</div>
          <div class="sub center">가입하면 회사 관리자가 확인하고 승인해요.</div>
          <label>이메일 (아이디)<input id="email" type="email" placeholder="name@example.com" autocomplete="email" /></label>
          <div class="two">
            <label>비밀번호<input id="pw" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          <label>이름<input id="name" placeholder="홍길동" autocomplete="name" /></label>
          <div class="agree">
            <label class="check all"><input type="checkbox" id="agreeAll" /> 전체 동의</label>
            <label class="check"><input type="checkbox" class="ag" data-need="1" /> 서비스 이용약관 동의 (필수)</label>
            <div class="check-row"><label class="check"><input type="checkbox" class="ag" data-need="1" /> 개인정보 수집·이용 동의 (필수)</label><a href="#/signup" class="small" id="privacy">개인정보 처리방침 보기</a></div>
            <label class="check"><input type="checkbox" class="ag" /> 새 기능·이벤트 소식 받기 (선택)</label>
          </div>
          <div class="error" id="error"></div>
          <button class="btn primary big" id="submit">가입하고 인증 메일 받기</button>
          <div class="center small">이미 가입했나요? <a href="#/login"><b>로그인</b></a></div>
        </form>
      </main>`
  },
  mount() {
    const $ = (id) => document.getElementById(id)
    const fail = (msg) => ($('error').textContent = msg)
    const boxes = [...document.querySelectorAll('.ag')]
    // 전체 동의: 누르면 모두 체크/해제, 하나라도 빠지면 전체 동의 해제
    $('agreeAll').onchange = (e) => boxes.forEach((b) => (b.checked = e.target.checked))
    boxes.forEach((b) => (b.onchange = () => ($('agreeAll').checked = boxes.every((x) => x.checked))))

    $('form').onsubmit = async (e) => {
      e.preventDefault()
      const email = $('email').value.trim()
      if (!email || !$('pw').value || !$('pw2').value || !$('name').value.trim()) return fail('필수 칸을 모두 채워 주세요.')
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return fail('이메일 형식이 맞지 않아요.')
      if (!LIVE && memberByEmail(email)) return fail('이미 가입된 이메일이에요.')
      if ($('pw').value.length < 12 || !/[A-Za-z]/.test($('pw').value) || !/\d/.test($('pw').value)) return fail('비밀번호는 영문과 숫자를 섞어 12자 이상이에요.')
      if ($('pw').value !== $('pw2').value) return fail('비밀번호가 서로 달라요.')
      if (boxes.some((b) => b.dataset.need && !b.checked)) return fail('필수 항목에 동의해 주세요.')
      if (LIVE) {
        fail('')
        $('submit').disabled = true
        try {
          const sent = await Api.signup({ email, password: $('pw').value, name: $('name').value.trim(), agree: true, news: boxes[2].checked })
          saveSignup({ email: sent.email, name: $('name').value.trim() })
          verifyState = { step: 'sent', email: sent.email, again: false, practice: !sent.mail_server }
          go('/verify')
        } catch (err) { fail(err.message); $('submit').disabled = false }
        return
      }
      if (!LIVE) {
        saveSignup({ email, name: $('name').value.trim() })
        adminState.members.push({ name: $('name').value.trim(), email, role: 'worker', joined: todayLabel(), last: '-', state: 'verify' })
      }
      verifyState = { step: 'sent', email, again: false }
      go('/verify')
    }
  },
}

// 방금 가입한 정보(시제품). 비밀번호는 저장하지 않는다. 로그아웃하면 sessionStorage가 비워져서 변수에도 둔다.
let signupMemo = null
function signupInfo() { return signupMemo || JSON.parse(sessionStorage.getItem('signup') || 'null') }
function saveSignup(v) { signupMemo = v; sessionStorage.setItem('signup', JSON.stringify(v)) }

// 이메일 인증 (회원가입 다음 단계): 메일 보냄 → 메일의 링크를 누름 → 인증 완료 → 관리자 승인 → 로그인
// sent: 메일 보냄 · done: 인증 완료 · expired: 링크 만료(24시간)
// 서버(LIVE): 메일 링크가 ?verify=토큰#/verify 로 열리고, POST /api/signup/verify로 확인해 done/expired를 정한다.
// practice: 서버에 메일 설정이 없어 메일 대신 서버 창에 링크를 남긴 상태
const verifyToken = () => (LIVE && new URLSearchParams(location.search).get('verify')) || ''
let verifyState = { step: verifyToken() ? 'checking' : 'sent', email: '', again: false, token: verifyToken(), error: '' }
Pages['/verify'] = {
  title: '이메일 인증',
  render() {
    const s = verifyState
    const email = s.email || signupInfo()?.email || 'name@example.com'
    const body = {
      checking: ['이메일을 확인하고 있어요', '<p class="sub" role="status">잠시만 기다려 주세요.</p>'],
      sent: [s.practice ? '이메일을 인증해 주세요' : '인증 메일을 보냈어요', `<p class="sub"><b>${esc(email)}</b>${s.practice ? '의 인증 링크를 열어 주세요.' : '로 보낸 메일의 링크를 눌러 주세요.'} 링크는 24시간 동안 쓸 수 있어요.</p>
        ${s.again ? `<div class="notice green small" role="status">${s.practice ? '인증 링크를 새로 만들었어요' : '인증 메일을 다시 보냈어요'}. 앞서 받은 링크는 쓸 수 없어요.</div>` : ''}
        ${s.practice ? '<div class="notice orange small">이 서버에는 아직 메일 설정이 없어 메일을 보내지 않았어요. 인증 링크는 서버를 켠 창과 자료 폴더의 outbox.log에 있어요.</div>' : ''}
        ${LIVE ? '' : '<button class="btn primary big" type="button" id="openLink">메일의 링크 열기 (시제품)</button>'}
        <div class="center small">${s.practice ? '링크를 찾지 못했나요?' : '메일이 안 왔나요? 스팸함을 확인하거나'} <button class="link" type="button" id="resend">다시 보내기</button></div>
        <div class="center small"><a href="#/login" id="toLogin">로그인으로</a> · <a href="#/signup">이메일을 잘못 적었어요</a></div>
        ${LIVE ? '' : '<p class="hint">시제품: <button class="link" type="button" id="showExpired">만료된 링크 예시 보기</button></p>'}`],
      done: ['이메일 인증을 마쳤어요', `<p class="sub">이제 관리자의 승인을 기다려 주세요. 승인되면 가입한 이메일로 로그인할 수 있어요.</p>
        <a href="#/login" class="btn primary big" id="next">로그인 화면으로</a>`],
      expired: ['링크가 만료됐어요', `<div class="notice orange small" role="alert">인증 링크는 24시간 동안 한 번만 쓸 수 있어요. 인증 메일을 다시 받아 주세요.</div>
        <button class="btn primary big" type="button" id="resend">인증 메일 다시 받기</button>
        <div class="center small"><a href="#/login">‹ 로그인으로 돌아가기</a></div>`],
    }[s.step]
    return `
      <main class="login">
        ${themeToggle('float')}
        <div class="login-box" id="verifyBox">
          ${BRAND_LOGO}
          <h1 class="login-title">${body[0]}</h1>
          ${body[1]}
          <div class="error" role="alert">${esc(s.error || '')}</div>
        </div>
      </main>`
  },
  mount() {
    const s = verifyState
    const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn }
    on('openLink', () => {
      s.step = 'done'
      const member = LIVE ? null : memberByEmail(s.email || signupInfo()?.email)
      if (member?.state === 'verify') member.state = 'wait'
      render()
    })
    if (s.step === 'checking') {
      Api.verify(s.token).then(() => { s.step = 'done' }).catch((err) => {
        s.step = 'expired'
        if (err.status !== 410) s.error = err.message
      }).then(() => { history.replaceState(null, '', location.pathname + location.hash); render() })
    }
    on('resend', async () => {
      if (LIVE) {
        s.error = ''
        document.getElementById('resend').disabled = true
        try {
          const sent = await Api.resendVerify(s.email || !s.token ? { email: s.email || signupInfo()?.email || '' } : { token: s.token })
          s.email = sent.email; s.practice = !sent.mail_server
        } catch (err) { s.error = err.message; return render() }
      }
      s.step = 'sent'; s.again = true; render()
    })
    on('showExpired', () => { s.step = 'expired'; render() })
  },
}
