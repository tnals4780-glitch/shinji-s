// COM_SIGNUP_01 회원가입 → 로그인
// 이용약관과 개인정보 처리방침은 임시 글이다. 프로그램을 쓰는 회사가 확인한 글로 LEGAL만 바꾸면 된다. 바꾸면 draft를 false로 한다.
// 개인정보 처리방침에는 서버가 실제로 저장하는 것만 적었다. 저장하는 것이 늘면 함께 고친다.
const LEGAL = {
  draft: true,
  terms: ['서비스 이용약관', [
    ['무엇을 하는 서비스인가요', ['회사가 올린 작업 매뉴얼로 만든 교육영상과 퀴즈를 직원이 보고 푸는 사내 교육 서비스예요.']],
    ['계정', ['회사 관리자가 등록한 사원 번호로 한 사람이 하나씩 가입해요.', '가입하면 회사 관리자가 본인인지 확인하고 승인한 뒤에 로그인할 수 있어요.', '비밀번호는 본인만 알고 있어야 하고, 다른 사람에게 계정을 빌려주면 안 돼요.', '퇴사하거나 관리자가 이용을 정지하면 로그인할 수 없어요.']],
    ['이용할 때 지킬 것', ['교육영상과 매뉴얼은 회사의 자료예요. 회사의 허락 없이 밖으로 보내거나 공개하면 안 돼요.', '다른 사람 대신 영상을 보거나 퀴즈를 풀면 안 돼요.']],
    ['꼭 알아 둘 것', ['교육 자료는 AI의 도움을 받아 만들고 관리자가 확인해요. 실제 작업은 회사의 최신 작업 매뉴얼을 따라 주세요.', '점검이나 고장으로 잠시 쓰지 못할 수 있어요.']],
  ]],
  privacy: ['개인정보 처리방침', [
    ['모으는 정보', ['회사가 등록한 사원 번호, 이름, 부서', '비밀번호 (알아볼 수 없게 바꿔서 저장해요)', '가입일, 마지막 로그인 시각, 로그인 상태', '가입 신청한 기기의 접속 주소 (관리자가 승인하거나 거절하면 지워요)', '영상을 본 위치와 끝까지 본 시각, 퀴즈 답과 점수', '이용 정지, 비밀번호 초기화, 퇴사 같은 관리자의 처리 기록']],
    ['쓰는 곳', ['본인 확인과 로그인', '교육을 마쳤는지 확인하고 회사가 교육 기록을 관리하는 일']],
    ['보관하는 곳과 볼 수 있는 사람', ['회사가 정한 서버에 저장해요.', '본인과 회사 관리자, 서버 담당자가 볼 수 있어요.']],
    ['보관 기간', ['[회사 확인 필요] 교육 기록을 얼마 동안 보관하고 언제 지우는지']],
    ['내 권리', ['내 정보를 보거나 고치거나 지워 달라고 회사에 요청할 수 있어요.', '동의하지 않을 수 있어요. 다만 동의하지 않으면 가입할 수 없어요.']],
    ['문의할 곳', ['[회사 확인 필요] 개인정보 담당자의 이름과 연락처']],
  ]],
}
function showLegal(kind, opener) {
  const [title, parts] = LEGAL[kind]
  document.body.insertAdjacentHTML('beforeend', `<div class="modal-back" id="legal" role="dialog" aria-modal="true" aria-labelledby="legalTitle"><div class="modal">
    <h2 id="legalTitle">${title}</h2>
    ${LEGAL.draft ? '<div class="notice orange small"><strong>임시 글이에요.</strong> 회사가 확인한 글로 바꾸기 전이에요.</div>' : ''}
    <div class="legal" tabindex="0">${parts.map(([name, lines]) => `<h3>${name}</h3><ul>${lines.map((one) => `<li>${one}</li>`).join('')}</ul>`).join('')}</div>
    <div class="modal-btns"><button class="btn primary" type="button" id="legalClose" data-esc>닫기</button></div></div></div>`)
  const close = document.getElementById('legalClose')
  close.onclick = () => { document.getElementById('legal').remove(); opener.focus() }
  close.focus()
}

// 회사 관리자가 직원 관리에 등록한 사원 번호로만 가입할 수 있다. 이름과 부서는 등록된 것을 쓰므로 묻지 않는다.
// 가입하면 관리자가 직원 관리에서 승인해야 로그인할 수 있다. 가입이 끝나면 이 화면에 승인 대기 안내를 보여 준다.
Pages['/signup'] = {
  title: '회원가입',
  render() {
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box wide" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">회원가입</div>
          <div class="sub center">회사에서 받은 사원 번호로 가입해요. 회사 관리자가 승인하면 쓸 수 있어요.</div>
          <label>사원 번호<input id="number" placeholder="예: 00012 (앞자리 0까지)" autocomplete="username" autocapitalize="off" spellcheck="false" maxlength="64" /></label>
          <div class="two">
            <label>비밀번호<input id="pw" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
          </div>
          ${showPassword()}
          <div class="agree">
            <label class="check all"><input type="checkbox" id="agreeAll" /> 전체 동의</label>
            <div class="check-row"><label class="check"><input type="checkbox" class="ag" /> 서비스 이용약관 동의 (필수)</label><button type="button" class="link small" data-legal="terms">이용약관 보기</button></div>
            <div class="check-row"><label class="check"><input type="checkbox" class="ag" /> 개인정보 수집·이용 동의 (필수)</label><button type="button" class="link small" data-legal="privacy">개인정보 처리방침 보기</button></div>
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
    document.querySelectorAll('[data-legal]').forEach((b) => (b.onclick = () => showLegal(b.dataset.legal, b)))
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
        justJoined = { number: joined.username, name: joined.name, waiting: joined.waiting }
        showWaiting(joined)
      } catch (err) { fail(err.message); $('submit').disabled = false }
    }
  },
}

// 가입 신청을 마친 뒤의 안내. 관리자가 승인할 때까지 로그인할 수 없다
function showWaiting(joined) {
  document.getElementById('form').outerHTML = `<div class="login-box wide" id="waiting" role="status">
    ${BRAND_LOGO}
    <div class="login-title">가입 신청을 받았어요</div>
    <div class="notice orange small"><strong>${esc(joined.name)} 님 (${esc(joined.username)})</strong>, 회사 관리자가 승인하면 로그인할 수 있어요. 승인이 늦어지면 회사 관리자에게 알려 주세요.</div>
    <p class="muted small">본인이 가입하지 않았는데 이 번호로 이미 가입되어 있다고 나오면, 회사 관리자에게 알려 주세요. 관리자가 거절하면 다시 가입할 수 있어요.</p>
    <a class="btn primary big" href="#/login" id="toLogin">로그인 화면으로</a>
  </div>`
  document.getElementById('toLogin').focus()
}
