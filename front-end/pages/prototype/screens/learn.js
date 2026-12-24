// 학습: 게시된 교육영상과 퀴즈. 상단 메뉴 "학습" 아래 "영상"·"퀴즈"로 들어온다. 관리자와 작업자가 모두 본다.
//   LRN_VIDEO_01 #/learn/video 영상 목록 → #/learn/video/play 영상 보기 → (끝까지 보면) 같은 자료의 퀴즈
//   직원은 영상을 끝까지 봐야 그 자료의 퀴즈가 열린다. 본 기록은 서버에 남는다(관리자는 바로 풀어 볼 수 있다).
//   LRN_QUIZ_01  #/learn/quiz  퀴즈 목록 → #/learn/quiz/play 퀴즈 풀기 → #/learn/quiz/done 결과
// 보기·풀기·결과 화면은 pkg.js의 작업자 화면을 그대로 쓰고, 머리글과 이동할 주소만 학습 메뉴에 맞춘다(inLearn).
// 서버에 연결하면(LIVE) GET /api/courses에서 게시된(published) 자료만 보여 준다.

const learnState = { now: null, seen: [] } // now: 지금 열어 둔 자료, seen: 예시에서 영상을 끝까지 본 자료

// 시제품에서 게시된 자료 목록: 변환 작업 중 게시했고 지우지 않은 것
const samplePublished = () => SAMPLE_JOBS.filter((j) => j.status === 'published' && !homeState.deleted.includes(j.id))
  .map((j) => ({ ...j, watched: isAdmin() || learnState.seen.includes(j.id) }))

const LEARN_KIND = {
  video: { title: '영상', open: '영상 보기', empty: '게시된 영상이 없어요' },
  quiz: { title: '퀴즈', open: '퀴즈 풀기', empty: '게시된 퀴즈가 없어요' },
}
const learnRows = (rows, kind) => rows.length
  ? `<ul class="job-list">${rows.map((r, i) => {
    const locked = kind === 'quiz' && !r.watched
    const open = LEARN_KIND[locked ? 'video' : kind].open
    return `
    <li class="learn-row"><div class="grow"><strong>${esc(r.name)}</strong><div class="muted small">${esc(r.rev)}${locked ? ' · 영상을 끝까지 보면 퀴즈가 열려요' : ''}</div></div>
      <button class="btn" type="button" data-open="${i}" aria-label="${esc(r.name)} ${open}">${open}</button></li>`
  }).join('')}</ul>`
  : `<div class="empty card"><strong>${LEARN_KIND[kind].empty}</strong><p class="muted">${isAdmin() ? '매뉴얼 변환에서 게시하면 여기에 나타나요.' : '관리자가 게시하면 여기에 나타나요.'}</p></div>`

// 자료 하나를 처음부터 연다
async function openLearn(kind, row) {
  if (LIVE) await openCourse(row.id)
  else pkgState = { ...freshPkg(), quiz: { mode: 'post', i: 0, ans: [], list: null, warn: '' }, watched: !isAdmin() && row.watched }
  learnState.now = row
  go(`/learn/${kind}/play`)
}

const learnList = (kind) => ({
  title: LEARN_KIND[kind].title,
  render() {
    return `${header()}<main class="page narrow"><h1>${LEARN_KIND[kind].title}</h1>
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
        rows = (await Api.courses()).filter((c) => c.status === 'published').map((c) => ({ id: c.id, name: c.process, rev: c.version, watched: isAdmin() || c.watched }))
      } catch (err) { box.innerHTML = ''; error.textContent = err.message; return }
      box.innerHTML = learnRows(rows, kind)
    }
    box.querySelectorAll('[data-open]').forEach((b) => (b.onclick = async () => {
      b.disabled = true
      const row = rows[Number(b.dataset.open)]
      try { await openLearn(kind === 'quiz' && !row.watched ? 'video' : kind, row) } catch (err) { b.disabled = false; error.textContent = err.message }
    }))
  },
})
Pages['/learn/video'] = learnList('video')
Pages['/learn/quiz'] = learnList('quiz')

// 작업자 화면을 학습 메뉴 안에서 연다 (live-course.js가 /pkg 화면을 바꾸기 전에 담아 둔다)
for (const [path, from] of [['/learn/video/play', '/pkg/video'], ['/learn/quiz/play', '/pkg/quiz'], ['/learn/quiz/done', '/pkg/done']]) {
  const page = Pages[from]
  Pages[path] = { title: page.title, render: () => page.render(), mount() { bindLogout(); page.mount() } }
}
