// COM_PWFIND_01 비밀번호 찾기: 가입한 이메일로 재설정 링크(30분 유효)를 보낸다
let pwfindState = { sent: '' }
Pages['/pwfind'] = {
  title: '비밀번호 찾기',
  render() {
    const sent = pwfindState.sent
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">비밀번호 찾기</div>
          <div class="sub center">계정에 등록한 이메일로 비밀번호를 새로 만드는 링크를 보내 드려요.</div>
          <label>등록한 이메일<input id="email" type="email" placeholder="name@example.com" autocomplete="email" value="${esc(sent)}" /></label>
          <div class="error" id="error"></div>
          ${sent ? `<div class="notice green small" role="status" id="sentBox">${esc(sent)}로 링크를 보냈어요. 링크는 <b>30분</b> 동안만 쓸 수 있어요. 메일이 안 보이면 스팸함을 확인해 주세요.</div>` : ''}
          <button class="btn primary big" id="submit">${sent ? '링크 다시 보내기' : '재설정 링크 보내기'}</button>
          ${sent && !LIVE ? '<div class="center small"><a href="#/pwreset">메일의 링크 열기 (시제품)</a></div>' : ''}
          <div class="center small"><a href="#/login" id="toLogin">‹ 로그인으로 돌아가기</a></div>
          <p class="hint">등록하지 않은 이메일이어도 같은 안내를 보여 줘요. (계정이 있는지 알려 주지 않기 위해)${LIVE ? ' 이메일을 등록하지 않았거나 메일이 오지 않으면 관리자에게 요청해 주세요.' : ''}</p>
        </form>
      </main>`
  },
  mount() {
    const $ = (id) => document.getElementById(id)
    $('form').onsubmit = async (e) => {
      e.preventDefault()
      const email = $('email').value.trim()
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { $('error').textContent = '이메일 형식이 맞지 않아요. 예: name@example.com'; return }
      if (LIVE) {
        $('submit').disabled = true
        try { await Api.forgot(email) } catch (err) { $('error').textContent = err.message; $('submit').disabled = false; return }
      }
      pwfindState.sent = email; render()
    }
    $('toLogin').onclick = () => { pwfindState.sent = '' }
  },
}

// COM_MYINFO_01 내 정보: 비밀번호 변경, 회원 탈퇴. 작업 알림 메일은 관리자에게만 있다
let meState = { saved: false, leaving: false, mail: [true, true], me: null, error: '' }
const MAIL_TOPICS = ['변환이 끝나 확인할 항목이 생기면', `${MADE_ITEMS}를 다 만들면`]
// 알림 메일 카드 (LIVE)
function meMailCard() {
  const me = meState.me || {}
  const mail = me.mail || meState.mail
  return `<form class="card form" id="mailCard" novalidate><h2>${isAdmin() ? '알림 메일' : '이메일'}</h2>
    <label>받을 이메일 (비밀번호 찾기에도 써요)<input id="mailTo" type="email" autocomplete="email" placeholder="name@example.com" value="${esc(me.email || '')}" /></label>
    ${!isAdmin() ? '' : MAIL_TOPICS.map((t, i) => `<label class="check"><input type="checkbox" class="mail" data-i="${i}" ${mail[i] ? 'checked' : ''} /> ${t}</label>`).join('')}
    <p class="muted small">${isAdmin() ? '작업 이름만 적고 매뉴얼 내용은 넣지 않아요.' : ''}${me.mail_server === false ? ' 아직 서버에 메일 설정(SMTP)이 없어 메일 대신 서버 기록(outbox.log)에 남아요.' : ''}</p>
    <div class="error" id="mailError" role="alert"></div>
    ${meState.mailSaved ? '<div class="notice green small" role="status">저장했어요.</div>' : ''}
    <button class="btn" id="mailSave" type="submit">저장</button></form>`
}
function bindMeMail(re) {
  const form = document.getElementById('mailCard')
  if (!form) return
  form.onsubmit = async (e) => {
    e.preventDefault()
    const email = document.getElementById('mailTo').value.trim()
    if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return (document.getElementById('mailError').textContent = '이메일 형식이 맞지 않아요.')
    // 서버는 알림 3개(마지막은 예전 자동 삭제 알림)를 받으므로 화면에 없는 값은 받은 그대로 돌려보낸다
    const mail = [...(meState.me.mail || [false, false, false])]
    document.querySelectorAll('.mail').forEach((b) => (mail[Number(b.dataset.i)] = b.checked))
    try { meState.me = await Api.saveMail(email, mail); meState.mailSaved = true } catch (err) { document.getElementById('mailError').textContent = err.message; return }
    re()
  }
}
Pages['/me'] = {
  title: '내 정보',
  render() {
    const c = Store.company || { manager: '김OO', email: 'kim@example.com' }
    if (LIVE) {
      const me = meState.me
      const ROLE = { admin: '관리자', educator: '작업자', learner: '작업자' }
      return `${header()}<main class="page narrow"><h1>내 정보</h1>
        <p class="sub">${isAdmin() ? '비밀번호와 알림 메일을 바꿀 수 있어요.' : '비밀번호를 바꾸거나 탈퇴할 수 있어요.'}</p>
        <div class="card form" id="info">
          <div class="row-between"><span class="muted">아이디</span><strong id="session">${me ? esc(me.username) : '불러오는 중…'}</strong></div>
          <div class="row-between"><span class="muted">권한</span><strong>${me ? esc(ROLE[me.role] || me.role) : ''}</strong></div>
        </div>
        <form class="card form" id="pwCard" novalidate>
          <h2>비밀번호 변경</h2>
          <label>지금 비밀번호<input id="pw0" type="password" autocomplete="current-password" /></label>
          <div class="two">
            <label>새 비밀번호<input id="pw1" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>새 비밀번호 확인<input id="pw2" type="password" autocomplete="new-password" /></label>
          </div>
          <div class="error" id="error" role="alert">${esc(meState.error || '')}</div>
          ${meState.saved ? '<div class="notice green small" role="status">비밀번호를 바꿨어요. 다른 기기의 로그인은 모두 끝냈어요.</div>' : ''}
          <button class="btn primary" id="pwSave" type="submit">비밀번호 바꾸기</button>
        </form>
        ${meMailCard()}
        <div class="card danger-zone" id="leaveCard">
          <h2>회원 탈퇴</h2>
          ${me?.role === 'admin'
            ? '<p class="small">관리자 계정은 탈퇴할 수 없어요.</p><button class="btn danger" id="leave" disabled>회원 탈퇴</button>'
            : '<p class="small">탈퇴하면 내 계정과 학습 기록을 서버에서 바로 지워요. 되돌릴 수 없어요.</p><button class="btn danger" id="leave">회원 탈퇴</button>'}
        </div></main>
        ${meState.leaving ? `
        <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="leaveTitle">
          <div class="modal">
            <h2 id="leaveTitle">정말 탈퇴할까요?</h2>
            <p class="muted">내 계정과 학습 기록을 바로 지워요.</p>
            <label>비밀번호 확인<input id="leavePw" type="password" autocomplete="current-password" placeholder="지금 비밀번호" /></label>
            <div class="error" id="leaveError" role="alert"></div>
            <div class="modal-btns"><button class="btn" id="leaveNo">취소</button><button class="btn danger" id="leaveOk" disabled>탈퇴하기</button></div>
          </div>
        </div>` : ''}`
    }
    return `
      ${header()}
      <main class="page narrow">
        <h1>내 정보</h1>
        <p class="sub">${isAdmin() ? '비밀번호와 알림 메일을 바꿀 수 있어요.' : '비밀번호를 바꾸거나 탈퇴할 수 있어요.'}</p>
        <div class="card form" id="info">
          <div class="row-between"><span class="muted">이메일 (아이디)</span><strong>${esc(c.email || 'kim@example.com')}</strong></div>
          <div class="row-between"><span class="muted">이름</span><strong>${esc(c.manager || '김OO')}</strong></div>
          <div class="row-between"><span class="muted">역할</span><strong>${isAdmin() ? '관리자' : '작업자'}</strong></div>
        </div>
        <div class="card form" id="pwCard">
          <h2>비밀번호 변경</h2>
          <label>지금 비밀번호<input id="pw0" type="password" autocomplete="current-password" /></label>
          <div class="two">
            <label>새 비밀번호<input id="pw1" type="password" placeholder="12자 이상, 영문+숫자" autocomplete="new-password" /></label>
            <label>새 비밀번호 확인<input id="pw2" type="password" autocomplete="new-password" /></label>
          </div>
          <div class="error" id="error"></div>
          ${meState.saved ? '<div class="notice green small" role="status">비밀번호를 바꿨어요. 다른 기기에서는 다시 로그인해 주세요.</div>' : ''}
          <button class="btn primary" id="pwSave">비밀번호 바꾸기</button>
        </div>
        ${isAdmin() ? `<div class="card form" id="mailCard">
          <h2>알림 메일</h2>
          ${MAIL_TOPICS.map((t, i) => `<label class="check"><input type="checkbox" class="mail" data-i="${i}" ${meState.mail[i] ? 'checked' : ''} /> ${t}</label>`).join('')}
          <p class="muted small">메일은 ${c.email || 'kim@example.com'}로 보내요. 작업 이름만 적고 매뉴얼 내용은 넣지 않아요.</p>
        </div>` : ''}
        <div class="card danger-zone" id="leaveCard">
          <h2>회원 탈퇴</h2>
          <p class="small">${isAdmin() ? '관리자 계정은 탈퇴할 수 없어요.' : '탈퇴하면 내 계정과 학습 기록을 서버에서 바로 지워요. 되돌릴 수 없어요.'}</p>
          <button class="btn danger" id="leave"${isAdmin() ? ' disabled' : ''}>회원 탈퇴</button>
        </div>
      </main>
      ${meState.leaving ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="leaveTitle">
        <div class="modal">
          <h2 id="leaveTitle">정말 탈퇴할까요?</h2>
          <p class="muted">내 계정과 학습 기록을 바로 지워요.</p>
          <label>비밀번호 확인<input id="leavePw" type="password" autocomplete="current-password" placeholder="지금 비밀번호" /></label>
          <div class="modal-btns"><button class="btn" id="leaveNo">취소</button><button class="btn danger" id="leaveOk" disabled>탈퇴하기</button></div>
        </div>
      </div>` : ''}`
  },
  mount() {
    bindLogout()
    const $ = (id) => document.getElementById(id)
    const re = () => { document.getElementById('app').innerHTML = Pages['/me'].render(); Pages['/me'].mount() }
    if (LIVE) {
      if (!meState.me) {
        Api.me().then((me) => { meState.me = me; re() }).catch((err) => { $('session').textContent = err.message })
        return
      }
      bindMeMail(re)
      $('pwCard').onsubmit = async (e) => {
        e.preventDefault()
        meState.saved = false; meState.error = ''
        const a = $('pw1').value
        if (!$('pw0').value) return ($('error').textContent = '지금 비밀번호를 넣어 주세요.')
        if (a.length < 12 || !/[A-Za-z]/.test(a) || !/\d/.test(a)) return ($('error').textContent = '새 비밀번호는 영문과 숫자를 섞어 12자 이상이에요.')
        if (a !== $('pw2').value) return ($('error').textContent = '새 비밀번호가 서로 달라요.')
        $('pwSave').disabled = true
        try { await Api.changePassword($('pw0').value, a); meState.saved = true } catch (err) { meState.error = err.message }
        re()
      }
      $('leave').onclick = () => { meState.leaving = true; re() }
      const no = $('leaveNo'); if (no) { no.onclick = () => { meState.leaving = false; re() }; no.focus() }
      const lp = $('leavePw'); if (lp) lp.oninput = () => { $('leaveOk').disabled = !lp.value }
      const ok = $('leaveOk'); if (ok) ok.onclick = async () => {
        ok.disabled = true
        try {
          await Api.leave(lp.value)
          meState.leaving = false; meState.me = null; sessionStorage.clear(); Store.company = null; go('/login')
        } catch (err) { $('leaveError').textContent = err.message; ok.disabled = false }
      }
      return
    }
    $('pwSave').onclick = () => {
      meState.saved = false
      if (!$('pw0').value) return ($('error').textContent = '지금 비밀번호를 넣어 주세요.')
      if ($('pw1').value.length < 12 || !/[A-Za-z]/.test($('pw1').value) || !/\d/.test($('pw1').value)) return ($('error').textContent = '새 비밀번호는 영문과 숫자를 섞어 12자 이상이에요.')
      if ($('pw1').value !== $('pw2').value) return ($('error').textContent = '새 비밀번호가 서로 달라요.')
      meState.saved = true; re()
    }
    $('leave').onclick = () => { meState.leaving = true; re() }
    const no = $('leaveNo'); if (no) { no.onclick = () => { meState.leaving = false; re() }; no.focus() }
    document.querySelectorAll('.mail').forEach((b) => (b.onchange = () => { meState.mail[Number(b.dataset.i)] = b.checked }))
    const lp = $('leavePw'); if (lp) lp.oninput = () => { $('leaveOk').disabled = !lp.value }
    const ok = $('leaveOk'); if (ok) ok.onclick = () => { meState.leaving = false; adminState.members = adminState.members.filter((m) => m.email !== Store.company.email); signupMemo = null; sessionStorage.clear(); go('/login') }
  },
}

// COM_PWRESET_01 비밀번호 재설정: 메일의 링크(30분, 한 번만)를 누르면 열린다. 새 비밀번호를 두 번 넣는다.
// 서버(LIVE): 링크 주소의 ?reset=토큰 으로 GET /api/password/reset 확인 → POST /api/password/reset
let pwresetState = { step: 'form', user: '', error: '' } // form · expired · done
const resetToken = () => new URLSearchParams(location.search).get('reset') || ''
Pages['/pwreset'] = {
  title: '비밀번호 재설정',
  render() {
    const st = LIVE && !resetToken() && pwresetState.step === 'form' ? 'expired' : pwresetState.step
    const rule = '12자 이상, 영문+숫자'
    const body = st === 'expired'
      ? `<div class="notice orange small" role="alert">링크가 만료됐거나 이미 쓴 링크예요. 링크는 30분 동안 한 번만 쓸 수 있어요.</div>
         <a href="#/pwfind" class="btn primary big" id="submit">링크 다시 받기</a>`
      : st === 'done'
      ? `<div class="notice green small" role="status">비밀번호를 바꿨어요. 다른 기기의 로그인은 모두 끝냈어요.</div>
         <a href="#/login" class="btn primary big" id="submit">로그인하기</a>`
      : `<label>새 비밀번호<input id="pw1" type="password" placeholder="${rule}" autocomplete="new-password" /></label>
         <label>새 비밀번호 확인<input id="pw2" type="password" placeholder="한 번 더" autocomplete="new-password" /></label>
         <div class="error" id="error">${esc(pwresetState.error)}</div>
         <button class="btn primary big" id="submit">비밀번호 바꾸기</button>`
    const who = LIVE ? (pwresetState.user ? `${esc(pwresetState.user)} 계정` : '이 계정') : 'kim@example.com 계정'
    return `
      <main class="login">
        ${themeToggle('float')}
        <form class="login-box" id="form" novalidate>
          ${BRAND_LOGO}
          <div class="login-title">비밀번호 재설정</div>
          <div class="sub center">${who}의 새 비밀번호를 정해 주세요.</div>
          ${body}
          <div class="center small"><a href="#/login" id="toLogin">‹ 로그인으로 돌아가기</a></div>
          ${LIVE ? '' : '<p class="hint">시제품: <button class="link" type="button" id="showExpired">만료된 링크 예시 보기</button></p>'}
        </form>
      </main>`
  },
  mount() {
    const $ = (id) => document.getElementById(id)
    const token = resetToken()
    // 링크 주소의 토큰은 다 쓰거나 나가면 주소창에서 지운다
    const clearToken = () => { if (location.search) history.replaceState(null, '', location.pathname + location.hash) }
    if (LIVE && token && pwresetState.step === 'form' && !pwresetState.user) {
      Api.resetInfo(token).then((r) => { pwresetState.user = r.username; render() })
        .catch(() => { pwresetState.step = 'expired'; clearToken(); render() })
    }
    const ex = $('showExpired'); if (ex) ex.onclick = () => { pwresetState.step = 'expired'; render() }
    $('toLogin').onclick = () => { pwresetState = { step: 'form', user: '', error: '' }; clearToken() }
    $('form').onsubmit = async (e) => {
      e.preventDefault()
      if (pwresetState.step !== 'form') return
      const a = $('pw1').value
      const min = LIVE ? 12 : 8
      if (a.length < min || !/[A-Za-z]/.test(a) || !/\d/.test(a)) return ($('error').textContent = `영문과 숫자를 섞어 ${min}자 이상이에요.`)
      if (a !== $('pw2').value) return ($('error').textContent = '두 비밀번호가 서로 달라요.')
      if (LIVE) {
        $('submit').disabled = true
        try { await Api.resetPassword(token, a) } catch (err) {
          if (err.status === 410) { pwresetState.step = 'expired'; clearToken() } else pwresetState.error = err.message
          return render()
        }
        clearToken()
      }
      pwresetState.step = 'done'; render()
    }
    const sb = $('submit'); if (sb && sb.tagName === 'A') sb.onclick = () => { pwresetState = { step: 'form', user: '', error: '' }; clearToken() }
  },
}
