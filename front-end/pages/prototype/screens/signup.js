// COM_SIGNUP_01 회원가입 (일반 회원가입) → 이메일 인증(#/verify) → 로그인
// 회사·사번 없이 이메일을 아이디로 쓰는 일반 가입이다.
Pages['/signup'] = {
  title: '회원가입',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box wide" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">회원가입</div>
          ${LIVE ? '<div class="notice orange small" id="noApi"><b>서버 기능 없음</b> · 가입과 인증 메일은 아직 화면만 있어요. 입력해도 계정은 만들어지지 않으니, 지금은 미리 만들어 둔 계정으로 로그인해 주세요.</div>' : ''}
          <div class="sub center">이메일로 간단하게 가입해요.</div>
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
            <label class="check"><input type="checkbox" class="ag" data-need="1" /> 올린 매뉴얼과 만든 자료는 자동 삭제됨을 확인: 올린 날부터 7일 안에 받지 않으면 삭제, 받으면 받은 날부터 7일 뒤 삭제 (필수)</label>
            <label class="check"><input type="checkbox" class="ag" /> 새 기능·이벤트 소식 받기 (선택)</label>
          </div>
          <div class="error" id="error"></div>
          <button class="btn primary big">가입하고 인증 메일 받기</button>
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

    $('form').onsubmit = (e) => {
      e.preventDefault()
      const email = $('email').value.trim()
      if (!email || !$('pw').value || !$('pw2').value || !$('name').value.trim()) return fail('필수 칸을 모두 채워 주세요.')
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return fail('이메일 형식이 맞지 않아요.')
      if (email === 'test@test.com') return fail('이미 가입된 이메일이에요.') // 시제품: 중복 예시
      if ($('pw').value.length < 12 || !/[A-Za-z]/.test($('pw').value) || !/\d/.test($('pw').value)) return fail('비밀번호는 영문과 숫자를 섞어 12자 이상이에요.')
      if ($('pw').value !== $('pw2').value) return fail('비밀번호가 서로 달라요.')
      if (boxes.some((b) => b.dataset.need && !b.checked)) return fail('필수 항목에 동의해 주세요.')
      if (!LIVE) saveSignup({ email, name: $('name').value.trim(), verified: false })
      verifyState = { step: 'sent', email, again: false }
      go('/verify')
    }
  },
}

// 방금 가입한 정보(시제품). 비밀번호는 저장하지 않는다. 로그아웃하면 sessionStorage가 비워져서 변수에도 둔다.
let signupMemo = null
function signupInfo() { return signupMemo || JSON.parse(sessionStorage.getItem('signup') || 'null') }
function saveSignup(v) { signupMemo = v; sessionStorage.setItem('signup', JSON.stringify(v)) }

// 이메일 인증 (회원가입 다음 단계): 메일 보냄 → 메일의 링크를 누름 → 인증 완료 → 로그인
// sent: 메일 보냄 · done: 인증 완료 · expired: 링크 만료(24시간)
// 서버가 생기면 메일 링크를 ?verify=토큰#/verify 로 보내고, 여기서 토큰을 확인해 done/expired를 정한다.
let verifyState = { step: 'sent', email: '', again: false }
Pages['/verify'] = {
  title: '이메일 인증',
  render() {
    const s = verifyState
    const email = s.email || signupInfo()?.email || 'name@example.com'
    const body = {
      sent: ['인증 메일을 보냈어요', `<p class="sub"><b>${esc(email)}</b>로 보낸 메일의 링크를 누르면 가입이 끝나요. 링크는 24시간 동안 쓸 수 있어요.</p>
        ${s.again ? '<div class="notice green small" role="status">인증 메일을 다시 보냈어요. 앞서 받은 링크는 쓸 수 없어요.</div>' : ''}
        <button class="btn primary big" type="button" id="openLink">메일의 링크 열기 (시제품)</button>
        <a href="#/login" class="btn big" id="toLogin">인증 전에 로그인하기 (업로드는 잠겨요)</a>
        <div class="center small">메일이 안 왔나요? 스팸함을 확인하거나 <button class="link" type="button" id="resend">다시 보내기</button></div>
        <div class="center small"><a href="#/signup">이메일을 잘못 적었어요</a></div>
        <p class="hint">시제품: <button class="link" type="button" id="showExpired">만료된 링크 예시 보기</button></p>`],
      done: ['이메일 인증을 마쳤어요', `<p class="sub">가입이 끝났어요. ${Store.company ? '이제 매뉴얼을 올릴 수 있어요.' : '가입한 이메일로 로그인해 주세요.'}</p>
        <a href="#/${Store.company ? 'home' : 'login'}" class="btn primary big" id="next">${Store.company ? '변환 작업으로' : '로그인하기'}</a>`],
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
          ${LIVE ? '<div class="notice orange small" id="noApi"><b>서버 기능 없음</b> · 화면만 먼저 만들었어요. 메일은 보내지 않았고 계정도 만들어지지 않았어요.</div>' : ''}
          ${body[1]}
        </div>
      </main>`
  },
  mount() {
    const s = verifyState
    const on = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn }
    on('openLink', () => {
      s.step = 'done'
      if (!LIVE) {
        if (signupInfo()) saveSignup({ ...signupInfo(), verified: true })
        if (Store.company) Store.company = { ...Store.company, verified: true }
      }
      render()
    })
    on('resend', () => { s.step = 'sent'; s.again = true; render() })
    on('showExpired', () => { s.step = 'expired'; render() })
  },
}
