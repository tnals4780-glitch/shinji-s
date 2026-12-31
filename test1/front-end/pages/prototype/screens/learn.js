// 학습: 게시된 교육영상과 퀴즈. 상단 메뉴 "학습" 아래 "영상"·"퀴즈"로 들어온다. 관리자와 작업자가 모두 본다.
//   LRN_VIDEO_01 #/learn/video 영상 목록 → #/learn/video/play 영상 보기 → (끝까지 보면) 같은 자료의 퀴즈
//   직원은 영상을 끝까지 봐야 그 자료의 퀴즈가 열린다. 본 기록은 서버에 남는다(관리자는 바로 풀어 볼 수 있다).
//   LRN_QUIZ_01  #/learn/quiz  퀴즈 목록 → #/learn/quiz/play 퀴즈 풀기 → #/learn/quiz/done 결과
// 보기·풀기·결과 화면은 pkg.js의 작업자 화면을 그대로 쓰고, 머리글과 이동할 주소만 학습 메뉴에 맞춘다(inLearn).
// 서버에 연결하면(LIVE) GET /api/courses에서 게시된(published) 자료만 보여 준다.

const learnState = { now: null, seen: [], q: '' } // now: 지금 열어 둔 자료, seen: 예시에서 영상을 끝까지 본 자료, q: 그 영상을 찾은 검색어

// 시제품에서 게시된 자료 목록: 변환 작업 중 게시했고 지우지 않은 것
const samplePublished = () => SAMPLE_JOBS.filter((j) => j.status === 'published' && !homeState.deleted.includes(j.id))
  .map((j) => ({ ...j, watched: isAdmin() || learnState.seen.includes(j.id) }))

const LEARN_KIND = {
  video: { title: '영상', open: '영상 보기', empty: '게시된 영상이 없어요' },
  quiz: { title: '퀴즈', open: '퀴즈 풀기', empty: '게시된 퀴즈가 없어요' },
}
// 목록 한 줄의 꼬리표, 설명, 버튼. 관리자는 기록을 남기지 않아 꼬리표가 없다
function learnStateOf(r, kind) {
  const open = LEARN_KIND[kind].open
  if (kind === 'video') return r.watched && !isAdmin() ? { badge: '다 봤어요', open: '다시 보기' } : { open }
  if (!r.watched) return { note: '영상을 끝까지 보면 퀴즈가 열려요', open: LEARN_KIND.video.open }
  if (r.quiz?.done) return { badge: `완료 ${r.quiz.total}/${r.quiz.total}`, note: `첫 점수 ${r.quiz.first}/${r.quiz.total}`, open: '다시 풀기' }
  if (keptQuiz(r.id)) return { note: '풀던 퀴즈가 있어요', open: '이어 풀기' }
  if (r.quiz?.left) return { note: `틀린 문제 ${r.quiz.left}개가 남았어요`, open: '틀린 문제 풀기' }
  return { open }
}
const learnRows = (rows, kind) => rows.length
  ? `<ul class="job-list">${rows.map((r, i) => {
    const { badge, note, open } = learnStateOf(r, kind)
    return `
    <li class="learn-row"><div class="grow"><strong>${esc(r.name)}</strong><div class="muted small">${esc(r.rev)}${r.published ? ` · ${ymd(r.published)} 게시` : ''}${r.seconds ? ` · ${clock(r.seconds)}` : ''}${note ? ' · ' + note : ''}</div></div>
      ${badge ? `<span class="badge green">${badge}</span>` : ''}
      <button class="btn" type="button" data-open="${i}" aria-label="${esc(r.name)} ${open}">${open}</button></li>`
  }).join('')}</ul>`
  : `<div class="empty card"><strong>${LEARN_KIND[kind].empty}</strong><p class="muted">${showsAdmin() ? '매뉴얼 변환에서 게시하면 여기에 나타나요.' : '관리자가 게시하면 여기에 나타나요.'}</p></div>`

// 자료 하나를 연다. 퀴즈는 풀던 곳이나 틀린 문제부터 이어진다(pkg.js의 openCourse)
// still이 false면 그사이 다른 자료를 고르거나 다른 화면으로 간 것이라 열지 않는다
async function openLearn(kind, row, still) {
  if (LIVE) { if (!await openCourse(row.id, still)) return }
  else pkgState = { ...freshPkg(), quiz: { mode: 'post', i: 0, ans: [], list: null, warn: '' }, watched: !isAdmin() && row.watched }
  learnState.now = row
  pkgState.autoplay = kind === 'video' // 목록에서 고르면 재생 버튼을 또 누르지 않아도 바로 나온다
  go(`/learn/${kind}/play`)
}

// 영상 찾기: 적은 낱말이 모두 들어 있는 제목. 낱말 순서, 띄어쓰기, 대소문자는 달라도 된다
const findKey = (text) => String(text).normalize('NFKC').toLowerCase()
const findRows = (rows, q) => rows.filter((r) => findKey(q).split(/\s+/).every((word) => findKey(r.name).replace(/\s+/g, '').includes(word)))

const learnList = (kind) => ({
  title: LEARN_KIND[kind].title,
  render() {
    return `${header()}<main class="page narrow"><h1>${LEARN_KIND[kind].title}</h1>
      ${kind === 'video' ? '<label class="learn-search" id="learnSearch" hidden>영상 찾기<input id="learnQ" type="search" placeholder="영상 제목" autocomplete="off"></label>' : ''}
      <div id="learnList">${LIVE ? '<p class="muted" role="status">불러오는 중…</p>' : learnRows(samplePublished(), kind)}</div>
      <p class="error" id="learnError" role="alert"></p></main>`
  },
  async mount() {
    bindLogout()
    const box = document.getElementById('learnList')
    const error = document.getElementById('learnError')
    let rows = LIVE ? [] : samplePublished()
    if (LIVE) {
      try {
        rows = (await Api.courses()).filter((c) => c.status === 'published').map((c) => ({ id: c.id, name: c.process, rev: c.version, watched: isAdmin() || c.watched, quiz: c.quiz, published: c.published, seconds: kind === 'video' ? c.seconds : 0 }))
      } catch (err) { box.innerHTML = ''; error.textContent = err.message; return }
    }
    let picked = null
    let shown = []
    const show = (found) => {
      shown = found
      box.innerHTML = found.length || !rows.length ? learnRows(found, kind) : '<p class="muted" role="status">찾는 영상이 없어요. 제목의 다른 낱말로 찾아 보세요.</p>'
      box.querySelectorAll('[data-open]').forEach((b) => (b.onclick = async () => {
        b.disabled = true
        const row = picked = found[Number(b.dataset.open)]
        learnState.q = document.getElementById('learnQ')?.value || ''
        const still = () => picked === row && box.isConnected
        try { await openLearn(kind === 'quiz' && !row.watched ? 'video' : kind, row, still) } catch (err) { if (still()) error.textContent = err.message }
        b.disabled = false
      }))
    }
    show(rows)
    if (kind === 'video' && rows.length) {
      document.getElementById('learnSearch').hidden = false
      const input = document.getElementById('learnQ')
      input.value = learnState.q // 영상을 보고 돌아오면 찾던 목록을 그대로 보여 준다
      learnState.q = ''
      if (input.value) show(findRows(rows, input.value))
      // 보이는 목록이 그대로면 다시 그리지 않는다. 한글을 치던 중에 버튼을 누르면 글자가 끝나면서 다시 그려져 그 클릭이 사라진다
      const search = (found) => { if (found.length !== shown.length || found.some((r, i) => r !== shown[i])) show(found) }
      input.oninput = (e) => {
        picked = null // 다시 찾기 시작했으니 앞서 고른 자료가 늦게 와도 열지 않는다
        learnState.q = ''
        const found = findRows(rows, input.value)
        // 한글은 치는 중에 "붓"(부스)처럼 덜 된 글자가 된다. 그때 못 찾으면 마지막 글자를 빼고 찾는다
        search(found.length || !e.isComposing ? found : findRows(rows, input.value.slice(0, -1)))
      }
      input.addEventListener('compositionend', () => search(findRows(rows, input.value)))
    }
  },
})
Pages['/learn/video'] = learnList('video')
Pages['/learn/quiz'] = learnList('quiz')

// 작업자 화면을 학습 메뉴 안에서 연다 (live-course.js가 /pkg 화면을 바꾸기 전에 담아 둔다)
for (const [path, from] of [['/learn/video/play', '/pkg/video'], ['/learn/quiz/play', '/pkg/quiz'], ['/learn/quiz/done', '/pkg/done']]) {
  const page = Pages[from]
  Pages[path] = { title: page.title, render: () => page.render(), mount() { bindLogout(); page.mount() } }
}
