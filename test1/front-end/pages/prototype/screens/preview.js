// CVT_PREVIEW_01 콘텐츠 미리보기: 자동으로 만든 영상·미니게임·퀴즈를 보고 자막을 고친다
// 서버 연결 시(LIVE): 이 매뉴얼로 만든 가장 최근 교육영상(GET /api/courses → /api/courses/{id})를 보여 준다.
//   만드는 중이면 몇 초마다 다시 불러온다. 자동 점검은 GET /api/courses/{id}/checks, 재생 시간은 그 응답 또는 영상 정보로 보여 준다.
function freshPreview() {
  return { tab: 'video', scene: LIVE ? 0 : 2, editing: false, captions: null, course: null, error: '', loaded: false, confirmed: false, confirming: false, why: '', checks: null, seconds: null, quizError: '',
    stands: null, standsFor: '', pos: null, remake: null }
}
let previewState = freshPreview()

// 화면에 쓸 영상 장면·게임·퀴즈 (가짜 데이터 또는 서버 교육영상)
function previewData() {
  const c = previewState.course
  if (!LIVE || !c) {
    return { scenes: VIDEO_STEPS, games: GAMES, quiz: QUIZ, video: null, items: null }
  }
  const b = c.body
  const steps = b.study_steps || []
  const byId = Object.fromEntries(steps.map((st) => [st.id, st]))
  return {
    scenes: (b.scenes ?? steps).map((st, i) => ({ id: st.id || i + 1, name: `${st.id || i + 1}단계 ${st.title}`, caption: st.detail, caution: sceneCaution(st), start: st.start, end: st.end })),
    games: b.cards && b.cards.length ? [{ title: '작업 순서 맞추기', bars: (b.order || []).map((id) => byId[id]?.title || id) }] : [],
    quiz: (b.quiz || []).map((q) => ({ q: q.prompt, opts: q.choices, correct: q.correct, a: q.choices[q.correct], step: `${q.step}단계`, no: q.no, written: q.written, checked: q.checked, unknown: q.unknown || [] })),
    removedQuiz: b.removed_quiz || 0,
    removedList: b.removed_questions || [], // 관리자에게만 온다: 뺀 문제의 처음 번호(no)와 문제 글
    video: b.items?.video?.status === 'ready' ? Api.videoUrl(c.id) : null,
    items: b.items || null,
  }
}
const ITEM_STATUS = { ready: '완료', failed: '실패', generating: '만드는 중', pending: '대기' }

// 재생 시간: 서버(ffprobe)가 알려 준 값, 없으면 영상 파일 정보에서 읽은 값
function playTime(s) {
  const sec = s.checks?.video_seconds ?? s.course?.body?.video_seconds ?? s.seconds
  if (!sec) return s.course?.body?.items?.video?.status === 'ready' ? '재생 시간 확인 중…' : '영상 없음'
  const m = Math.floor(sec / 60), r = Math.round(sec % 60)
  return m ? `${m}분 ${r}초` : `${r}초`
}

// 걸린 점검 항목마다 고칠 수 있는 화면으로 보낸다(미리보기와 게시 화면이 같이 쓴다)
const CHECK_FIX = { issues: '/review', holds: '/review', revision: '/review', scenes: '/edit', quiz: '/edit', items: '/edit' }
function checkFixLink(x, c) {
  // 직접 확인할 퀴즈는 미리보기 퀴즈 탭의 아직 안 본 첫 문제로 간다
  if (x.id === 'written' && c.unchecked?.length) return `<a class="link" href="#/preview" data-quiz-go="${c.unchecked[0]}">고치러 가기 ›</a>`
  return CHECK_FIX[x.id] ? `<a class="link" href="#${CHECK_FIX[x.id]}">고치러 가기 ›</a>` : ''
}
// "고치러 가기"(퀴즈): 퀴즈 탭을 열고 그 문제로 내려간다. 미리보기에 있으면 주소가 같아 직접 다시 그린다
function bindQuizGo(s) {
  document.querySelectorAll('[data-quiz-go]').forEach((a) => (a.onclick = (e) => {
    s.tab = 'quiz'; s.editing = false; s.focusQuiz = Number(a.dataset.quizGo)
    if (location.hash === '#/preview') { e.preventDefault(); render() }
  }))
}

// 서버 자동 점검 결과 카드
function liveChecks(s) {
  if (s.course?.status === 'generating') return '<div class="card checks" id="checks"><h2>자동 점검</h2><p class="muted small">교육 자료를 다 만들면 점검해요.</p></div>'
  const c = s.checks
  if (!c) return '<div class="card checks" id="checks"><h2>자동 점검</h2><p class="muted small">점검하는 중…</p></div>'
  const bad = c.checks.filter((x) => !x.ok).length
  return `<div class="card checks" id="checks">
    <h2>자동 점검 ${c.passed ? '<span class="badge green">모두 통과</span>' : `<span class="badge orange">확인할 것 ${bad}개</span>`}</h2>
    <ul class="small check-list">${c.checks.map((x) => `<li class="${x.ok ? '' : 'bad'}">${x.ok ? '✓' : '⚠'} ${esc(x.label)}${x.detail ? ` · ${esc(x.detail)}` : ''}${x.ok ? '' : ` ${checkFixLink(x, c)}`}
      ${x.id === 'confirmed' ? `<ul class="confirmed-list">${(c.confirmed || []).map((v) => `<li>${v.step}단계 ${esc(v.title)} · <b>${esc(v.value)}</b> · 사유: ${esc(v.reason)} <a class="link" href="#/edit" data-fix="${v.step}">고치러 가기 ›</a></li>`).join('')}</ul>` : ''}</li>`).join('')}</ul>
    ${s.course?.body?.note ? `<div class="notice small" id="aiNote">AI 메모: ${esc(s.course.body.note)}</div>` : ''}
    ${c.held?.length ? `<div class="notice orange small missing">아직 확인 중이라 뺀 내용 ${c.held.length}개: ${c.held.map((h) => `${h.id}단계 ${esc(h.title)}`).join(', ')}<br>학습 화면에도 이렇게 알려요. <a class="link" href="#/review">확인하러 가기 ›</a></div>` : ''}
    ${c.unchecked?.length ? `<div class="notice orange small" id="written">퀴즈 ${c.unchecked.join(', ')}번은 정답이 글이거나 문제에 원문에서 찾지 못한 말이 있어 자동으로 확인하지 못했어요. 퀴즈 탭에서 원문과 비교한 뒤 '확인함'이나 '이 문제 빼기'를 눌러 주세요. 모두 확인해야 게시할 수 있어요.</div>` : ''}
    ${s.course ? reviewLogLink({ id: s.course.manual }) : ''}
    <p class="muted small">화면 넘침은 위 "교육 화면"에서 직접 열어 확인해 주세요.</p></div>`
}
Pages['/preview'] = {
  title: '미리보기',
  render() {
    const s = previewState
    if (LIVE && !s.course) {
      return `${header()}<main class="page">${steps(2)}<h1>미리보기</h1>
        <p class="sub" id="previewMsg">${s.error ? `<span class="error">${esc(s.error)}</span> <a href="#/review" class="link">내용 확인으로</a>` : '만든 자료를 불러오는 중…'}</p></main>`
    }
    const D = previewData()
    const VIDEO_STEPS = D.scenes, GAMES = D.games, QUIZ = D.quiz
    if (!s.captions) s.captions = VIDEO_STEPS.map((v) => v.caption)
    if (s.scene >= VIDEO_STEPS.length) s.scene = 0
    const job = Store.job || { name: '판넬 조립 작업지침서' }
    const generating = LIVE && s.course.status === 'generating'
    const playLinks = LIVE && ['review', 'published'].includes(s.course.status)
      ? [['video', '교육영상 재생', D.video], ['game', '미니게임 실행', GAMES.length], ['quiz', '퀴즈 풀기', QUIZ.length]]
        .filter(([kind, , available]) => available && (SHOW_GAME || kind !== 'game'))
        .map(([kind, title]) => `<a class="btn" href="${Api.player(s.course.id, kind)}">${title}</a>`).join(' ')
      : ''
    const itemNote = (kind) => (D.items && D.items[kind] && D.items[kind].status !== 'ready'
      ? `<div class="notice ${D.items[kind].status === 'failed' ? 'red' : 'blue'} small">${ITEM_STATUS[D.items[kind].status] || esc(D.items[kind].status)}${D.items[kind].error ? ' · ' + esc(D.items[kind].error) : ''}</div>` : '')

    const tabBtn = (id, label) => `<button class="${s.tab === id ? 'on' : ''}" data-tab="${id}">${label}</button>`
    let body = ''
    if (s.tab === 'video') {
      body = `
        <div class="card">
          ${itemNote('video')}
          <div class="row-between small"><strong id="sceneName">${esc(VIDEO_STEPS[s.scene]?.name || '')}</strong>${LIVE ? standBadge(s, VIDEO_STEPS[s.scene]) : ''}<span id="duration">${LIVE ? playTime(s) : '1분 12초'}</span></div>
          ${LIVE ? standButton(s, VIDEO_STEPS[s.scene]) : ''}
          ${D.video && s.course?.body?.parts?.length > 1 ? `<div class="row">${s.course.body.parts.map((_, i) => `<button class="btn" data-part="${i}">${i + 1}편</button>`).join('')}</div>` : ''}
          ${LIVE && s.pos ? standPanel(s)
            : D.video
            ? `<video class="video" controls playsinline preload="metadata" src="${D.video}"></video>`
            : `<div class="video"><span class="marker">①</span><span class="muted">${LIVE ? '영상이 아직 없어요. 아래 장면별 자막만 먼저 보여 드려요.' : '영상 화면 (매뉴얼 그림 + 번호 표시 + 음성 해설)'}</span></div>`}
          ${!LIVE && s.editing
            ? `<div class="caption-edit"><input id="capInput" value="${esc(s.captions[s.scene])}" /><button class="btn primary" id="capSave">저장 (이 장면 음성만 다시 만들기)</button></div>`
            : LIVE ? `<p class="caption" id="sceneText" ${s.captions[s.scene] ? '' : 'hidden'}>${esc(s.captions[s.scene])}</p>
              <p class="notice orange small scene-caution" id="sceneCaution" ${VIDEO_STEPS[s.scene]?.caution ? '' : 'hidden'}><strong>주의사항</strong> <span>${esc(VIDEO_STEPS[s.scene]?.caution)}</span></p>` : `<button class="caption" id="capEdit">${esc(s.captions[s.scene])} ✎</button>`}
          <div class="scenes">${VIDEO_STEPS.map((v, i) => `<button class="${i <= s.scene ? 'on' : ''}${LIVE && standOf(s, v.id)?.saved ? ' moved' : ''}" data-scene="${i}" title="${esc(v.name)}${LIVE && standOf(s, v.id)?.saved ? ' · 직접 조정' : ''}"></button>`).join('')}</div>
        </div>`
    } else if (s.tab === 'game') {
      body = `
        <div class="card">
          ${itemNote('game')}
          ${GAMES.map((g, i) => `<strong>${i + 1}게임 · ${esc(g.title)}</strong><ol class="preview-list">${g.bars.map((b) => `<li>${esc(b)}</li>`).join('')}</ol>`).join('')}
          <p class="muted small">직원에게는 순서를 섞어서 보여 주고, 틀리면 이유를 알려 줘요.</p>
        </div>`
    } else {
      const canCheck = LIVE && s.course.status === 'review' // 게시 전에만 확인·빼기·되돌리기
      body = `
        <div class="card">
          ${itemNote('quiz')}
          ${QUIZ.map((q, i) => `<div class="preview-q" id="quizQ${i + 1}"><strong>${i + 1}. ${esc(q.q)}</strong>
            <ul class="preview-choices">${(q.opts || [q.a]).map((one, n) => {
              const right = q.correct == null ? one === q.a : n === q.correct
              return `<li${right ? ' class="right"' : ''}>${esc(one)}${right ? ' <b>✓ 정답</b>' : ''}</li>`
            }).join('')}</ul><div class="small">근거: ${esc(q.step)}</div>${quizCheck(q, s)}</div>`).join('')}
          ${D.removedQuiz ? `<p class="muted small">뺀 문제 ${D.removedQuiz}개는 직원에게 보이지 않아요.${canCheck ? ' 되돌리면 다시 퀴즈에 들어가고, 원문과 비교해 확인해야 해요.' : ''}</p>` : ''}
          ${canCheck && D.removedList.length ? `<ul class="removed-list small" id="removedQuiz">${D.removedList.map((q) => `<li><span class="muted">뺀 문제</span> ${esc(q.prompt)}
            <button class="link" type="button" data-qcheck="none" data-no="${q.no}">되돌리기</button></li>`).join('')}</ul>` : ''}
          ${s.quizError ? `<p class="error" role="alert">${esc(s.quizError)}</p>` : ''}
        </div>`
    }

    return `
      ${header()}
      <main class="page">
        ${steps(2)}
        <h1>미리보기</h1>
        <p class="sub">${esc(job.name)} · ${generating ? `교육영상과 퀴즈를 만드는 중이에요. <span id="making" role="status">${esc(s.course.progress || '')}</span>` : '만든 영상과 퀴즈를 확인해 주세요.'}</p>
        ${s.error ? `<p class="error" role="alert">${esc(s.error)}</p>` : ''}
        ${LIVE ? remakeNotice(s) : ''}
        <div class="publish">
          <section class="card gray">
            <div class="tabs">${tabBtn('video', '교육영상')}${SHOW_GAME ? tabBtn('game', '미니게임') : ''}${tabBtn('quiz', '퀴즈')}</div>
            ${body}
          </section>
          <aside class="side-col">
            <div class="card">
              <h2>만든 자료</h2>
              <div class="row-between"><span>▶ 교육영상</span><span class="muted">${VIDEO_STEPS.length}장면${LIVE ? ` · ${playTime(s)}` : ' · 1분 12초'}</span>${LIVE ? '' : '<a href="#/edit" class="link" data-edit="video">수정</a>'}</div>
              ${SHOW_GAME ? `<div class="row-between"><span>🎮 미니게임</span><span class="muted">순서 맞추기 ${GAMES.length}게임</span><a href="#/edit" class="link" data-edit="game">수정</a></div>` : D.items?.game?.status === 'failed' ? '<div class="notice orange small">화면에서 뺀 미니게임을 서버가 만들지 못했어요. 서버는 미니게임까지 준비돼야 게시를 허용해서, 다시 만들어야 해요.</div>' : ''}
              <div class="row-between"><span>✎ 퀴즈</span><span class="muted">${QUIZ.length}문제</span>${LIVE ? '' : '<a href="#/edit" class="link" data-edit="quiz">수정</a>'}</div>
              ${LIVE ? '<a href="#/edit" class="btn" id="editSteps">작업 내용 고치기</a><p class="muted small">고친 뒤 승인하면 영상과 퀴즈를 다시 만들어요.</p>' : ''}
            </div>
            ${LIVE ? standCard(s) : ''}
            ${LIVE ? `<div class="card"><h2>교육 화면</h2>${playLinks || '<p>만든 교육 자료가 여기에 나와요.</p>'}</div>` : ''}
            ${LIVE && ['review', 'published', 'failed'].includes(s.course.status) ? `
              <details class="card" id="studio-media">
                <summary>따로 만든 사진·음성을 영상에 넣기 ${noApi('사진과 음성 넣기')}</summary>
                <p>승인한 단계를 1~32개 골라, 작업실에 올려 둔 사진과 음성으로 영상을 다시 만드는 기능이에요. 아직 만들고 있어서 지금은 쓸 수 없어요.</p>
                <form><label>작업실에 저장한 이름과 판 <input name="collection" maxlength="80" required value="${esc((s.course.process + ' ' + s.course.version).slice(0, 80))}"></label>
                  <button class="btn" type="submit">사진과 음성 불러오기</button></form>
                <p role="status"></p><div data-media-steps></div>
                <button class="btn primary" type="button" data-media-render hidden>고른 자료로 영상 만들기</button>
              </details>` : ''}
            <div class="grow"></div>
            ${LIVE ? liveChecks(s) : `<div class="card checks" id="checks">
              <h2>자동 점검 ${s.confirmed ? '<span class="badge green">모두 통과</span>' : '<span class="badge orange">확인할 것 1개</span>'}</h2>
              <ul class="small check-list">
                <li>✓ 확인 항목 모두 처리 · 수치 항목 보류 없음</li>
                <li>✓ 화면 넘침 없음 · 음성·화면 맞음 · 퀴즈 근거 확인</li>
                ${s.confirmed ? `<li>✓ 원문과 다른 수정 값 확정함 (퀴즈 1번 45 N·m · 사유: ${esc(s.why)})</li>` : `<li class="bad">⚠ 원문과 다른 수정 값 1개 · 퀴즈 1번 정답 45 N·m (원문 40 N·m)
                  <div class="check-btns"><a href="#/edit" class="link" id="fixGo" data-edit="quiz">고치러 가기 ›</a><button class="link" id="confirmVal">원문과 다르지만 이 값으로 확정</button></div>
                  ${s.confirming ? '<div class="hold-box" id="whyBox"><input class="choice-input" id="confirmWhy" placeholder="확정 사유 (필수) 예: 12쪽 개정 표 기준" /><span class="muted small">사유와 확정한 사람, 일시는 확인 기록에 남아요.</span><button class="btn" id="confirmOk" disabled>이 값으로 확정</button></div>' : ''}</li>`}
              </ul>
            </div>`}
            <div class="bottom-btns side-btns">
              <a href="#/review" class="btn big" id="back">‹ 뒤로 가기</a>
              ${LIVE ? (s.course.status === 'review' ? '<a class="btn primary big" href="#/publish">게시로 가기 ›</a>' : '<a class="btn primary big" href="#/home">매뉴얼 변환으로</a>') : `<button class="btn primary big" id="done" ${s.confirmed ? '' : 'disabled'}>게시로 가기 ›</button>`}
            </div>
          </aside>
        </div>
      </main>`
  },
  mount() {
    bindLogout()
    editState.from = 'preview' // 작업 내용을 고친 뒤 여기로 돌아온다
    const s = previewState
    if (LIVE) {
      if (!Store.job || !Store.job.id) return go('/home')
      if (s.error && !s.course) return // 불러오기 실패 안내를 보여 주는 중
      if (!s.course || s.course.manual !== Store.job.id || s.course.status === 'generating') {
        if (s.course && s.course.manual !== Store.job.id) { Object.assign(s, freshPreview()); render(); return }
        if (previewLoading !== s && !(s.course && previewTimer)) loadCourse() // 부르는 중이거나 곧 다시 부를 거면 또 부르지 않는다
        if (!s.course) return
      }
      bindStudioMedia(s.course)
      if (s.course.status !== 'generating') loadChecks(s)
      if (['review', 'published'].includes(s.course.status)) loadStands(s)
      bindStands(s)
      const v = document.querySelector('video.video')
      if (v) v.onerror = () => document.querySelectorAll('#duration').forEach((el) => (el.textContent = '재생 시간을 읽지 못했어요'))
      if (v) v.onloadedmetadata = () => { if (!s.seconds && isFinite(v.duration)) { s.seconds = v.duration; document.querySelectorAll('#duration').forEach((el) => (el.textContent = playTime(s))) } }
    }
    document.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => { s.tab = b.dataset.tab; s.editing = false; render() }))
    // 장면을 누르면 영상도 그 장면으로 옮기고, 영상이 흘러가면 장면 이름과 설명이 따라간다 (영상이 끊기지 않게 다시 그리지 않는다)
    const scenes = previewData().scenes
    const player = LIVE ? document.querySelector('video.video') : null
    const showScene = (i) => {
      if (LIVE && s.pos) return // 위치를 조정하는 동안은 영상이 흘러가도 장면(제목·자막)을 바꾸지 않는다
      const before = s.scene
      s.scene = i
      if (LIVE && s.stands && standOf(s, scenes[before]?.id) !== standOf(s, scenes[i]?.id) && !s.pos) return render() // 위치 조정 버튼·배지를 그 장면 것으로
      document.getElementById('sceneName').textContent = scenes[i].name
      const text = document.getElementById('sceneText')
      text.textContent = scenes[i].caption
      const caution = document.getElementById('sceneCaution')
      if (caution) {
        text.hidden = !scenes[i].caption
        caution.hidden = !scenes[i].caution
        caution.querySelector('span').textContent = scenes[i].caution
      }
      document.querySelectorAll('[data-scene]').forEach((b) => b.classList.toggle('on', Number(b.dataset.scene) <= i))
    }
    const parts = s.course?.body?.parts || [0]
    let part = 0
    const playAt = (time, play) => {
      const index = Math.max(0, parts.findLastIndex(start => start <= time))
      if (part !== index) {
        part = index
        player.src = Api.videoUrl(s.course.id) + '?part=' + (part + 1)
      }
      const local = time - parts[part]
      if (player.readyState) player.currentTime = local
      else player.onloadedmetadata = () => { player.onloadedmetadata = null; player.currentTime = local }
      if (play) player.play().catch(() => {})
    }
    document.querySelectorAll('[data-part]').forEach(b => {
      b.onclick = () => playAt(parts[Number(b.dataset.part)], true)
    })
    if (player) player.onended = () => {
      if (part + 1 < parts.length) playAt(parts[part + 1], true)
    }
    if (player) player.ontimeupdate = () => {
      if (player.seeking) return // 장면을 눌러 옮기는 중에는 예전 시간이 한 번 더 올 수 있다
      const i = scenes.findIndex((v) => parts[part] + player.currentTime >= v.start && parts[part] + player.currentTime < v.end)
      if (i >= 0 && i !== s.scene) showScene(i)
    }
    document.querySelectorAll('[data-scene]').forEach((b) => (b.onclick = () => {
      const i = Number(b.dataset.scene)
      if (LIVE && s.pos) return // 위치를 조정하는 동안은 장면을 바꾸지 않는다(닫기를 먼저)
      if (player) { playAt(scenes[i].start + 0.05, !player.paused); return showScene(i) }
      s.scene = i; s.editing = false; render()
    }))
    const edit = document.getElementById('capEdit')
    if (edit) edit.onclick = () => { s.editing = true; render() }
    const save = document.getElementById('capSave')
    if (save) save.onclick = () => { s.captions[s.scene] = document.getElementById('capInput').value; s.editing = false; render() }
    document.querySelectorAll('[data-edit]').forEach((a) => (a.onclick = () => { editState.tab = a.dataset.edit; editState.sel = 0 }))
    document.querySelectorAll('[data-fix]').forEach((a) => (a.onclick = () => { editState.step = Number(a.dataset.fix) }))
    const cv = document.getElementById('confirmVal')
    if (cv) cv.onclick = () => { s.confirming = !s.confirming; render() }
    const cw = document.getElementById('confirmWhy')
    if (cw) cw.oninput = () => { document.getElementById('confirmOk').disabled = !cw.value.trim() }
    const co = document.getElementById('confirmOk')
    if (co) co.onclick = () => { s.why = cw.value.trim(); s.confirmed = true; s.confirming = false; render() } // 사유·누른 사람·일시를 확인 기록에 남긴다
    const done = document.getElementById('done')
    if (done) done.onclick = () => go('/publish')
    bindQuizGo(s)
    const focus = s.tab === 'quiz' && s.focusQuiz && document.getElementById(`quizQ${s.focusQuiz}`)
    if (focus) {
      s.focusQuiz = 0
      focus.scrollIntoView({ block: 'center' })
      focus.querySelector('button')?.focus({ preventScroll: true })
    }
    document.querySelectorAll('[data-qcheck]').forEach((b) => (b.onclick = async () => {
      document.querySelectorAll('[data-qcheck]').forEach((one) => (one.disabled = true))
      try {
        s.checks = { ...(await Api.checkQuestion(s.course.id, b.dataset.no, b.dataset.qcheck)), id: s.course.id + s.course.status }
        s.course = await Api.course(s.course.id)
        s.quizError = ''
      } catch (err) {
        s.quizError = err.message
      }
      redrawPreview()
    }))
  },
}

// 정답이 글이거나 문제 글에 원문에 없는 말이 있어 자동으로 확인하지 못한 문제: 관리자가 원문과 비교하고 '확인함'이나 '이 문제 빼기'를 누른다 (게시 전에만)
function quizCheck(q, s) {
  if (!LIVE || !q.written || s.course?.status !== 'review') return ''
  if (q.checked) return `<div class="small"><span class="badge green">확인함</span> <button class="link" type="button" data-qcheck="none" data-no="${q.no}">되돌리기</button></div>`
  const words = q.unknown?.length ? ` <span class="muted">원문에서 찾지 못한 말: ${q.unknown.map(esc).join(', ')}</span>` : ''
  return `<div class="check-btns small"><span class="badge orange">원문과 비교 필요</span>${words}
    <button class="btn" type="button" data-qcheck="checked" data-no="${q.no}">확인함</button>
    <button class="btn" type="button" data-qcheck="removed" data-no="${q.no}">이 문제 빼기</button></div>`
}

// 자동 점검 결과를 한 번만 불러온다 (미리보기와 게시 화면이 같이 쓴다)
function loadChecks(s) {
  const want = s.course.id + s.course.status
  if (s.checkingFor === want) return
  s.checkingFor = want; s.checks = null
  Api.checks(s.course.id).then((c) => { if (previewState === s && s.course?.id + s.course?.status === want) { s.checks = { ...c, id: want }; redrawPreview() } })
    .catch((err) => { s.checks = { id: want, passed: false, checks: [{ ok: false, label: '자동 점검을 불러오지 못했어요', detail: err.message }] }; redrawPreview() })
}

function bindStudioMedia(course) {
  const panel = document.getElementById('studio-media')
  if (!panel) return
  const form = panel.querySelector('form')
  const box = panel.querySelector('[data-media-steps]')
  const generate = panel.querySelector('[data-media-render]')
  const status = panel.querySelector('[role=status]')
  const collection = form.elements.collection
  collection.oninput = () => {
    box.replaceChildren()
    generate.hidden = true
    status.textContent = ''
  }
  form.onsubmit = async (event) => {
    event.preventDefault()
    const name = collection.value.trim()
    if (!name) {
      status.textContent = '작업실에 저장한 이름을 적어 주세요.'
      return
    }
    try {
      const [assets, manual] = await Promise.all([
        Api.call('/studio-assets?collection=' + encodeURIComponent(name)), Api.manual(course.manual),
      ])
      if (collection.value.trim() !== name) return
      box.replaceChildren(...manual.outline.map((step, index) => {
        const row = document.createElement('div')
        const label = document.createElement('label')
        const checkbox = document.createElement('input')
        checkbox.type = 'checkbox'
        checkbox.value = index + 1
        label.append(checkbox, ` ${index + 1}. ${step.title} · ${step.locator}`)
        row.append(label)
        for (const [kind, title, empty] of [['image', '장면 사진', '사진 없이'], ['voice', '장면 음성', '자동 합성']]) {
          if (kind === 'image' && step.image) continue
          const select = document.createElement('select')
          select.name = kind
          select.setAttribute('aria-label', title)
          select.add(new Option(empty, ''))
          for (const asset of assets.filter(asset => asset.locator === step.locator && asset.kind === kind)) {
            select.add(new Option(`${asset.origin} · ${asset.id.slice(0, 8)}`, asset.id))
          }
          row.append(select)
        }
        return row
      }))
      status.textContent = assets.length ? '' : '이 이름으로 저장한 사진과 음성이 없어요.'
      generate.hidden = false
    } catch (error) {
      status.textContent = error.message
    }
  }
  generate.onclick = async () => {
    const chosen = [...box.querySelectorAll('input:checked')]
    if (!chosen.length || chosen.length > 32) {
      status.textContent = '1~32개 작업 단계를 골라 주세요.'
      return
    }
    generate.disabled = true
    try {
      await Api.generate(course.manual, {
        base: course.id, kind: 'video', steps: chosen.map(input => Number(input.value)),
        media: { collection: collection.value.trim(), confirmed: true, choices: chosen.map(input => ({
          image: input.closest('div').querySelector('[name=image]')?.value || null,
          voice: input.closest('div').querySelector('[name=voice]').value || null,
        })) },
      })
      await loadCourse()
    } catch (error) {
      status.textContent = error.message
      generate.disabled = false
    }
  }
}
// 서버에서 이 매뉴얼의 최신 교육영상을 불러온다. 만드는 중이면 3초 뒤 다시.
let previewTimer = null
let previewLoading = null // 지금 불러오고 있는 상태(previewState)
// 불러오는 사이에 다른 화면으로 갔으면 그 화면을 다시 그리지 않는다. 다시 그리면 적던 글과 열린 창이 사라진다
function redrawPreview() { if (['#/preview', '#/publish'].includes(location.hash)) render() }

async function loadCourse() {
  const s = previewState
  clearTimeout(previewTimer)
  previewTimer = null
  previewLoading = s
  try {
    const list = await Api.courses()
    let row = list.find((c) => c.manual === Store.job.id)
    if (!row) throw new Error('아직 만든 교육 자료가 없어요. 내용 확인에서 승인하고 교육 자료를 만들어 주세요.')
    // 영상만 다시 만드는 중이거나 실패했으면 원래 자료를 그대로 보여 주고 위에 알린다(원래 자료는 바뀌지 않는다)
    const source = row.source && ['generating', 'failed'].includes(row.status) && list.find((c) => c.id === row.source && ['review', 'published'].includes(c.status))
    const was = s.remake ? s.remake.id + s.remake.status : ''
    s.remake = source ? { status: row.status, error: row.error, progress: row.progress, id: row.id } : null
    const remade = was !== (s.remake ? s.remake.id + s.remake.status : '') // 다시 만들기가 시작·실패했으면 알림과 버튼을 다시 그린다
    if (source) row = source
    const fresh = row.status === 'generating' ? { ...row, body: s.course?.body || { study_steps: [], quiz: [], cards: [] } } : await Api.course(row.id)
    const changed = !s.course || s.course.id !== fresh.id || s.course.status !== fresh.status
    s.course = fresh
    s.error = ''
    if (changed || remade) { if (changed) s.captions = null; s.standsFor = ''; redrawPreview() }
    else if (document.getElementById('remakeNote')) document.getElementById('remakeNote').outerHTML = remakeNotice(s) || '<span id="remakeNote" hidden></span>'
    else if (document.getElementById('making')) document.getElementById('making').textContent = fresh.progress || ''
  } catch (err) {
    s.error = err.message
    const making = s.course && document.getElementById('making')
    if (making) making.textContent = '진행 상황을 확인하지 못했어요. 잠시 뒤 다시 확인해요.' // 보던 화면은 그대로 둔다
    else redrawPreview()
  }
  if (previewLoading === s) previewLoading = null
  if (s === previewState && (s.course?.status === 'generating' || s.remake?.status === 'generating') && location.hash === '#/preview') previewTimer = setTimeout(loadCourse, 3000)
}

// ---- 작업자 위치 조정(관리자, 설비 설정에 작업 위치가 있는 함체 장면만) ----
// 서버가 영상과 같은 그리기 코드로 만든 도착 정지 그림 위에서 작업자를 끌거나 방향키로 옮긴다. 바닥 좌표(x, y)만 주고받는다.
const STAND_STEP = 6 // 방향키 한 번(그림 단위, 바닥 표시 칸 크기). Shift를 누르면 2
const COS30 = Math.cos(Math.PI / 6)

function standOf(s, step) { return s.stands?.scenes.find((one) => one.step === step) }

function loadStands(s) {
  const want = s.course.id + s.course.status
  if (s.standsFor === want) return
  s.standsFor = want
  Api.stands(s.course.id).then((r) => { if (previewState === s && s.standsFor === want) { s.stands = r; redrawPreview() } })
    .catch((err) => { if (previewState === s) { s.stands = { scenes: [], recheck: [], remake: {}, error: err.message }; redrawPreview() } })
}

function standBadge(s, scene) {
  const one = scene && standOf(s, scene.id)
  return one?.saved ? ' <span class="badge orange" id="standBadge">직접 조정</span>' : ''
}

function standButton(s, scene) {
  if (!s.stands || !scene || s.pos) return ''
  const one = standOf(s, scene.id)
  if (!one) return ''
  if (!one.adjustable) return `<div class="row small stand-row"><button class="btn" type="button" id="standOpen" disabled>작업자 위치 조정</button><span class="muted" id="standOff">${esc(one.reason)}</span></div>`
  return `<div class="row small stand-row"><button class="btn" type="button" id="standOpen">작업자 위치 조정</button>${one.stale ? `<span class="error">저장한 자리에 지금은 설 수 없어요(${esc(one.stale)}). 영상은 자동 자리로 만들어요.</span>` : ''}${one.draw_off ? `<span class="notice orange small" id="standDrawOff">${one.saved ? '저장한' : '자동'} 자리로는 함체 그림에서 ${esc(one.draw_off)}. 이 장면은 지금 방식 그림으로 만들어요. 다른 자리로 옮겨 저장하고 다시 만들면 함체 그림이 돼요.</span>` : ''}</div>`
}

function standPanel(s) {
  const p = s.pos
  const auto = `x ${p.auto[0].toFixed(1)} · y ${p.auto[1].toFixed(1)}`
  const note = p.error ? `<div class="notice red small" role="alert" id="standError"><b>${esc(p.error)}.</b> 그 자리에는 설 수 없어서 마지막으로 설 수 있던 자리로 되돌렸어요.</div>`
    : `<div class="notice blue small" id="standHint">작업자를 끌거나 방향키(←↑→↓)로 옮겨 보세요. 초록색 바닥에만 설 수 있어요. 놓으면 자세와 팔을 다시 그려요.</div>`
  return `<div class="stand-panel" id="standPanel">
    <div class="stand-art" id="standArt" tabindex="0" role="application" aria-label="작업자 자리 옮기기 (방향키)"${p.size ? ` style="aspect-ratio: ${p.size[0]} / ${p.size[1]}"` : ''}>
      ${p.image ? `<img id="standImg" src="${p.image}" alt="도착해 멈춘 모습" draggable="false">` : '<div class="muted">그림을 만드는 중…</div>'}
      <span class="stand-ring" id="standRing" hidden></span>
      <span class="stand-hint">예상 도착 모습 · 영상과 같은 그리기 코드로 서버가 만든 그림${p.busy ? ' · 다시 그리는 중…' : ''}</span>
    </div>
    <div class="stand-side">
      ${note}
      <dl><dt>바닥 자리</dt><dd><b id="standXY">x ${p.x.toFixed(1)} · y ${p.y.toFixed(1)}</b> (${p.saved && !p.dirty ? '저장한 자리' : p.dirty ? '옮긴 자리' : '자동 자리'})</dd>
        <dt>손</dt><dd id="standReach">${p.reach ? '작업 위치에 닿아요 ✓' : '<span class="badge orange">손이 닿지 않아요</span> 영상에서 팔을 늘리거나 닿는 모습을 그리지 않아요.'}</dd>
        <dt>자동 자리</dt><dd>${auto}</dd></dl>
      ${p.dirty ? '<div class="notice orange small" id="standDirty">저장하지 않은 변경이 있어요. 다른 화면으로 가면 저장할지 물어봐요.</div>' : ''}
      ${p.message ? `<p class="small" role="status" id="standMsg">${esc(p.message)}</p>` : ''}
      <button class="btn primary" type="button" id="standSave" ${p.dirty && !p.busy ? '' : 'disabled'}>저장</button>
      <button class="btn" type="button" id="standReset" ${(p.saved || p.dirty) && !p.busy ? '' : 'disabled'}>자동 위치로 되돌리기</button>
      <button class="btn" type="button" id="standSame" ${p.busy ? 'disabled' : ''}>같은 작업 위치의 단계에도 적용</button>
      <button class="btn" type="button" id="standClose">닫기</button>
      <p class="muted small">저장만으로는 영상이 바뀌지 않아요. 영상을 다시 만들어야 반영돼요.</p>
    </div>
    ${p.same ? sameDialog(p) : ''}
  </div>`
}

function sameDialog(p) {
  const rows = p.same.items
  return `<div class="stand-dim"><div class="stand-dialog" role="dialog" aria-modal="true" aria-labelledby="sameTitle">
    <h2 id="sameTitle">같은 작업 위치의 단계에도 적용할까요?</h2>
    <p class="small">${p.step}단계와 같은 함체·같은 칸·같은 높이를 쓰는 단계예요. 확인하면 ${p.step}단계와 아래 단계에 지금 자리(x ${p.x.toFixed(1)} · y ${p.y.toFixed(1)})를 저장해요.</p>
    ${rows.length ? `<table class="small"><tr><th>단계</th><th>지금</th><th>바뀐 뒤</th></tr>
      ${rows.map((r) => `<tr><td><b>${r.step}단계</b> ${esc(r.title)}</td><td>${r.saved ? '저장한 자리' : '자동 자리'} x ${r.now[0].toFixed(1)} · y ${r.now[1].toFixed(1)}</td>
        <td>${r.reason ? `<span class="badge red">적용할 수 없어요: ${esc(r.reason)}</span>` : r.reach ? '작업 위치에 닿아요 ✓' : '<span class="badge orange">손이 닿지 않아요</span>'}</td></tr>`).join('')}</table>`
      : '<p class="small" id="sameNone">같은 작업 위치를 쓰는 다른 단계가 없어요.</p>'}
    <div class="row stand-dialog-btns"><button class="btn" type="button" id="sameCancel">취소</button>
      ${rows.some((r) => !r.reason) ? `<button class="btn primary" type="button" id="sameApply">${rows.filter((r) => !r.reason).map((r) => r.step).join(', ')}단계에 적용</button>` : ''}</div>
  </div></div>`
}

function standCard(s) {
  if (!s.stands || !s.course || !['review', 'published'].includes(s.course.status)) return ''
  const all = s.stands.scenes || []
  if (!all.some((one) => one.adjustable) && !s.stands.recheck?.length) return ''
  const moved = all.filter((one) => one.saved)
  const r = s.stands.remake || {}
  return `<div class="card" id="standCard"><h2>작업자 위치</h2>
    <p class="small">${moved.length ? `직접 조정한 장면 ${moved.length}개 (${moved.map((one) => one.step + '단계').join(', ')})` : '직접 조정한 장면이 없어요.'}</p>
    ${s.stands.recheck?.length ? `<div class="notice orange small" id="standRecheck">다시 승인해서 예전 위치는 쓰지 않아요. 다시 볼 단계: ${s.stands.recheck.join(', ')}</div>` : ''}
    ${r.needed ? '<div class="notice orange small" id="standRemakeNote">영상을 다시 만들어야 반영돼요. 퀴즈와 확인·빼기 결정은 그대로 둬요.</div>' : ''}
    <button class="btn primary" type="button" id="standRemake" ${r.needed && !r.making && s.remake?.status !== 'generating' && !s.pos?.dirty ? '' : 'disabled'}>위치를 반영해 영상 다시 만들기</button>
    <p class="muted small">새 영상은 검토한 뒤에 게시해요. 만드는 동안과 실패해도 지금 영상은 그대로예요.</p></div>`
}

function remakeNotice(s) {
  const r = s.remake
  if (!r) return ''
  if (r.status === 'failed') return `<div class="notice red small" id="remakeNote" role="alert">위치를 반영한 새 영상을 만들지 못했어요. ${esc(r.error || '')} 지금 자료는 그대로예요. 아래 버튼으로 다시 만들 수 있어요.</div>`
  return `<div class="notice blue small" id="remakeNote" role="status">위치를 반영한 새 영상을 만드는 중이에요. ${esc(r.progress || '')} 다 만들면 여기에 보여요. 지금 자료는 그대로예요.</div>`
}

// 그림 픽셀(원본 크기) ↔ 바닥 좌표. 서버(ai/ai/stand_edit.py to_floor)와 같은 계산
function floorOf(p, px, py) {
  const sx = p.box[0] + px * p.box[2] / p.size[0], sy = p.box[1] + py * p.box[3] / p.size[1]
  const u = sx / COS30
  return [Math.round((u + 2 * sy) / 2 * 10) / 10, Math.round((2 * sy - u) / 2 * 10) / 10]
}
function pixelOf(p, x, y) {
  const sx = (x - y) * COS30, sy = (x + y) / 2
  return [(sx - p.box[0]) * p.size[0] / p.box[2], (sy - p.box[1]) * p.size[1] / p.box[3]]
}

function setUnsaved(s) {
  unsaved = s.pos?.dirty ? { save: async () => { await saveStand(s); return !s.pos?.dirty }, drop: () => { s.pos = null } } : null
}

async function openStand(s, step) {
  const one = standOf(s, step)
  const index = previewData().scenes.findIndex((v) => v.id === step)
  if (index >= 0) s.scene = index // 제목·자막·배지가 조정하는 장면 것이 되게
  s.pos = { step, x: one.stand[0], y: one.stand[1], auto: one.auto, saved: one.saved, version: one.version, reach: one.reach, dirty: false, busy: true, last: one.stand }
  render()
  try {
    const r = await Api.standImage(s.course.id, step)
    Object.assign(s.pos, { image: r.image, box: r.box, size: r.size, reach: r.reach, busy: false })
  } catch (err) { Object.assign(s.pos, { busy: false, message: err.message }) }
  render()
}

async function moveStand(s, x, y) {
  const p = s.pos
  p.busy = true; p.error = ''; p.message = ''
  showRing(p, x, y)
  try {
    const r = await Api.standPreview(s.course.id, p.step, x, y)
    if (s.pos !== p) return
    if (!r.ok) { p.error = r.reason; p.x = p.last[0]; p.y = p.last[1] } // 마지막으로 설 수 있던 자리로
    else {
      Object.assign(p, { image: r.image, box: r.box, size: r.size, reach: r.reach, x: r.stand[0], y: r.stand[1], last: r.stand })
      p.dirty = !p.saved ? !(r.stand[0] === p.auto[0] && r.stand[1] === p.auto[1]) : !(r.stand[0] === p.saved[0] && r.stand[1] === p.saved[1])
    }
  } catch (err) { p.message = err.message; p.x = p.last[0]; p.y = p.last[1] }
  p.busy = false
  setUnsaved(s)
  render()
  document.getElementById('standArt')?.focus()
}

function showRing(p, x, y) {
  const ring = document.getElementById('standRing'), img = document.getElementById('standImg')
  if (!ring || !img || !p.box) return
  const k = img.clientWidth / p.size[0]
  const [px, py] = pixelOf(p, x, y)
  ring.style.left = `${px * k}px`; ring.style.top = `${py * k}px`; ring.hidden = false
}

async function saveStand(s) {
  const p = s.pos
  p.busy = true; render()
  try {
    const r = await Api.saveStand(s.course.id, p.step, p.x, p.y, p.version)
    Object.assign(p, { saved: r.saved, version: r.version, reach: r.reach, dirty: false, message: '저장했어요. 영상을 다시 만들어야 반영돼요.' })
    s.standsFor = ''; loadStands(s)
  } catch (err) { p.message = err.message }
  p.busy = false
  setUnsaved(s)
  render()
}

async function resetStand(s) {
  const p = s.pos
  if (p.saved) {
    p.busy = true; render()
    try {
      await Api.resetStand(s.course.id, p.step, p.version)
      Object.assign(p, { saved: null, version: 0 })
      s.standsFor = ''; loadStands(s)
    } catch (err) { p.message = err.message; p.busy = false; return render() }
  }
  p.dirty = false
  await moveStand(s, p.auto[0], p.auto[1])
  p.dirty = false
  p.message = '자동 위치로 되돌렸어요.'
  setUnsaved(s)
  render()
}

function bindStands(s) {
  const open = document.getElementById('standOpen')
  const scenes = previewData().scenes
  if (open && !open.disabled) open.onclick = () => openStand(s, scenes[s.scene].id)
  const remake = document.getElementById('standRemake')
  if (remake) remake.onclick = async () => {
    remake.disabled = true
    try { await Api.remakeVideo(s.course.id); await loadCourse() } catch (err) { s.error = err.message; render() }
  }
  const p = s.pos
  if (!p) return
  const art = document.getElementById('standArt'), img = document.getElementById('standImg')
  if (art && img && p.box) {
    let dragging = false
    const at = (e) => { const r = img.getBoundingClientRect(), k = p.size[0] / r.width; return floorOf(p, (e.clientX - r.left) * k, (e.clientY - r.top) * k) }
    art.onpointerdown = (e) => { if (p.busy) return; dragging = true; art.setPointerCapture(e.pointerId); const [x, y] = at(e); showRing(p, x, y); e.preventDefault() }
    art.onpointermove = (e) => { if (!dragging) return; const [x, y] = at(e); showRing(p, x, y); const t = document.getElementById('standXY'); if (t) t.textContent = `x ${x.toFixed(1)} · y ${y.toFixed(1)}` }
    art.onpointerup = (e) => { if (!dragging) return; dragging = false; const [x, y] = at(e); moveStand(s, x, y) }
    let timer = null, want = null
    art.onkeydown = (e) => {
      const dir = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]
      if (!dir || p.busy) return
      e.preventDefault()
      const step = e.shiftKey ? 2 : STAND_STEP
      // 화면 방향으로 옮긴다: 오른쪽 = 바닥 (+x, -y), 아래 = 바닥 (+x, +y)
      const base = want || [p.x, p.y]
      const dx = dir[0] * step / Math.SQRT2 / 1 + dir[1] * step / Math.SQRT2, dy = -dir[0] * step / Math.SQRT2 + dir[1] * step / Math.SQRT2
      want = [Math.round((base[0] + dx) * 10) / 10, Math.round((base[1] + dy) * 10) / 10]
      showRing(p, ...want)
      const t = document.getElementById('standXY'); if (t) t.textContent = `x ${want[0].toFixed(1)} · y ${want[1].toFixed(1)}`
      clearTimeout(timer)
      timer = setTimeout(() => { const [x, y] = want; want = null; moveStand(s, x, y) }, 300)
    }
  }
  const on = (id, fn) => { const b = document.getElementById(id); if (b) b.onclick = fn }
  on('standSave', () => saveStand(s))
  on('standReset', () => resetStand(s))
  on('standClose', () => {
    if (p.dirty && !confirm('저장하지 않은 자리가 있어요. 버리고 닫을까요?')) return
    s.pos = null; setUnsaved(s); render()
  })
  on('standSame', async () => {
    try { p.same = await Api.sameStands(s.course.id, p.step, p.x, p.y) } catch (err) { p.message = err.message }
    render()
  })
  on('sameCancel', () => { p.same = null; render() })
  on('sameApply', async () => {
    const items = [{ step: p.step, x: p.x, y: p.y, version: p.version }]
      .concat(p.same.items.filter((r) => !r.reason).map((r) => ({ step: r.step, x: p.x, y: p.y, version: r.version })))
    p.busy = true; render()
    try {
      const r = await Api.saveStands(s.course.id, items)
      const mine = r.items.find((one) => one.step === p.step)
      Object.assign(p, { saved: mine.saved, version: mine.version, dirty: false, same: null,
        message: `${r.items.map((one) => one.step).join(', ')}단계에 저장했어요.${r.items.some((one) => !one.reach) ? ' 손이 닿지 않는 단계가 있어요.' : ''} 영상을 다시 만들어야 반영돼요.` })
      s.standsFor = ''; loadStands(s)
    } catch (err) { p.message = err.message; p.same = null }
    p.busy = false
    setUnsaved(s)
    render()
  })
}
