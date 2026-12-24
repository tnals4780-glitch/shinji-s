// COM_SIGNUP_01 회원가입 → 로그인
// 회사 관리자가 직원 관리에 등록한 사원 번호로만 가입할 수 있다. 이름과 부서는 등록된 것을 쓰므로 묻지 않는다.
Pages['/signup'] = {
  title: '회원가입',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box wide" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">회원가입</div>
          <div class="sub center">회사에서 받은 사원 번호로 가입해요. 가입하면 바로 쓸 수 있어요.</div>
          <label>사원 번호<input id="number" placeholder="예: 00012 (앞자리 0까지)" autocomplete="username" autocapitalize="off" spellcheck="false" maxlength="64" /></label>
          <div class="two">
            <label>비밀번호<input id="pw" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          <div class="agree">
            <label class="check all"><input type="checkbox" id="agreeAll" /> 전체 동의</label>
            <label class="check"><input type="checkbox" class="ag" /> 서비스 이용약관 동의 (필수)</label>
            <div class="check-row"><label class="check"><input type="checkbox" class="ag" /> 개인정보 수집·이용 동의 (필수)</label><a href="#/signup" class="small" id="privacy">개인정보 처리방침 보기</a></div>
          </div>
          <div class="error" id="error" role="alert"></div>
          <button class="btn primary big" id="submit">가입하기</button>
          <div class="center small">이미 가입했나요? <a href="#/login"><b>로그인</b></a></div>
          ${LIVE ? '' : '<p class="hint">시제품: 가입 전인 사원 번호는 00014예요.</p>'}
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
      const number = $('number').value.trim(), password = $('pw').value
      if (!number || !password || !$('pw2').value) return fail('칸을 모두 채워 주세요.')
      const problem = passwordProblem(password, $('pw2').value)
      if (problem) return fail(problem)
      if (boxes.some((b) => !b.checked)) return fail('필수 항목에 동의해 주세요.')
      fail('')
      $('submit').disabled = true
      try {
        const joined = await Members.signup({ number, password, agree: true })
        justJoined = { number: joined.username, name: joined.name }
        go('/login')
      } catch (err) { fail(err.message); $('submit').disabled = false }
    }
  },
}
