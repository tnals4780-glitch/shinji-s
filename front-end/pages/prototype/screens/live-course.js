// 미리보기의 "교육영상 재생·미니게임 실행·퀴즈 풀기"에서 만든 교육 자료를 학습 화면으로 열어 본다.
(() => {
  const params = new URLSearchParams(location.search)
  const courseId = params.get('course')
  if (!courseId && params.get('live') !== '1') return

  const escape = (value) => String(value ?? '').replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
  const endpoint = '/api/courses/' + encodeURIComponent(courseId)
  const labels = { video: '교육영상', ...(SHOW_GAME && { game: '미니게임' }), quiz: '퀴즈' }
  const content = { video: 'scenes', game: 'cards', quiz: 'quiz' }
  const state = {
    game: { answers: [] }, quiz: { answers: [], index: 0 },
    course: null, catalog: null, role: null, error: '', loading: null, needsLogin: false,
  }
  const current = () => location.hash.slice(1)
  const route = (kind) => '/pkg/' + kind
  const available = (kind) => Boolean(state.course?.body[content[kind]]?.length)

  async function request(path, data) {
    const response = await fetch(path, data === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    })
    const result = await response.json()
    if (!response.ok) {
      if (response.status === 401) state.needsLogin = true
      throw new Error(response.status === 401 ? '로그인이 필요해요.'
        : typeof result.detail === 'string' ? result.detail : '교육 자료를 열지 못했어요.')
    }
    return result
  }

  function frame(kind, body, navigation = true) {
    const prototype = '/assets/pages/prototype/index.html'
    return `<header class="topbar"><a href="${prototype}#/home" class="logo">${BRAND_LOGO}</a>
      <span class="where">${escape(state.course?.process)}</span><div class="spacer"></div>
      <a href="${prototype}#/preview" class="link">미리보기로 돌아가기</a></header>
      <main class="page worker">${navigation ? `<nav class="learn-steps" aria-label="교육 자료">
        ${Object.entries(labels).filter(([k]) => available(k)).map(([k, label]) =>
          `<span class="${k === kind ? 'now' : ''}">${k === kind ? label : `<a href="#${route(k)}">${label}</a>`}</span>`).join('')}
      </nav>` : ''}${body}</main>`
  }

  function feedback(kind) {
    const result = state[kind].result
    if (!result) return ''
    return `<section class="card" aria-live="polite"><h2>${labels[kind]} 점수 ${result.score} / ${result.total}</h2>
      <ol>${result.details.map(row => `<li><strong>${row.correct ? '정답' : '다시 확인'} · ${escape(row.expected ?? row.answer)}</strong>
        <p>${escape(row.explanation)}</p>${row.locator ? `<p class="muted small">${escape(row.locator)}</p>` : ''}</li>`).join('')}</ol></section>`
  }

  function video() {
    const { scenes } = state.course.body
    const next = SHOW_GAME && available('game') ? 'game' : available('quiz') ? 'quiz' : null
    return `<h1>교육영상</h1>${missingNote(state.course.body.held)}
      <div class="course">
        <section>
          <div class="player live-player">
            <video controls playsinline preload="metadata" aria-label="교육영상" src="${endpoint}/video"></video>
          </div>
          <div class="progress">
            <progress value="0" max="1" aria-label="영상 재생 진행률"></progress>
            <div class="row-between small"><span data-video-time>0:00 / —</span><span>${scenes.length}개 장면</span></div>
          </div>
          <p class="hint" role="status" data-video-status></p>
        </section>
        <aside class="info-cards" aria-label="영상 속 작업 단계">
          ${scenes.map(scene => `<div class="info"><span class="muted small">${escape(scene.locator)}</span>
<<<<<<< HEAD
            <strong class="big-text">${escape(scene.title)}</strong>${scene.detail ? `<p class="keep-lines">${escape(scene.detail)}</p>` : ''}
            ${scene.caution ? `<p class="notice orange small keep-lines"><b>주의사항</b>\n${escape(scene.caution)}</p>` : ''}</div>`).join('')}
=======
            <strong class="big-text">${escape(scene.title)}</strong>${scene.detail ? `<p>${escape(scene.detail)}</p>` : ''}
            ${sceneCaution(scene) ? `<p class="notice orange small scene-caution"><strong>주의사항</strong> ${escape(sceneCaution(scene))}</p>` : ''}</div>`).join('')}
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
        </aside>
      </div>
      <div class="bottom-btns">
        <button class="btn big" type="button" data-replay>처음부터 다시 보기</button>
        ${next ? `<a class="btn primary big" href="#${route(next)}">${next === 'game' ? '미니게임으로' : '퀴즈로'}</a>` : ''}
      </div>`
  }

  function mountVideo() {
    if (!available('video')) return
    const app = document.getElementById('app')
    const player = app.querySelector('video')
    const status = app.querySelector('[data-video-status]')
    const progress = app.querySelector('progress')
    const timeLabel = app.querySelector('[data-video-time]')
    const stamp = (value) => `${Math.floor(value / 60)}:${String(Math.floor(value % 60)).padStart(2, '0')}`
    const update = () => {
      const duration = Number.isFinite(player.duration) ? player.duration : 0
      if (duration > 0) progress.value = Math.min(1, player.currentTime / duration)
      timeLabel.textContent = `${stamp(player.currentTime)} / ${duration ? stamp(duration) : '—'}`
    }
    player.addEventListener('loadedmetadata', update)
    player.addEventListener('timeupdate', update)
    player.addEventListener('playing', () => { status.textContent = '' })
    player.addEventListener('error', () => { status.textContent = '교육영상 파일을 불러오지 못했어요.' })
    const play = () => player.play().catch(() => {
      if (!player.error) status.textContent = '재생 버튼을 눌러 주세요.'
    })
    app.querySelector('[data-replay]').onclick = () => {
      if (player.readyState > 0) player.currentTime = 0
      play()
    }
    update()
    play()
  }

  function game() {
    const { cards } = state.course.body
    const run = state.game
    return `<h1>미니게임 · 작업 순서 맞추기</h1><p class="sub">작업 순서대로 카드를 눌러 주세요. 다시 누르면 취소돼요.</p>
      <div class="bars">${cards.map(card => {
        const index = run.answers.indexOf(card.id)
        return `<button type="button" class="game-card ${index >= 0 ? 'picked' : ''}" data-card="${card.id}" aria-pressed="${index >= 0}" ${run.busy || run.result ? 'disabled' : ''}><span class="grow">${escape(card.title)}</span><span class="num ${index < 0 ? 'empty' : ''}">${index < 0 ? '' : index + 1}</span></button>`
      }).join('')}</div><div class="bottom-btns">
      <button type="button" class="btn big" data-reset ${run.busy ? 'disabled' : ''}>다시 하기</button>
      <button type="button" class="btn primary big" data-submit ${run.answers.length !== cards.length || run.busy || run.result ? 'disabled' : ''}>순서 확인</button></div>`
  }

  function quiz() {
    const questions = state.course.body.quiz
    const { answers, index, result, busy } = state.quiz
    const question = questions[index]
    return `<div class="quiz card"><div class="row-between"><strong>퀴즈</strong><span>${index + 1} / ${questions.length}</span></div>
      <h2 class="q">${index + 1}. ${escape(question.prompt)}</h2><div class="options">
      ${question.choices.map((choice, i) => `<button type="button" class="option ${answers[index] === i ? 'sel' : ''}"
        data-choice="${i}" aria-pressed="${answers[index] === i}" ${busy || result ? 'disabled' : ''}>${escape(choice)}</button>`).join('')}</div></div>
      <div class="bottom-btns"><button type="button" class="btn big" data-page="-1" ${index === 0 || busy ? 'disabled' : ''}>이전 문제</button>
      ${index < questions.length - 1
        ? `<button type="button" class="btn primary big" data-page="1" ${busy ? 'disabled' : ''}>다음 문제</button>`
        : `<button type="button" class="btn primary big" data-submit ${busy || result ? 'disabled' : ''}>퀴즈 채점</button>`}
      <button type="button" class="btn big" data-reset ${busy ? 'disabled' : ''}>다시 풀기</button></div>`
  }

  function previewScore(kind, answers) {
    const details = kind === "game" ? state.course.body.order.map((id, i) => {
      const card = state.course.body.cards.find(c => c.id === id)
      return {correct: answers[i] === id, expected: card.title, explanation: card.detail}
    }) : state.course.body.quiz.map((q, i) => ({
      correct: answers[i] === q.correct, expected: q.choices[q.correct],
      explanation: q.explanation, locator: q.locator,
    }))
    return { score: details.filter(row => row.correct).length, total: details.length, details }
  }

  function mount(kind) {
    if (!state.course || !available(kind)) return
    const run = state[kind]
    const element = document.getElementById('app')
    const refresh = (focus) => { render(); if (focus) element.querySelector(focus)?.focus() }
    element.querySelectorAll('[data-card]').forEach(button => button.onclick = () => {
      const id = Number(button.dataset.card)
      const index = run.answers.indexOf(id)
      if (index === -1) run.answers.push(id)
      else run.answers.splice(index, 1)
      refresh(`[data-card="${id}"]`)
    })
    element.querySelectorAll('[data-choice]').forEach(button => button.onclick = () => {
      const value = Number(button.dataset.choice)
      run.answers[run.index] = value
      run.error = ''
      refresh(`[data-choice="${value}"]`)
    })
    element.querySelectorAll('[data-page]').forEach(button => button.onclick = () => {
      run.index += Number(button.dataset.page)
      refresh('[data-choice]')
    })
    element.querySelector('[data-reset]').onclick = () => {
      state[kind] = { answers: [], index: 0 }
      refresh(kind === 'game' ? '[data-card]' : '[data-choice]')
    }
    const submit = element.querySelector('[data-submit]')
    if (submit) submit.onclick = async () => {
      const count = kind === 'game' ? state.course.body.cards.length : state.course.body.quiz.length
      const answers = Array.from({ length: count }, (_, i) => run.answers[i])
      if (answers.some(answer => !Number.isInteger(answer))) {
        run.error = '모든 문제에 답해 주세요.'
        return refresh()
      }
      run.busy = true
      run.error = ''
      refresh()
      try {
        run.result = state.role === 'admin' ? previewScore(kind, answers)
          : await request(endpoint + '/results/' + kind, { answers })
      } catch (error) {
        run.error = error.message
      } finally {
        run.busy = false
        if (current() === route(kind)) refresh()
      }
    }
  }

  function loadView(kind) {
    if (state.error) {
      return frame(kind, `<p role="alert" class="notice orange">${escape(state.error)}</p>
        ${state.needsLogin ? '<a class="btn primary" href="/">로그인</a>' : ''}`)
    }
    if (!state.course && !state.catalog) {
      if (!state.loading) {
        const content = courseId ? (/^\d{1,18}$/.test(courseId)
          ? Promise.all([request('/api/session'), request(endpoint)]).then(([session, course]) => {
              if (!['review', 'published'].includes(course.status)) throw new Error('지금은 열 수 없는 교육영상이에요.')
              state.role = session.role
              state.course = course
            })
          : Promise.reject(new Error('교육영상 주소가 맞지 않아요.')))
          : Promise.all([request('/api/session'), request('/api/courses')]).then(([session, rows]) => {
              state.role = session.role
              state.catalog = rows.filter(row => ['review', 'published'].includes(row.status))
            })
        state.loading = content.catch(error => { state.error = error.message })
          .finally(() => { if (current().startsWith('/pkg')) render() })
      }
      return frame(kind, '<p role="status">교육영상을 불러오는 중…</p>')
    }
    return null
  }

  function courseHome() {
    const pending = loadView('')
    if (pending) return pending
    if (state.catalog) {
      const list = state.catalog.map(course => `
        <li class="cstep"><div class="cbody crow"><div class="grow">
          <h2>${escape(course.process)}</h2><p class="muted small">${escape(course.version)}
            · ${course.status === 'published' ? '게시됨' : '게시 전'}</p></div>
          <a class="btn primary" href="?course=${encodeURIComponent(course.id)}#/pkg">교육영상 열기</a>
        </div></li>`).join('')
      return frame('', `<h1>교육영상</h1>${list ? `<ol class="csteps">${list}</ol>` : '<p>열 수 있는 교육영상이 없어요.</p>'}`)
    }
    const buttons = Object.entries(labels).filter(([key]) => available(key)).map(([key, label]) =>
      `<a class="btn primary" href="#${route(key)}">${label}</a>`).join(' ')
    return frame('', `<h1>${escape(state.course.process)}</h1><p class="sub">${escape(state.course.version)}</p>${missingNote(state.course.body.held)}
      ${buttons || '<p>열 수 있는 교육 자료가 없어요.</p>'}`, false)
  }

  function show(kind) {
    const pending = loadView(kind)
    if (pending) return pending
    if (!courseId) return courseHome()
    if (!available(kind)) return frame(kind, '<p role="status">아직 만들지 않은 교육 자료예요.</p>')
    if (kind === 'video') return frame(kind, video())
    return frame(kind, (kind === 'game' ? game() : quiz()) +
      (state[kind].error ? `<p role="alert" class="notice orange">${escape(state[kind].error)}</p>` : '') +
      feedback(kind))
  }

  for (const [kind, title] of Object.entries(labels)) {
    Pages[route(kind)] = { title, render: () => show(kind), mount: kind === 'video' ? mountVideo : () => mount(kind) }
  }
  for (const path of ['/pkg', '/pkg/pretest', '/pkg/done']) {
    Pages[path] = { title: '교육영상', render: courseHome }
  }
})()
