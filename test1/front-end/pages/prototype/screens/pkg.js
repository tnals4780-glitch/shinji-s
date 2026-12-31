// 결과물(오프라인 HTML 묶음) 안의 작업자 화면
// 기업이 받은 zip을 풀고 index.html을 열면 나오는 화면들이다. 로그인·서버 없이 동작하고,
// 학습 기록은 그 기기(브라우저)에만 저장된다. 시제품에서는 #/pkg 주소로 미리 본다.
//   PKG_HOME_01 교육영상 목록 → (처음이면 사전 평가) → PKG_VIDEO_01 교육영상
//   → (SHOW_GAME이 true면 PKG_GAME_01 미니게임) → PKG_QUIZ_01 퀴즈 → PKG_DONE_01 학습 완료 (퀴즈를 모두 맞혀야 다음 교육영상이 열림)

let lesson = window.trainingPackage
let courseGames = lesson ? [{title: '작업 순서 맞추기', bars: lesson.bars}] : LIVE ? [] : GAMES
let courseQuiz = lesson ? lesson.quiz : LIVE ? [] : QUIZ

// 보류로 빠진 단계 안내. 묶음(lesson.held)은 문구, 서버 교육영상은 { id, title } 목록이다.
function missingNote(held) {
  const list = (held || []).map((h) => typeof h === 'string' ? h : `${h.id}단계 ${h.title}`)
  return list.length ? `<div class="notice orange small missing">아직 확인 중이라 뺀 내용 ${list.length}개: ${esc(list.join(', '))}</div>` : ''
}

// 장면의 주의사항. 예전 자료처럼 작업 설명에 이미 적혀 있으면 두 번 보여 주지 않는다
function sceneCaution({ caution, detail }) {
  const text = (caution || '').trim()
  return text.split(/\n|(?<=[.!?])\s+/).every((line) => plainText(detail).includes(plainText(line))) ? '' : text
}
// 직원이 보는 영상 화면에는 작업 설명이 없어서 주의사항만 모아 보여 준다. 제목과 같은 말이면 제목은 뺀다
function lessonCautions(scenes) {
  const list = (scenes || []).filter((one) => one.caution?.trim())
  return list.length ? `<div class="notice orange cautions"><strong>주의사항</strong><ul>${list.map((one) =>
    `<li>${one.id}단계${plainText(one.caution).includes(plainText(one.title)) ? '' : ` ${esc(one.title)}`}<p>${esc(one.caution.trim())}</p></li>`).join('')}</ul></div>` : ''
}

function resetLesson() {
  lesson = null
  courseGames = []
  courseQuiz = []
  pkgState = freshPkg()
}

// 상단 메뉴 "학습"(learn.js)에서 연 화면인지. 내려받은 묶음에는 학습 메뉴가 없다.
const inLearn = () => !window.trainingPackage && location.hash.startsWith('#/learn')
const pkgPath = (kind) => '/' + (inLearn() ? { video: 'learn/video/play', quiz: 'learn/quiz/play', done: 'learn/quiz/done' }[kind] : 'pkg/' + kind)

// 서버의 교육영상 하나를 불러와 작업자 화면에 넣는다
async function openCourse(id, still = () => true) {
  const c = await Api.course(id)
  if (!still()) return false
  const cards = c.body.cards
  lesson = {id:c.id, title:c.process, version:c.version, cards, held:c.body.held, scenes:c.body.scenes, parts:c.body.parts, total:c.body.video_seconds}
  courseGames = [{title:'작업 순서 맞추기', bars:cards.map(card=>card.title)}]
  // 관리자에게는 서버가 정답도 보내 준다(answer). 회원에게는 문제와 보기만 온다.
  courseQuiz = c.body.quiz.map(q=>({q:q.prompt, opts:q.choices, answer:q}))
  pkgState = freshPkg()
  pkgState.watched = isAdmin() || Boolean(c.watched)
  pkgState.position = c.position || 0
  pkgState.seen = c.seen || 0
  resumeQuiz(c.quiz)
  return true
}

// 풀던 답은 이 기기에 사람·자료별로 적어 두고, 틀린 문제는 서버가 기억한 마지막 답에서 찾는다
const quizKey = (id) => `wisync-quiz:${Store.company?.number}:${id}`
function keptQuiz(id) {
  try { return JSON.parse(localStorage.getItem(quizKey(id))) } catch (e) { return null }
}
function keepQuiz(qz) {
  try {
    if (qz) localStorage.setItem(quizKey(lesson.id), JSON.stringify(qz))
    else localStorage.removeItem(quizKey(lesson.id))
  } catch (e) {} // 저장소를 막아 둔 브라우저에서는 이어 풀기만 안 된다
}
function resumeQuiz(result) {
  const s = pkgState
  s.tries = result?.tries || 0
  s.finished = Boolean(result?.done)
  if (result) s.firstScore = result.first
  if (result?.last) {
    s.answers = result.last.map((one, i) => courseQuiz[i].opts.indexOf(one.answer))
    s.wrong = result.last.flatMap((one, i) => one.correct ? [] : [i])
    result.last.forEach((one, i) => { courseQuiz[i].step = one.step + '단계' })
    s.quiz = { mode: 'retry', i: 0, ans: [], list: s.wrong, warn: '' }
  }
  // 다른 기기에서 제출해 풀 문제가 달라졌으면 적어 둔 답은 쓰지 않는다
  const kept = keptQuiz(lesson.id)
  if (!kept) return
  if (String(kept.list) === String(s.quiz.list)) s.quiz = kept
  else keepQuiz(null)
}

async function listPublished() {
  bindLogout()
  const box = document.getElementById('published')
  try {
    const [rows, results] = await Promise.all([Api.courses(), Api.call('/results')])
    if (!box.isConnected) return
    const courses = rows.filter(c => c.status === 'published')
    box.innerHTML = courses.map(c => `<button class="btn big" data-course="${esc(c.id)}">${esc(c.process)} · ${esc(c.version)}</button>`).join('') || '<p>게시한 교육영상이 없어요.</p>'
    box.innerHTML += '<h2>최근 학습 기록</h2>' + results.filter(row => SHOW_GAME || row.kind !== 'game').slice(0,10).map(row =>
      `<p>${esc(row.process)} · ${row.kind === 'quiz' ? '퀴즈' : '게임'} · ${row.score} / ${row.total}</p>`).join('')
    box.querySelectorAll('[data-course]').forEach(button => {
      button.onclick = async () => {
        if (box.ariaBusy === 'true') return
        box.ariaBusy = 'true'
        try {
          if (await openCourse(button.dataset.course, () => box.isConnected)) go('/pkg/video')
        } catch (err) { box.textContent = err.message }
        finally { box.ariaBusy = 'false' }
      }
    })
  } catch (err) { box.textContent = err.message }
}

async function submitActivity(kind, answers) {
  // 서버는 관리자 계정의 답을 채점하지 않으므로(403) 화면에서만 채점한다. 점수는 저장되지 않는다.
  if (kind === 'quiz' && Store.company?.role === 'admin') {
    return { details: courseQuiz.map(({ answer: q }, i) => ({ correct: answers[i] === q.correct, expected: q.choices[q.correct], explanation: q.explanation, step: q.step })) }
  }
  const button = document.getElementById('next')
  const state = pkgState
  button.disabled = true
  try {
    const result = await Api.call('/courses/' + encodeURIComponent(lesson.id) + '/results/' + kind,
      {method:'POST', data:{answers, tries: kind === 'quiz' ? state.tries : undefined}})
    return state === pkgState && button.isConnected ? result : null
  } catch (err) {
    if (kind === 'quiz' && err.code === 'already_sent') { state.quiz.sent = true; keepQuiz(null) } // 이미 낸 퀴즈다. 여기 답은 이어 풀지 않는다
    if (button.isConnected) {
      button.disabled = false
      document.getElementById('submit-error').textContent = err.message
    }
    return null
  }
}

function freshPkg() {
  if (lesson) return {watched:false, game:0, picks:[[]], gameScore:null,
    quiz:{mode:'post', i:0, ans:[], list:null, warn:''}, firstScore:null, wrong:null}
  return {
    watched: false,
    game: 0, picks: [[0, 1, 2], [], []], // 게임별로 누른 바 순서 (예시: 1게임에 3개 눌러 둠)
    gameScore: null,
    quiz: { mode: 'post', i: 2, ans: ['40 N·m', '토크 렌치', '토크 체결 후'], list: null, warn: '' },
    firstScore: null, wrong: null, retries: 0,
  }
}
let pkgState = freshPkg()
// 공용 기기에서도 기록이 섞이지 않게, 묶음을 처음 열면 학습자를 고르고 기록은 학습자별로 저장한다
const PKG_INFO = lesson || LIVE ? null : { manual: '판넬 조립 작업지침서', rev: 'Rev.3', revised: '2026.11.20', made: '2026.12.18', missing: ['부스바 체결 5단계 · 커버 나사 조임 기준 (담당자 확인 중)'] }
const PKG_LEARNERS = lesson || LIVE ? [] : [{ no: '2024001', name: '가상사' }, { no: '2024015', name: '가상다' }, { no: '2023102', name: '가상나' }]
let pkgLearner = PKG_LEARNERS[0] || null

function pkgHeader(where) {
  if (inLearn()) return header()
  if (LIVE) return `<header class="topbar"><a class="logo" href="#/pkg">${BRAND_LOGO}<span class="course-name">교육영상 목록</span></a><span>${where}</span>
    <div class="spacer"></div>${esc(Store.company.manager)} 님 ${themeToggle()}</header>`
  return `
    <header class="topbar">
      <a href="#/pkg" class="logo">${BRAND_LOGO}<span class="course-name">${lesson ? esc(lesson.title) : "판넬 조립 교육"}</span></a>
      <span class="where">${where}</span>
      <div class="spacer"></div>
      <span class="me">오프라인 · 이 기기에 저장</span>
      <a href="#/pkg/who" class="learner" id="learner" title="학습자 바꾸기">${esc(pkgLearner?.no || '')} ${esc(pkgLearner?.name || '')} · 바꾸기</a>
      ${themeToggle()}
    </header>`
}
function learnSteps(now) {
  if (inLearn()) return `<div class="learn-head for-${now}"><a href="#/learn/${now}" class="link">‹ ${LEARN_KIND[now].title} 목록</a><h1>${esc(learnState.now.name)}</h1><p class="muted small">${esc(learnState.now.rev)}</p></div>`
  const list = [['video', '영상 보기'], ['game', '미니게임'], ['quiz', '퀴즈']].filter(([id]) => SHOW_GAME || id !== 'game')
  const at = list.findIndex(([id]) => id === now)
  return `<div class="learn-steps">${list.map(([, t], i) => `<span class="${i === at ? 'now' : i < at ? 'done' : ''}">${i + 1}. ${t}</span>`).join('')}</div>`
}
// 영상 다음 화면. 미니게임을 뺀 동안에는 바로 퀴즈로 간다(사전 평가 답이 남지 않게 새로 시작).
const AFTER_VIDEO = SHOW_GAME ? '미니게임으로' : '퀴즈로'
function goAfterVideo() {
  const s = pkgState
  if (SHOW_GAME) return go('/pkg/game')
  // 퀴즈를 낸 뒤 영상을 다시 봤으면 틀린 문제부터 푼다
  if (s.quiz.sent) s.quiz = s.wrong?.length ? { mode: 'retry', i: 0, ans: [], list: s.wrong, warn: '' } : { mode: 'post', i: 0, ans: [], list: null, warn: '' }
  if (!LIVE || pkgState.quiz.mode === 'pre') pkgState.quiz = { mode: 'post', i: 0, ans: [], list: null, warn: '' } // 서버에서는 풀던 퀴즈를 이어 푼다
  go(pkgPath('quiz'))
}
// 지금 문제 말고 아직 안 푼 문제. 지금 문제 뒤의 것부터
function emptyElsewhere(qz, count) {
  const empty = Array.from({ length: count }, (_, k) => k).filter((k) => k !== qz.i && !qz.ans[k])
  return [...empty.filter((k) => k > qz.i), ...empty.filter((k) => k < qz.i)]
}
function shuffled(arr) { // 바 순서 섞기 (항상 같은 순서로 섞어 화면이 매번 같게)
  return arr.map((b, i) => [b, i]).sort((a, b) => ((a[1] * 7 + 3) % arr.length) - ((b[1] * 7 + 3) % arr.length))
}

// PKG_HOME_01 교육영상 목록: 순서가 보이도록 세로 단계 목록으로 놓는다.
// 끝낸 교육영상·잠긴 교육영상은 얇은 한 줄, 지금 할 교육영상 하나만 크게 펼쳐 "이어 보기"를 둔다.
Pages['/pkg'] = {
  title: '교육영상 목록',
  mount() { if (LIVE) return listPublished() },
  render() {
    if (LIVE) return `${header()}<main class="page narrow"><h1>게시된 교육영상</h1><div class="card form" id="published">불러오는 중…</div></main>`
    if (lesson) return `${pkgHeader('교육영상 목록')}<main class="page worker">
      <h1>${esc(lesson.title)}</h1><p>${esc(lesson.version)} · ${esc(lesson.date)}</p>${missingNote(lesson.held)}
      <a class="btn primary big" href="#/pkg/pretest">사전 평가 후 교육 시작</a></main>`
    const done = COURSES.filter((c) => c.state === 'done').length
    const row = (c, i) => {
      if (c.state === 'doing') {
        return `
          <li class="cstep now">
            <span class="cnum">${i + 1}</span>
            <div class="cbody">
              <span class="badge blue">지금 할 교육영상</span>
              <div class="cnow">
                ${ph('공정 사진', 'thumb')}
                <div class="grow">
                  <h2>${c.name}</h2>
                  <div class="mini-steps"><span class="done">✓ 영상 보기</span>${SHOW_GAME ? '<span class="now">● 미니게임 1/3</span><span>○ 퀴즈</span>' : '<span class="now">● 퀴즈 3/5</span>'}</div>
                </div>
                <a href="#/pkg/${SHOW_GAME ? 'game' : 'quiz'}" class="btn primary big" id="resume">이어 보기</a>
              </div>
            </div>
          </li>`
      }
      if (c.state === 'done') {
        return `<li class="cstep done"><span class="cnum">✓</span><div class="cbody crow"><strong>${i + 1}. ${c.name}</strong><span class="muted small">${c.label}</span><span class="grow"></span><a href="#/pkg/video" class="link">다시 보기</a></div></li>`
      }
      return `<li class="cstep lock"><span class="cnum">🔒</span><div class="cbody crow"><strong>${i + 1}. ${c.name}</strong><span class="grow"></span><span class="small">앞 교육영상을 마치면 열려요</span></div></li>`
    }
    return `
      ${pkgHeader('교육영상 목록')}
      <main class="page worker">
        <div class="pkg-list">
          <div class="pkg-title"><h1>판넬 조립 교육</h1>
          <p class="muted small ver">${PKG_INFO.manual} · ${PKG_INFO.rev} · 개정 ${PKG_INFO.revised} · 만든 날 ${PKG_INFO.made}</p>
          <p class="sub">위에서부터 순서대로 배워요. 교육영상마다 영상 보기 → ${SHOW_GAME ? '미니게임 → ' : ''}퀴즈 순서예요.</p></div>
          ${PKG_INFO.missing.length ? `<div class="notice orange small missing">아직 확인 중이라 뺀 내용 ${PKG_INFO.missing.length}개: ${PKG_INFO.missing.join(', ')}</div>` : ''}
          <div class="overall"><div class="row-between"><strong>${done} / ${COURSES.length} 교육영상 완료</strong><span class="muted small">퀴즈를 모두 맞히면 다음 교육영상이 열려요</span></div>
            <div class="bar"><div data-w="${(done / COURSES.length) * 100}%"></div></div></div>
          <ol class="csteps">${COURSES.map(row).join('')}</ol>
          <p class="muted small note">학습 기록은 이 기기에 매뉴얼·판·사번별로 저장돼요. 다른 기기에서는 처음부터 시작해요. · <a href="#/pkg/pretest">사전 평가 화면 보기</a></p>
        </div>
      </main>`
  },
}

// PKG_VIDEO_01 교육영상
// 휴대폰을 옆으로 눕히면 영상이 화면에 꽉 차니, 영상이 보이는 자리로 옮긴다
const PHONE_WIDE = matchMedia('(orientation: landscape) and (max-height: 500px)')
const showPlayer = () => { if (PHONE_WIDE.matches) document.getElementById('player')?.scrollIntoView({ block: 'center' }) }
PHONE_WIDE.addEventListener?.('change', () => requestAnimationFrame(showPlayer))
const VIDEO_HINT = '영상을 끝까지 보면 퀴즈 버튼이 켜져요. 아직 안 본 곳으로는 건너뛸 수 없어요.'
const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
let keepPosition = () => {} // 보던 곳을 서버에 적는다. 영상 화면이 열려 있을 때만 한다
window.addEventListener('pagehide', () => keepPosition())
Pages['/pkg/video'] = {
  title: '교육영상',
  render() {
    const s = pkgState
    if (lesson) return `${pkgHeader('교육영상')}<main class="page worker">${learnSteps('video')}${LIVE ? missingNote(lesson.held) : ''}
      ${s.position >= 1 ? `<div class="notice blue small" id="resumed">${s.jump ? `퀴즈에 나온 ${esc(s.jump)} 장면부터 보여 드려요.` : `지난번에 보던 ${clock(s.position)}부터 이어서 보여 드려요.`} <button class="link" type="button" id="fromStart">처음부터 보기</button></div>` : ''}
      ${lesson.parts?.length > 1 ? '<p id="partLabel" aria-live="polite"></p>' : ''}
      <div class="player-box"><video id="player" controls playsinline width="100%" src="${LIVE ? Api.videoUrl(lesson.id) : 'lesson.mp4'}"></video>
        <div class="player-end" id="playerEnd" hidden><strong>영상을 끝까지 봤어요</strong>
          <button class="btn primary big" type="button" id="endNext">${SHOW_GAME ? AFTER_VIDEO : '퀴즈 풀기'}</button><button class="btn" type="button" id="endAgain">다시 보기</button></div></div>
      ${s.watched ? '' : `<p class="hint" id="videoHint" role="status">${VIDEO_HINT}</p>`}
      ${LIVE ? lessonCautions(lesson.scenes) : ''}
      <button class="btn primary" id="next" ${s.watched?'':'disabled'}>${AFTER_VIDEO}</button>
      <p class="error" id="watchError" role="alert"></p></main>`
    const fill = s.watched ? 100 : 55
    const ticks = [20, 40, 60, 80]
    return `
      ${pkgHeader(lesson ? esc(lesson.version) : '부스바 체결')}
      <main class="page worker">
        ${learnSteps('video')}
        <div class="course">
          <section>
            <div class="player" id="player">
              <span class="corner">3단계 토크 체결 · ${s.watched ? '끝' : '0:41 / 1:12'}</span>
              <span class="marker">①</span>
              ${s.watched ? '<div class="play">↺</div>' : ''}
              <div class="subtitle">토크 렌치를 40 N·m로 맞추고, ①번 볼트부터 조입니다.</div>
            </div>
            <div class="progress">
              <div class="track"><div class="fill" data-w="${fill}%"></div>${ticks.map((t) => `<span class="tick ${s.watched || t <= fill ? '' : 'later'}" data-left="${t}%"></span>`).join('')}</div>
              <div class="row-between small"><span>노란 표시 = 작업 단계 경계 (${s.watched ? '눌러서 이동' : '본 구간까지 눌러서 이동'}) · 자막 켬</span><span>3 / 5단계</span></div>
            </div>
          </section>
          <aside class="info-cards">
            ${INFO_CARDS.map(([k, v]) => `<div class="info"><span class="muted small">${k}</span><strong class="big-text">${v}</strong></div>`).join('')}
            <div class="info warn"><span class="small">주의</span><strong>조인 볼트는 다시 조이지 않아요</strong></div>
          </aside>
        </div>
        <div class="bottom-btns">
          <button class="btn big" id="replay">처음부터 다시 보기</button>
          <button class="btn primary big" id="next" ${s.watched ? '' : 'disabled'}>${AFTER_VIDEO}</button>
        </div>
        ${s.watched ? '' : '<p class="hint center">영상을 끝까지 보면 퀴즈 버튼이 켜져요. (시제품: 영상을 누르면 끝까지 본 것으로 처리' + (inLearn() ? ', 어느 자료를 열어도 같은 예시가 나와요' : '') + ')</p>'}
      </main>`
  },
  mount() {
    const s = pkgState
    if (lesson) {
      const next = document.getElementById('next')
      const player = document.getElementById('player')
      // 처음 볼 때는 본 곳까지만 옮길 수 있다. 끝까지 보면 서버에 남기고 퀴즈를 연다
      let seen = s.seen || 0
      let saved = seen // 서버가 본 것으로 적은 곳
      const parts = lesson.parts || [0]
      const label = document.getElementById('partLabel')
      let part = 0
      const now = () => parts[part] + player.currentTime
      const move = (seconds, play = false) => {
        const target = Math.max(0, parts.findLastIndex(start => start <= seconds))
        if (target !== part) {
          part = target
          player.src = Api.videoUrl(lesson.id) + '?part=' + (part + 1)
        }
        if (label) label.textContent = `교육영상 ${part + 1} / ${parts.length}편 · 다음 편은 자동으로 재생돼요.`
        const local = Math.max(0, seconds - parts[part])
        player.onloadedmetadata = null
        if (player.readyState) player.currentTime = local
        else if (local) player.onloadedmetadata = () => { player.currentTime = local }
        if (play) player.play().catch(() => {})
      }
      let sent = 0
      const save = async () => {
        if (!LIVE || isAdmin() || !player.currentTime) return
        sent = Date.now()
        const position = player.ended ? (parts[part + 1] ?? lesson.total ?? now()) : now()
        s.position = player.ended && part === parts.length - 1 ? 0 : position
        saved = Math.max(saved, (await Api.position(lesson.id, s.watched ? s.position : position)).seen)
      }
      keepPosition = () => { if (player.isConnected) save().catch(() => {}) } // 한 번 못 적어도 다음에 다시 적는다
      if (label || s.position >= 1) move(s.position || 0)
      if (s.position >= 1) {
        s.jump = ''
        document.getElementById('fromStart').onclick = () => { move(0); document.getElementById('resumed').remove() }
      }
      player.ontimeupdate = () => {
        if (player.seeking) return
        s.seen = seen = Math.max(seen, now())
        if (!player.paused && Date.now() - sent > 5000) keepPosition()
      }
      const end = document.getElementById('playerEnd')
      player.onplay = () => { end.hidden = true; showPlayer(); keepPosition() }
      player.onpause = () => { if (!player.ended) save().catch(() => {}) } // 다른 화면으로 가면 영상이 화면에서 빠지면서 멈춘다
      let hintTimer = null
      player.onseeking = () => {
        if (!player.ended) end.hidden = true
        if (s.watched || now() <= seen + 0.5) return
        move(seen)
        // 왜 안 옮겨지는지 영상 바로 아래에 잠깐 알린다
        const hint = document.getElementById('videoHint')
        if (!hint) return
        hint.className = 'notice orange small'
        hint.textContent = `아직 안 본 곳으로는 건너뛸 수 없어요. ${clock(seen)}까지 봤어요.`
        clearTimeout(hintTimer)
        hintTimer = setTimeout(() => { hint.className = 'hint'; hint.textContent = VIDEO_HINT }, 5000)
      }
      player.onratechange = () => { if (!s.watched && player.playbackRate > 2) player.playbackRate = 2 }
      const finish = async () => {
        if (s.watched) return
        const error = document.getElementById('watchError')
        error.textContent = ''
        try { if (LIVE) { await save(); await Api.watched(lesson.id) } } catch (err) {
          if (!error.isConnected) return
          if (err.status === 409) { // 연결이 끊긴 동안 본 것은 서버가 모른다. 적힌 곳부터 다시 본다
            s.seen = seen = saved
            move(saved)
            error.textContent = `연결이 끊겨 ${clock(saved)}까지만 기록됐어요. 거기서부터 이어서 봐 주세요.`
            return
          }
          error.innerHTML = `본 기록을 남기지 못했어요. ${esc(err.message)} <button class="link" type="button">다시 시도</button>`
          error.querySelector('button').onclick = ended
          return
        }
        s.watched = true
        s.position = 0
        next.disabled = false
        document.getElementById('videoHint')?.remove()
      }
      // 끝나면 영상 위에 다음 할 일을 보여 준다. 전체 화면이면 먼저 빠져나온다
      const ended = async () => {
        if (part + 1 < parts.length) {
          save().catch(() => {})
          s.seen = seen = Math.max(seen, parts[part + 1])
          move(parts[part + 1], true)
          return
        }
        await finish()
        if (!s.watched || !player.ended || !player.isConnected) return
        if (document.fullscreenElement) await document.exitFullscreen().catch(() => {})
        else if (player.webkitDisplayingFullscreen) player.webkitExitFullscreen()
        end.hidden = false
        document.getElementById('endNext').focus({ preventScroll: true })
      }
      player.onended = ended
      document.getElementById('endNext').onclick = goAfterVideo
      document.getElementById('endAgain').onclick = () => { move(0, true); player.focus({ preventScroll: true }) }
      if (s.autoplay) {
        player.play().catch(() => {}) // 브라우저가 막으면 재생 버튼을 누르면 된다
        player.inert = true // 목록에서 두 번 누르면 두 번째가 영상에 닿아 멈춘다. 잠깐 받지 않는다
        setTimeout(() => { player.inert = false }, 500)
      }
      s.autoplay = false
      next.onclick = goAfterVideo
      return
    }
    document.getElementById('player').onclick = () => {
      s.watched = true
      if (inLearn()) learnState.seen.push(learnState.now.id)
      render()
    }
    document.getElementById('replay').onclick = () => { s.watched = false; render() }
    document.getElementById('next').onclick = goAfterVideo
  },
}

// PKG_GAME_01 미니게임: 바를 맞는 순서대로 누른다. 다시 누르면 취소. 게임마다 채점하지 않고 마지막에 제출
Pages['/pkg/game'] = {
  title: '미니게임',
  render() {
    const s = pkgState
    const g = courseGames[s.game]
    const picks = s.picks[s.game]
    const last = s.game === courseGames.length - 1
    return `
      ${pkgHeader(lesson ? esc(lesson.version) : '부스바 체결')}
      <main class="page worker">
        ${learnSteps('game')}
        <div class="title-row">
          <div><h1>${s.game + 1}게임 · ${g.title}</h1><p class="sub">작업 순서대로 눌러 주세요. 잘못 눌렀으면 다시 누르면 취소돼요.</p></div>
          <div class="dots">${courseGames.map((_, i) => `<button class="${i === s.game ? 'now' : s.picks[i].length === courseGames[i].bars.length ? 'done' : ''}" data-g="${i}" aria-label="${i + 1}게임"></button>`).join('')}<span class="small">${s.game + 1} / ${courseGames.length}게임</span></div>
        </div>
        <div class="bars">
          ${shuffled(g.bars).map(([b, i]) => {
            const n = picks.indexOf(i)
            return `<button class="game-card ${n >= 0 ? 'picked' : ''}" data-b="${i}">${lesson ? '' : ph('작업 사진', 'mini')}<span class="grow">${esc(b)}</span>${n >= 0 ? `<span class="num">${n + 1}</span>` : '<span class="num empty"></span>'}</button>`
          }).join('')}
        </div>
        ${s.warn ? `<div class="notice orange small">${s.warn}</div>` : ''}
        <div class="bottom-btns">
          <span role="alert" id="submit-error"></span>
          <button class="btn big" id="prev" ${s.game === 0 ? 'disabled' : ''}>‹ 이전 게임</button>
          <button class="btn primary big" id="next">${last ? '제출하기' : '다음 게임 ›'}</button>
        </div>
      </main>`
  },
  mount() {
    const s = pkgState
    s.warn = ''
    document.querySelectorAll('[data-g]').forEach((b) => (b.onclick = () => { s.game = Number(b.dataset.g); render() }))
    document.querySelectorAll('[data-b]').forEach((b) => (b.onclick = () => {
      const p = s.picks[s.game]
      const i = Number(b.dataset.b)
      const at = p.indexOf(i)
      if (at >= 0) p.splice(at, 1) // 다시 누르면 취소, 뒤 번호는 당겨진다
      else p.push(i)
      render()
    }))
    document.getElementById('prev').onclick = () => { s.game -= 1; render() }
    document.getElementById('next').onclick = async () => {
      if (s.game < courseGames.length - 1) { s.game += 1; return render() }
      const empty = courseGames.map((g, i) => (s.picks[i].length < g.bars.length ? i + 1 : 0)).filter(Boolean)
      if (empty.length) { s.warn = `${empty.join(', ')}게임에 번호를 다 붙이지 않았어요.`; return render() }
      if (LIVE) {
        const result = await submitActivity('game', s.picks[0].map(i => lesson.cards[i].id))
        if (!result) return
        s.gameScore = Number(result.score === result.total)
      } else s.gameScore = courseGames.filter((g, i) => s.picks[i].every((v, k) => v === k)).length
      s.quiz = { mode: 'post', i: 0, ans: [], list: null, warn: '' }
      go('/pkg/quiz')
    }
  },
}

// PKG_QUIZ_01 퀴즈 (사전 평가에도 같은 화면). 보기는 선택만, 마지막에 제출해 한 번에 채점
Pages['/pkg/quiz'] = {
  title: '퀴즈',
  render() {
    const s = pkgState
    const qz = s.quiz
    const list = qz.list || courseQuiz.map((_, i) => i) // 다시 풀기면 틀린 문제만
    const q = (!LIVE && !lesson && qz.mode === 'retry' ? RETRY_QUIZ : courseQuiz)[list[qz.i]]
    // 빈 문제가 있어 제출이 막힌 뒤에는(qz.filling) 빈 문제만 차례로 보여 주고, 다 풀면 제출한다
    const last = qz.filling ? !emptyElsewhere(qz, list.length).length : qz.i === list.length - 1
    const title = qz.mode === 'pre' ? '사전 평가' : qz.mode === 'retry' ? `틀린 문제 다시 풀기${LIVE || lesson ? '' : ' (같은 단계 다른 문제)'}` : '퀴즈'
    return `
      ${pkgHeader(lesson ? esc(lesson.version) : '부스바 체결')}
      <main class="page worker solving">
        ${qz.mode === 'pre' ? '<div class="learn-steps"><span class="now">사전 평가</span></div>' : learnSteps('quiz')}
        <div class="quiz card">
          <div class="row-between"><strong>${title}</strong>
            <div class="dots">${list.map((_, k) => `<button class="${k === qz.i ? 'now' : qz.ans[k] ? 'done' : ''}" data-k="${k}" aria-label="${list[k] + 1}번 문제"></button>`).join('')}<span class="small">${qz.i + 1} / ${list.length}</span></div>
          </div>
          <h2 class="q" tabindex="-1">${list[qz.i] + 1}. ${esc(q.q)}</h2>
          <div class="options">${(qz.mode === 'retry' ? [...q.opts].reverse() : q.opts).map((o) => `<button class="option ${qz.ans[qz.i] === o ? 'sel' : ''}" data-o="${esc(o)}" aria-pressed="${qz.ans[qz.i] === o}">${esc(o)}</button>`).join('')}</div>
          ${qz.warn ? `<div class="notice orange small">${qz.warn}</div>` : ''}
        </div>
        <div class="bottom-btns">
          <span role="alert" id="submit-error"></span>
          <button class="btn big" id="prev" ${qz.i === 0 ? 'disabled' : ''}>‹ 이전 문제</button>
          <button class="btn primary big" id="next">${last ? '제출하기' : '다음 문제 ›'}</button>
        </div>
        <p class="hint center">보기를 누르면 선택만 돼요. 채점과 해설은 제출한 뒤에 봐요.${LIVE ? ' 나갔다 와도 이 기기에서 이어서 풀 수 있어요.' : ''}</p>
      </main>`
  },
  mount() {
    const s = pkgState
    const qz = s.quiz
    const list = qz.list || courseQuiz.map((_, i) => i)
    // 문제가 바뀌면 키보드 초점을 새 문제로 옮긴다
    const ask = () => { render(); document.querySelector('h2.q').focus({ preventScroll: true }) }
    if (LIVE && lesson && qz.mode !== 'pre' && !qz.sent && qz.ans.some(Boolean)) keepQuiz(qz)
    document.querySelectorAll('[data-k]').forEach((b) => (b.onclick = () => { qz.i = Number(b.dataset.k); qz.warn = ''; ask() }))
    document.querySelectorAll('[data-o]').forEach((b, k) => (b.onclick = () => {
      // 다시 그려도 보던 자리와 키보드 초점이 고른 보기에 남게 한다
      const y = window.scrollY
      qz.ans[qz.i] = b.dataset.o
      render()
      window.scrollTo(0, y)
      document.querySelectorAll('[data-o]')[k].focus({ preventScroll: true })
    }))
    document.getElementById('prev').onclick = () => { qz.i -= 1; qz.warn = ''; ask() }
    document.getElementById('next').onclick = async (event) => {
      if (event.detail > 1) return // 빠르게 두 번 눌러도 문제를 건너뛰지 않는다
      const others = emptyElsewhere(qz, list.length)
      if (qz.filling && others.length) { qz.i = others[0]; qz.warn = ''; return ask() }
      if (!qz.filling && qz.i < list.length - 1) { qz.i += 1; qz.warn = ''; return ask() }
      const empty = list.map((_, k) => (qz.ans[k] ? 0 : k + 1)).filter(Boolean)
      if (empty.length) {
        qz.filling = true
        qz.i = empty[0] - 1
        qz.warn = `${empty.map((n) => list[n - 1] + 1).join(', ')}번 문제를 아직 풀지 않았어요. 풀고 나면 제출할 수 있어요.`
        return ask()
      }
      if (qz.mode === 'pre') { s.pre = courseQuiz.filter((q,i) => q.a === qz.ans[i]).length; s.watched = false; return go('/pkg/video') } // 사전 평가는 점수만 기록
      let checked = null // 서버가 채점한 결과. 정답과 해설은 모두 맞혔을 때만 온다
      if (LIVE) {
        const answers = s.answers ? [...s.answers] : []
        list.forEach((qi,k) => { answers[qi] = courseQuiz[qi].opts.indexOf(qz.ans[k]) })
        const result = await submitActivity('quiz', answers)
        if (!result) return
        qz.sent = true
        s.tries += 1
        keepQuiz(null)
        s.answers = answers
        checked = result.details
        checked.forEach((detail,i) => Object.assign(courseQuiz[i],
          {a:detail.expected, why:detail.explanation, step:detail.step + '단계'}))
      }
      const bank = !LIVE && !lesson && qz.mode === 'retry' ? RETRY_QUIZ : courseQuiz
      if (qz.mode === 'retry') s.retries = (s.retries || 0) + 1
      const wrong = list.filter((qi, k) => checked ? !checked[qi].correct : bank[qi].a !== qz.ans[k])
      if (s.firstScore === null) s.firstScore = courseQuiz.length - wrong.length // 점수는 첫 제출 기준
      s.wrong = wrong
      if (LIVE && !wrong.length && !isAdmin()) s.finished = true
      go(pkgPath('done'))
    }
  },
}

// 사전 평가: 처음 여는 교육영상에서 퀴즈 화면을 그대로 쓴다 (다시 풀기 없이 점수만 기록)
Pages['/pkg/pretest'] = {
  title: '사전 평가',
  render() {
    if (pkgState.quiz.mode !== 'pre') pkgState.quiz = { mode: 'pre', i: 0, ans: [], list: null, warn: '' }
    return Pages['/pkg/quiz'].render()
  },
  mount() { Pages['/pkg/quiz'].mount() },
}

// 퀴즈 문제의 근거가 나오는 영상 장면. 시각을 모르는 자료에는 없다
const sceneOf = (i) => lesson?.scenes?.find((one) => `${one.id}단계` === courseQuiz[i]?.step && Number.isFinite(one.start))

// PKG_DONE_01 학습 완료: 점수 발표·해설 보기·틀린 문제만 다시 풀기. 모두 맞혀야 다음 교육영상이 열린다
Pages['/pkg/done'] = {
  title: '학습 완료',
  render() {
    const s = pkgState
    const wrong = s.wrong || [3] // 바로 열었을 때 보여 줄 예시: 4번 문제를 틀림
    const first = s.firstScore ?? 4
    const now = courseQuiz.length - wrong.length // 이번까지 맞힌 문제
    const game = s.gameScore ?? 2
    const pass = wrong.length === 0
    const again = !pass && s.finished // 전에 모두 맞힌 퀴즈를 다시 풀다 틀렸다. 완료는 그대로 남는다
    return `
      ${pkgHeader(lesson ? esc(lesson.version) : '부스바 체결')}
      <main class="page worker">
        <div class="done-head">
          <div class="big-icon ${pass ? '' : 'warn'}">${pass ? '✓' : '!'}</div>
          <div><h1>${pass ? (inLearn() ? '퀴즈를 모두 맞혔어요' : '교육을 마쳤어요') : again ? `이번에는 ${wrong.length}개를 틀렸어요` : `틀린 문제 ${wrong.length}개만 다시 풀면 끝나요`}</h1>
          <p class="sub">${pass ? (inLearn() ? esc(learnState.now.name) : LIVE ? '교육영상 목록으로 돌아갈 수 있어요.' : '결과를 CSV로 저장해 주세요.') : again ? '전에 모두 맞혀서 완료로 남아 있어요. 다시 풀지 않아도 돼요.' : '틀린 문제를 다시 확인해 주세요.'}</p></div>
        </div>
        <div class="result-cards">
          ${SHOW_GAME ? `<div class="card"><span class="muted small">미니게임 (참고)</span><strong class="huge">${game} / ${courseGames.length}</strong><span class="small">게임 맞힘</span></div>` : ''}
          <div class="card"><span class="muted small">${now === first ? '퀴즈 첫 점수' : '맞힌 문제'}</span><strong class="huge">${now} / ${courseQuiz.length}</strong>
            ${now === first ? '' : `<span class="small">첫 점수는 ${first} / ${courseQuiz.length}였어요</span>`}
            <button class="link left" id="why">${pass ? '해설 보기 ▾' : '틀린 문제 보기 ▾'}</button>
            <div id="whyBox" hidden>${pass
              ? courseQuiz.map((q, i) => `<p class="small">✓ ${i + 1}. ${esc(q.q)} → <b>${esc(q.a)}</b><br><span class="muted">${esc(q.why)} · 영상의 ${esc(q.step)}</span></p>`).join('')
              : wrong.map((i) => `<p class="small">✕ ${i + 1}. ${esc(courseQuiz[i].q)}<br><span class="muted">영상의 ${esc(courseQuiz[i].step)}를 다시 확인해 주세요. 정답과 해설은 모두 맞힌 뒤 보여요</span>${sceneOf(i) ? `<br><button class="link" type="button" data-scene-of="${i}">영상에서 ${esc(courseQuiz[i].step)} 보기</button>` : ''}</p>`).join('')}</div>
          </div>
        </div>
        ${lesson ? '' : `<div class="card">
          <strong>꼭 기억할 것</strong>
          <ol class="small"><li>M10 볼트는 토크 렌치로 40 N·m</li><li>①번 볼트부터 대각선 순서로 조이기</li><li>조인 볼트는 다시 조이지 않고 마킹</li></ol>
        </div>`}
        <div class="bottom-btns">
          ${pass ? '' : `<button class="btn primary big" id="retry">틀린 문제 다시 풀기 (${wrong.length}개)</button>`}
          ${!pass && inLearn() ? '<a class="btn big" href="#/learn/video/play">영상 다시 보기</a>' : ''}
          <button class="btn ${pass ? 'primary ' : ''}big" id="nextCourse" ${pass || inLearn() ? '' : 'disabled'}>${inLearn() ? '퀴즈 목록' : pass ? '교육영상 목록 ›' : '🔒 교육영상 목록'}</button>
        </div>
        <div class="export-row"><button class="btn" id="export">학습 결과 내보내기 (CSV)</button><span class="muted small">사번·이름·매뉴얼·판·교육영상·사전/사후 점수·다시 푼 횟수·완료 일시를 파일로 저장해 담당자에게 내요.</span></div>
        ${LIVE && inLearn() && Store.company?.role === 'admin' ? '<div class="notice orange small">관리자 계정으로 푼 점수는 저장하지 않아요.</div>' : ''}
        ${pass || inLearn() ? '' : '<p class="hint center">퀴즈를 모두 맞히면 다음 교육영상 버튼이 켜져요.</p>'}
      </main>`
  },
  mount() {
    const s = pkgState
    const wrong = s.wrong || [3]
    document.getElementById('why').onclick = () => { const b = document.getElementById('whyBox'); b.hidden = !b.hidden }
    document.querySelectorAll('[data-scene-of]').forEach((b) => (b.onclick = () => {
      const i = Number(b.dataset.sceneOf)
      Object.assign(s, { position: Math.max(sceneOf(i).start, 1), jump: courseQuiz[i].step, autoplay: true })
      go(pkgPath('video'))
    }))
    const retry = document.getElementById('retry')
    if (retry) retry.onclick = () => {
      if (s.firstScore === null) s.firstScore = 4
      s.quiz = { mode: 'retry', i: 0, ans: [], list: wrong, warn: '' } // 같은 단계의 다른 문제로 낸다
      go(pkgPath('quiz'))
    }
    document.getElementById('nextCourse').onclick = () => { const back = inLearn() ? '/learn/quiz' : '/pkg'; pkgState = freshPkg(); go(back) }
    if (LIVE) { document.querySelector('.export-row').remove(); return }
    document.getElementById('export').onclick = () => {
      // 학습 메뉴에서는 로그인한 사람과 지금 연 자료로 적는다
      const who = inLearn() ? { no: Store.company?.manager, name: Store.company?.manager } : pkgLearner
      const item = inLearn() ? learnState.now : null
      const cell = value => '"' + String(value).replace(/^[\s=+@-]/, "'$&").replaceAll('"','""') + '"'
      const csv = '\ufeff사번,이름,매뉴얼,판,교육영상,사전 평가,사후 첫 점수,다시 푼 횟수,완료,완료 일시,기기\n' +
        [who?.no, who?.name, item?.name || lesson?.title || PKG_INFO?.manual, item?.rev || lesson?.version || PKG_INFO?.rev,
         item?.name || lesson?.title || '부스바 체결', `${s.pre ?? '-'}/${courseQuiz.length}`, `${s.firstScore ?? '-'}/${courseQuiz.length}`,
         s.retries || 0, wrong.length ? '아니오' : '예', new Date().toISOString(), navigator.platform].map(value => cell(value ?? '')).join(',') + '\n'
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' })); a.download = 'wisync_learning_result.csv'
      document.body.appendChild(a); a.click(); a.remove()
    }
  },
}

// 학습자 고르기: 묶음을 처음 열면 나온다. 공용 기기에서 기록을 나눠 저장하기 위한 화면
Pages['/pkg/who'] = {
  title: '학습자 고르기',
  render() {
    return `
      ${pkgHeader('학습자 고르기')}
      <main class="page worker narrow">
        <h1>누가 배우나요?</h1>
        <p class="sub">사번과 이름으로 기록을 나눠요. 고르면 그 사람의 기록으로 이어서 배워요.</p>
        <div class="who-list">${PKG_LEARNERS.map((n, i) => `<button class="option ${n.no === pkgLearner?.no ? 'sel' : ''}" data-n="${i}">${esc(n.no)} · ${esc(n.name)}</button>`).join('')}</div>
        <strong class="small">새 학습자</strong>
        <div class="two"><label>사번 (필수)<input id="newNo" placeholder="예: 2024001" inputmode="numeric" /></label><label>이름 (필수)<input id="newName" placeholder="가상사" /></label></div>
        <div class="error" id="error"></div>
        <div class="bottom-btns"><button class="btn primary big" id="go">이 이름으로 시작</button></div>
      </main>`
  },
  mount() {
    let selected = pkgLearner
    document.querySelectorAll('[data-n]').forEach((button) => {
      button.onclick = () => {
        selected = PKG_LEARNERS[Number(button.dataset.n)]
        document.querySelectorAll('[data-n]').forEach((option) => option.classList.toggle('sel', option === button))
      }
    })
    document.getElementById('go').onclick = () => {
      const no = document.getElementById('newNo').value.trim(), name = document.getElementById('newName').value.trim()
      if (no || name) {
        if (!no || !name) return (document.getElementById('error').textContent = '사번과 이름을 모두 넣어 주세요.')
        const old = PKG_LEARNERS.find((x) => x.no === no)
        selected = old || { no, name }
        if (!old) PKG_LEARNERS.push(selected)
      }
      if (!selected) {
        document.getElementById('error').textContent = '학습자를 선택해 주세요.'
        return
      }
      if (pkgLearner?.no !== selected.no) pkgState = freshPkg()
      pkgLearner = selected
      go('/pkg')
    }
  },
}
