// CVT_PUBLISH_01 게시: 변환 마지막 단계. 게시한 자료는 학습 메뉴의 영상·퀴즈에 나타난다.
// 서버에 연결하면(LIVE) POST /api/courses/{id}/publish. 자동 점검(미리보기)을 모두 통과해야 게시할 수 있다.
// 예전 마지막 단계인 다운로드 화면은 download.js에 그대로 있고 흐름에서만 뺐다.
Pages['/publish'] = {
  title: '게시',
  render() {
    const s = previewState
    const c = LIVE ? s.course : null
    if (LIVE && (!c || c.manual !== Store.job?.id)) {
      return `${header()}<main class="page narrow">${steps(3)}<h1>게시</h1>
        <p class="sub">${s.error ? `<span class="error" role="alert">${esc(s.error)}</span>` : '불러오는 중…'}</p></main>`
    }
    const job = LIVE ? { name: c.process, rev: c.version } : publishJob()
    if (!job) return header() // mount에서 매뉴얼 변환으로 보낸다
    const published = (LIVE ? c : job).status === 'published'
    if (published) {
      return `${header()}<main class="page narrow">${steps(4)}<div class="done-box"><div class="big-icon">✓</div>
        <h1>게시했어요</h1><p class="sub">${esc(job.name)} · ${esc(job.rev)}<br>학습 메뉴의 영상과 퀴즈에서 볼 수 있어요.</p>
        <div class="bottom-btns center-btns"><a href="#/home" class="btn big">매뉴얼 변환으로</a><a href="#/learn/video" class="btn primary big">학습에서 보기</a></div></div></main>`
    }
    const D = previewData()
    const blocked = !LIVE ? '' : c.status !== 'review' ? '아직 게시할 수 있는 상태가 아니에요.'
      : s.checks && !s.checks.passed ? '자동 점검에서 확인할 것이 나왔어요. 아래 항목을 처리하면 게시할 수 있어요.' : ''
    // 걸린 점검 항목과 고칠 곳 (미리보기 점검 카드와 같은 문구·링크)
    const failed = LIVE && s.checks && !s.checks.passed ? s.checks.checks.filter((x) => !x.ok) : []
    return `${header()}<main class="page narrow">${steps(3)}<h1>게시</h1>
      <p class="sub">게시하면 학습 메뉴의 영상과 퀴즈에 올라가요.</p>
      <div class="card file-card"><div class="grow"><strong>${esc(job.name)}</strong>
        <div class="muted small">${esc(job.rev)} · 영상 ${D.scenes.length}장면 · 퀴즈 ${D.quiz.length}문제</div></div></div>
      ${LIVE && !blocked && s.checks?.written?.length ? `<div class="notice orange small">퀴즈 ${s.checks.written.join(', ')}번은 미리보기에서 원문과 비교해 확인했어요. <a href="#/preview" class="link">미리보기에서 다시 보기 ›</a></div>` : ''}
      ${blocked ? `<div class="notice orange small" id="publishBlocked">${blocked}
        ${failed.length ? `<ul class="check-list blocked-list">${failed.map((x) => `<li class="bad">⚠ ${esc(x.label)} ${checkFixLink(x, s.checks)}</li>`).join('')}</ul>` : ''}
        <a href="#/preview" class="link">미리보기에서 확인하기 ›</a></div>`
        : LIVE ? `<label class="check"><input id="publish-check" type="checkbox"> 영상과 퀴즈를 원문과 비교했어요.</label>` : ''}
      <p class="error" id="publishError" role="alert">${LIVE ? esc(s.error) : ''}</p>
      <div class="bottom-btns"><a href="#/preview" class="btn big">‹ 뒤로 가기</a>
        <button class="btn primary big" id="publish" type="button" ${LIVE ? 'disabled' : ''}>게시</button></div></main>
      <div class="modal-back" id="sameAsk" role="dialog" aria-modal="true" aria-labelledby="sameTitle" hidden><div class="modal">
        <h2 id="sameTitle">예전 자료를 내릴까요?</h2>
        <p>이름이 같은 자료를 이미 게시하고 있어요.</p><ul class="bulk-names" id="sameList"></ul>
        <p class="muted">내리면 학습 메뉴에서만 빠지고, 자료와 학습 기록은 남아요. 같이 두면 직원에게 같은 이름이 둘 다 보여요.</p>
        <div class="modal-btns"><button class="btn" type="button" id="sameCancel">취소</button><button class="btn" type="button" data-same="keep">둘 다 게시</button><button class="btn primary" type="button" data-same="down">예전 것 내리고 게시</button></div></div></div>`
  },
  mount() {
    bindLogout()
    const s = previewState
    if (LIVE) {
      if (!Store.job?.id) return go('/home')
      if (!s.course || s.course.manual !== Store.job.id) { if (!s.error) loadCourse(); return }
      if (s.course.status === 'review') loadChecks(s)
      bindQuizGo(s)
    }
    if (!LIVE && !publishJob()) return go('/home')
    const button = document.getElementById('publish')
    if (!button) return
    const check = document.getElementById('publish-check')
    if (check) check.onchange = () => { button.disabled = !check.checked || !s.checks?.passed }
    button.onclick = async () => {
      if (!LIVE) { publishJob().status = 'published'; return render() }
      await send()
    }
    // 이름이 같은 자료를 이미 게시했으면 서버가 same_name으로 알려 준다. 어떻게 할지 물어보고 다시 보낸다
    const box = document.getElementById('sameAsk')
    async function send(same) {
      button.disabled = true
      box.hidden = true
      document.getElementById('publishError').textContent = ''
      try { await Api.publish(s.course.id, same); await loadCourse() } catch (err) {
        if (!button.isConnected) return
        button.disabled = !check.checked
        if (err.code !== 'same_name') { document.getElementById('publishError').textContent = err.message; return }
        document.getElementById('sameList').innerHTML = err.same.map((one) => `<li><strong>${esc(one.process)}</strong> <span class="muted">(${esc(one.version)})</span></li>`).join('')
        box.hidden = false
        document.getElementById('sameCancel').focus()
      }
    }
    box.onkeydown = (e) => { if (e.key === 'Escape') document.getElementById('sameCancel').click() }
    document.getElementById('sameCancel').onclick = () => { box.hidden = true; button.focus() }
    box.querySelectorAll('[data-same]').forEach((b) => (b.onclick = () => send(b.dataset.same)))
  },
}
// 시제품에서 지금 게시할 작업. 고른 작업이 없으면 확인 중인 예시 작업을 쓴다. 지운 작업이면 없다(undefined)
const publishJob = () => {
  const jobs = SAMPLE_JOBS.filter((j) => !homeState.deleted.includes(j.id))
  return Store.job ? jobs.find((j) => j.id === Store.job.id) : jobs.find((j) => j.status === 'review')
}
