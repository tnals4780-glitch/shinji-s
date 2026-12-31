// 첫 설정 코드는 HTTP 요청 주소에 포함되지 않도록 fragment에서 읽고 바로 지운다.
const setupState = { code: '' }
if (LIVE && location.hash.startsWith('#/setup?')) {
  setupState.code = new URLSearchParams(location.hash.slice(8)).get('setup') || ''
  history.replaceState(null, '', location.pathname + '#/setup')
}
Pages['/setup'] = {
  title: '첫 관리자 만들기',
  render() {
    const form = `
          <div class="sub center">이 회사의 매뉴얼과 직원을 관리할 계정이에요. 처음 한 번만 만들어요.</div>
          <label>관리자 ID<input id="adminId" placeholder="예: site-admin" autocomplete="username" autocapitalize="off" spellcheck="false" maxlength="64" /></label>
          <p class="muted small">영문 소문자로 시작하는 3자 이상이에요. 숫자와 . _ - 도 쓸 수 있어요. 사원 번호와는 다르게 정해 주세요.</p>
          <div class="two">
            <label>비밀번호<input id="pw" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          ${showPassword()}
          <div class="error" id="error" role="alert"></div>
          <button class="btn primary big" id="submit">관리자 만들기</button>`
    const closed = '<div class="notice orange small">서버를 다시 시작하고 자동으로 열린 첫 관리자 설정 창을 사용하세요. 관리자를 이미 만들었다면 로그인하면 돼요.</div>'
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box wide" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">첫 관리자 만들기</div>
          ${LIVE && setupState.code ? form : closed}
          <div class="center small"><a href="#/login">로그인으로</a></div>
        </form>
      </main>`
  },
  mount() {
    const $ = (id) => document.getElementById(id)
    const fail = (msg) => ($('error').textContent = msg)
    $('form').onsubmit = async (e) => {
      e.preventDefault()
      if (!$('submit')) return
      const id = $('adminId').value.trim().toLowerCase(), pw = $('pw').value
      if (!id || !pw || !$('pw2').value) return fail('칸을 모두 채워 주세요.')
      if (!/^[a-z][a-z0-9_.-]{2,63}$/.test(id)) return fail('관리자 ID는 영문 소문자로 시작하는 3자 이상이에요. 영문, 숫자, . _ - 만 쓸 수 있어요.')
      const problem = passwordProblem(pw, $('pw2').value)
      if (problem) return fail(problem)
      fail('')
      $('submit').disabled = true
      try {
        await Api.setup({ code: setupState.code, admin_id: id, password: pw })
        setupState.code = ''
        history.replaceState(null, '', location.pathname + location.hash) // 다 쓴 코드는 주소창에서 지운다
        enterTeamHome(await Api.login(id, pw))
      } catch (err) { fail(err.message); $('submit').disabled = false }
    }
  },
}
