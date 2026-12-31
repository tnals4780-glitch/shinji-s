// 라우터: 주소창의 # 뒤 경로(#/login, #/home …)를 보고 맞는 화면을 그린다.
// 서버 없이 index.html을 더블클릭해도 동작하도록 해시(#) 방식을 쓴다.
// 서버 주소로 열면 각 화면이 services/prototype-api.js로 실제 API를 부른다.

// 로그인 없이 볼 수 있는 화면 (/pkg… 결과물 화면도 로그인 없이 연다)
const PUBLIC_ROUTES = ['/', '/setup', '/login', '/signup', '/pwfind']

function render() {
  const path = location.hash.replace('#', '') || '/login' // 주소를 적지 않으면 로그인부터. 화면 목록은 #/ 로 연다
  if (window.trainingPackage) {
    if (!path.startsWith('/pkg') || !Pages[path] || (!pkgLearner && path !== '/pkg/who')) return go('/pkg/who')
    if (path === '/pkg/done' && !pkgState.wrong) return go('/pkg')
  }
  if (path === '/pkg/game' && !SHOW_GAME) return go('/pkg/quiz') // 미니게임은 화면 흐름에서 뺐다 (prototype-ui.js의 SHOW_GAME)
  if (path === '/learn') return go('/learn/video')
  // 자료를 고르지 않고 보기·풀기 주소만 치면 목록부터 보여 준다
  const learnPlay = path.match(/^\/learn\/(video|quiz)\/(play|done)$/)
  if (learnPlay && (!learnState.now || (learnPlay[2] === 'done' && !pkgState.wrong))) return go('/learn/' + learnPlay[1])
  // 영상을 끝까지 보기 전에는 퀴즈 주소를 바로 열어도 영상으로 보낸다. 서버도 이때 낸 답은 받지 않는다
  if (path === '/learn/quiz/play' && !isAdmin() && !pkgState.watched) return go('/learn/video/play')
  // 이미 낸 퀴즈는 뒤로 가기로 돌아와 다시 낼 수 없다. 뒤로 가기가 막히지 않게 주소를 바꿔 끼운다
  if (path === '/learn/quiz/play' && pkgState.quiz.sent) return location.replace('#/learn/quiz')
  if (path === '/pkg/quiz' && LIVE && lesson && Store.company && !isAdmin() && !pkgState.watched) return go('/pkg/video')
  if (path === '/admin') return go('/admin/members')
  if (path === '/admin/jobs') return go('/home') // 변환 작업 현황은 변환 작업에 합쳤다
  // 서버에서 교육영상을 고르지 않고 주소만 치면 목록부터 보여 준다(?course= 주소는 live-course.js가 처리)
  if (LIVE && !lesson && !new URLSearchParams(location.search).has('course') && /^\/pkg\/(video|game|quiz|pretest|done)$/.test(path)) return go('/pkg')
  const page = Pages[path]

  if (!page) return go(Store.company ? homePath() : '/login') // 없는 주소는 처음 화면으로


  // 내려받은 묶음에는 Store가 없으므로 웹에서만 확인한다
  if (!window.trainingPackage && !PUBLIC_ROUTES.includes(path) && !path.startsWith('/pkg')) {
    if (!Store.company) { sessionStorage.setItem('after-login', path); return go('/login') }
    // 작업자는 학습 메뉴, AI 매뉴얼 도우미와 내 정보만 연다. 관리자가 직원 화면을 보다가 관리 화면을 열면 관리 메뉴로 돌아온다
    if (!/^\/(learn|me|ask$)/.test(path)) {
      if (!isAdmin()) return go(homePath())
      sessionStorage.removeItem(STAFF_VIEW)
    }
  }

  document.title = `${page.title} · WI-Sync`
  document.getElementById('app').innerHTML = page.render()
  window.scrollTo(0, 0)
  // 막대 길이처럼 계산한 모양은 data-w(너비)·data-left(위치)로 받아 여기서 적용한다.
  // (서버 보안 정책이 HTML 안의 style="…"을 막기 때문)
  document.querySelectorAll('[data-w]').forEach((el) => (el.style.width = el.dataset.w))
  document.querySelectorAll('[data-left]').forEach((el) => (el.style.left = el.dataset.left))
  if (page.mount) page.mount() // 버튼 클릭 등 동작 연결
}

// 다른 화면으로 이동
function go(path) {
  location.hash = '#' + path
}

let shownHash = location.hash
window.addEventListener('hashchange', () => {
  // 약관 창이 열려 있으면 뒤로 가기는 창만 닫는다. 적던 가입 내용도 그대로 남는다
  const legal = document.getElementById('legalClose')
  if (legal) {
    history.replaceState(null, '', shownHash)
    return legal.click()
  }
  // 고친 내용을 저장하지 않았으면 있던 화면에 그대로 두고 먼저 묻는다
  if (unsaved && location.hash !== shownHash) {
    const target = location.hash
    history.replaceState(null, '', shownHash)
    return askUnsaved(() => { location.hash = target })
  }
  shownHash = location.hash
  document.getElementById('unsavedAsk')?.remove()
  // 삭제·게시 내리기를 묻던 창은 화면을 떠나면 접는다. 돌아왔을 때 갑자기 다시 뜨지 않게
  if (!homeState.busy) Object.assign(homeState, { asking: null, liveAsk: null, bulkAsk: null, unpubAsk: null })
  render()
})
window.addEventListener('DOMContentLoaded', async () => {
  if (LIVE && !location.hash.startsWith('#/pkg')) {
    const requested = location.hash
    try {
      const me = await Api.session()
      if (!requested || requested === '#/login') {
        enterTeamHome(me)
      } else {
        Store.company = teamMember(me)
      }
    } catch {
      Store.company = null
      // 관리자가 아직 없으면 로그인 대신 첫 관리자 만들기부터
      const first = await Api.setupNeeded().catch(() => ({}))
      if (first.needed && ['', '#/', '#/login', '#/signup'].includes(location.hash)) go('/setup')
    }
  }
  render()
})
