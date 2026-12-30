// CVT_PREVIEW_01 콘텐츠 미리보기: 자동으로 만든 영상·미니게임·퀴즈를 보고 자막을 고친다
// 서버 연결 시(LIVE): 이 매뉴얼로 만든 가장 최근 교육영상(GET /api/courses → /api/courses/{id})를 보여 준다.
//   만드는 중이면 몇 초마다 다시 불러온다. 자동 점검은 GET /api/courses/{id}/checks, 재생 시간은 그 응답 또는 영상 정보로 보여 준다.
function freshPreview() {
  return { tab: 'video', scene: LIVE ? 0 : 2, editing: false, captions: null, course: null, error: '', loaded: false, confirmed: false, confirming: false, why: '', checks: null, seconds: null }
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
<<<<<<< HEAD
    scenes: (b.scenes ?? steps).map((st, i) => ({ name: `${st.id || i + 1}단계 ${st.title}`, caption: [st.detail, st.caution && `주의사항\n${st.caution}`].filter(Boolean).join('\n'), start: st.start, end: st.end })),
=======
    scenes: (b.scenes ?? steps).map((st, i) => ({ name: `${st.id || i + 1}단계 ${st.title}`, caption: st.detail, caution: sceneCaution(st), start: st.start, end: st.end })),
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
    games: b.cards && b.cards.length ? [{ title: '작업 순서 맞추기', bars: (b.order || []).map((id) => byId[id]?.title || id) }] : [],
    quiz: (b.quiz || []).map((q) => ({ q: q.prompt, opts: q.choices, a: q.choices[q.correct], step: `${q.step}단계` })),
    video: b.items?.video?.status === 'ready' ? Api.videoUrl(c.id) : null,
    items: b.items || null,
  }
}
const ITEM_STATUS = { ready: '완료', failed: '실패', generating: '만드는 중', pending: '대기' }

// 재생 시간: 서버(ffprobe)가 알려 준 값, 없으면 영상 파일 정보에서 읽은 값
function playTime(s) {
  const sec = s.checks?.video_seconds ?? s.seconds
  if (!sec) return s.course?.body?.items?.video?.status === 'ready' ? '재생 시간 확인 중…' : '영상 없음'
  const m = Math.floor(sec / 60), r = Math.round(sec % 60)
  return m ? `${m}분 ${r}초` : `${r}초`
}

// 서버 자동 점검 결과 카드
function liveChecks(s) {
  if (s.course?.status === 'generating') return '<div class="card checks" id="checks"><h2>자동 점검</h2><p class="muted small">교육 자료를 다 만들면 점검해요.</p></div>'
  const c = s.checks
  if (!c) return '<div class="card checks" id="checks"><h2>자동 점검</h2><p class="muted small">점검하는 중…</p></div>'
  const bad = c.checks.filter((x) => !x.ok).length
  // 걸린 항목마다 고칠 수 있는 화면으로 보낸다
  const fix = { issues: '/review', holds: '/review', revision: '/review', scenes: '/edit', quiz: '/edit', items: '/edit' }
  return `<div class="card checks" id="checks">
    <h2>자동 점검 ${c.passed ? '<span class="badge green">모두 통과</span>' : `<span class="badge orange">확인할 것 ${bad}개</span>`}</h2>
    <ul class="small check-list">${c.checks.map((x) => `<li class="${x.ok ? '' : 'bad'}">${x.ok ? '✓' : '⚠'} ${esc(x.label)}${x.detail ? ` · ${esc(x.detail)}` : ''}${!x.ok && fix[x.id] ? ` <a class="link" href="#${fix[x.id]}">고치러 가기 ›</a>` : ''}
      ${x.id === 'confirmed' ? `<ul class="confirmed-list">${(c.confirmed || []).map((v) => `<li>${v.step}단계 ${esc(v.title)} · <b>${esc(v.value)}</b> · 사유: ${esc(v.reason)} <a class="link" href="#/edit" data-fix="${v.step}">고치러 가기 ›</a></li>`).join('')}</ul>` : ''}</li>`).join('')}</ul>
    ${c.held?.length ? `<div class="notice orange small missing">아직 확인 중이라 뺀 내용 ${c.held.length}개: ${c.held.map((h) => `${h.id}단계 ${esc(h.title)}`).join(', ')}<br>학습 화면에도 이렇게 알려요. <a class="link" href="#/review">확인하러 가기 ›</a></div>` : ''}
    ${c.written?.length ? `<div class="notice orange small" id="written">퀴즈 ${c.written.join(', ')}번은 정답이 글이라 자동으로 비교하지 못했어요. 문제와 정답을 원문과 직접 비교해 주세요.</div>` : ''}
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
          <div class="row-between small"><strong id="sceneName">${esc(VIDEO_STEPS[s.scene]?.name || '')}</strong><span id="duration">${LIVE ? playTime(s) : '1분 12초'}</span></div>
          ${D.video
            ? `<video class="video" controls playsinline preload="metadata" src="${D.video}"></video>`
            : `<div class="video"><span class="marker">①</span><span class="muted">${LIVE ? '영상이 아직 없어요. 아래 장면별 자막만 먼저 보여 드려요.' : '영상 화면 (매뉴얼 그림 + 번호 표시 + 음성 해설)'}</span></div>`}
          ${!LIVE && s.editing
            ? `<div class="caption-edit"><input id="capInput" value="${esc(s.captions[s.scene])}" /><button class="btn primary" id="capSave">저장 (이 장면 음성만 다시 만들기)</button></div>`
            : LIVE ? `<p class="caption" id="sceneText" ${s.captions[s.scene] ? '' : 'hidden'}>${esc(s.captions[s.scene])}</p>
              <p class="notice orange small scene-caution" id="sceneCaution" ${VIDEO_STEPS[s.scene]?.caution ? '' : 'hidden'}><strong>주의사항</strong> <span>${esc(VIDEO_STEPS[s.scene]?.caution)}</span></p>` : `<button class="caption" id="capEdit">${esc(s.captions[s.scene])} ✎</button>`}
          <div class="scenes">${VIDEO_STEPS.map((v, i) => `<button class="${i <= s.scene ? 'on' : ''}" data-scene="${i}" title="${esc(v.name)}"></button>`).join('')}</div>
        </div>`
    } else if (s.tab === 'game') {
      body = `
        <div class="card">
          ${itemNote('game')}
          ${GAMES.map((g, i) => `<strong>${i + 1}게임 · ${esc(g.title)}</strong><ol class="preview-list">${g.bars.map((b) => `<li>${esc(b)}</li>`).join('')}</ol>`).join('')}
          <p class="muted small">직원에게는 순서를 섞어서 보여 주고, 틀리면 이유를 알려 줘요.</p>
        </div>`
    } else {
      body = `
        <div class="card">
          ${itemNote('quiz')}
          ${QUIZ.map((q, i) => `<div class="preview-q"><strong>${i + 1}. ${esc(q.q)}</strong><ul class="preview-choices">${q.opts.map((one) => `<li${one === q.a ? ' class="right"' : ''}>${esc(one)}${one === q.a ? ' <b>✓ 정답</b>' : ''}</li>`).join('')}</ul><div class="small">근거: ${esc(q.step)}</div></div>`).join('')}
        </div>`
    }

    return `
      ${header()}
      <main class="page">
        ${steps(2)}
        <h1>미리보기</h1>
        <p class="sub">${esc(job.name)} · ${generating ? `교육영상과 퀴즈를 만드는 중이에요. <span id="making" role="status">${esc(s.course.progress || '')}</span>` : '만든 영상과 퀴즈를 확인해 주세요.'}</p>
        ${s.error ? `<p class="error" role="alert">${esc(s.error)}</p>` : ''}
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
      const v = document.querySelector('video.video')
      if (v) v.onerror = () => document.querySelectorAll('#duration').forEach((el) => (el.textContent = '재생 시간을 읽지 못했어요'))
      if (v) v.onloadedmetadata = () => { if (!s.seconds && isFinite(v.duration)) { s.seconds = v.duration; document.querySelectorAll('#duration').forEach((el) => (el.textContent = playTime(s))) } }
    }
    document.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => { s.tab = b.dataset.tab; s.editing = false; render() }))
    // 장면을 누르면 영상도 그 장면으로 옮기고, 영상이 흘러가면 장면 이름과 설명이 따라간다 (영상이 끊기지 않게 다시 그리지 않는다)
    const scenes = previewData().scenes
    const player = LIVE ? document.querySelector('video.video') : null
    const showScene = (i) => {
      s.scene = i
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
    if (player) player.ontimeupdate = () => {
      const i = scenes.findIndex((v) => player.currentTime >= v.start && player.currentTime < v.end)
      if (i >= 0 && i !== s.scene) showScene(i)
    }
    document.querySelectorAll('[data-scene]').forEach((b) => (b.onclick = () => {
      const i = Number(b.dataset.scene)
      if (player) { player.currentTime = scenes[i].start + 0.05; return showScene(i) }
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
  },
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
    const row = list.find((c) => c.manual === Store.job.id)
    if (!row) throw new Error('아직 만든 교육 자료가 없어요. 내용 확인에서 승인하고 교육 자료를 만들어 주세요.')
    const fresh = row.status === 'generating' ? { ...row, body: s.course?.body || { study_steps: [], quiz: [], cards: [] } } : await Api.course(row.id)
    const changed = !s.course || s.course.id !== fresh.id || s.course.status !== fresh.status
    s.course = fresh
    s.error = ''
    if (changed) { s.captions = null; redrawPreview() }
    else if (document.getElementById('making')) document.getElementById('making').textContent = fresh.progress || ''
  } catch (err) {
    s.error = err.message
    const making = s.course && document.getElementById('making')
    if (making) making.textContent = '진행 상황을 확인하지 못했어요. 잠시 뒤 다시 확인해요.' // 보던 화면은 그대로 둔다
    else redrawPreview()
  }
  if (previewLoading === s) previewLoading = null
  if (s === previewState && s.course?.status === 'generating' && location.hash === '#/preview') previewTimer = setTimeout(loadCourse, 3000)
}
