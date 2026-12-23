// 라우터: 주소창의 # 뒤 경로(#/login, #/home …)를 보고 맞는 화면을 그린다.
// 서버 없이 index.html을 더블클릭해도 동작하도록 해시(#) 방식을 쓴다.
// 서버 주소로 열면 각 화면이 services/prototype-api.js로 실제 API를 부른다.

// 로그인 없이 볼 수 있는 화면 (/pkg… 결과물 화면도 로그인 없이 연다)
const PUBLIC_ROUTES = ['/', '/login', '/signup', '/verify', '/pwfind', '/pwreset']

function render() {
  const path = location.hash.replace('#', '') || '/'
  if (window.trainingPackage) {
    if (!path.startsWith('/pkg') || !Pages[path] || (!pkgLearner && path !== '/pkg/who')) return go('/pkg/who')
    if (path === '/pkg/done' && !pkgState.wrong) return go('/pkg')
  }
  if (path === '/pkg/game' && !SHOW_GAME) return go('/pkg/quiz') // 미니게임은 화면 흐름에서 뺐다 (prototype-ui.js의 SHOW_GAME)
  if (path === '/admin') return go('/admin/members')
  // 서버에서 교육영상을 고르지 않고 주소만 치면 목록부터 보여 준다(?course= 주소는 live-course.js가 처리)
  if (LIVE && !lesson && !new URLSearchParams(location.search).has('course') && /^\/pkg\/(video|game|quiz|pretest|done)$/.test(path)) return go('/pkg')
  const page = Pages[path]

  if (!page) return go('/') // 없는 주소는 화면 목록으로

  // 로그인 안 했으면 로그인 화면으로 보낸다
  if (!PUBLIC_ROUTES.includes(path) && !path.startsWith('/pkg') && !Store.company) { sessionStorage.setItem('after-login', path); return go('/login') }

  // 내려받은 묶음에는 Store가 없으므로 웹에서만 확인한다
  if (!window.trainingPackage) {
    // 서버 관리자는 변환 작업을 하지 않는다. 회원 화면 주소를 열면 서버 관리로 보낸다
    if (Store.company?.role === 'server_admin' && !PUBLIC_ROUTES.includes(path) && !/^\/(pkg|admin|me)/.test(path)) return go('/admin/members')
    // 이메일 인증 전에는 주소를 직접 쳐도 업로드를 열지 않는다
    if (path === '/upload' && Store.company?.verified === false) return go('/home')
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

window.addEventListener('hashchange', render)
window.addEventListener('DOMContentLoaded', async () => {
  if (LIVE && !location.hash.startsWith('#/pkg')) {
    const requested = location.hash
    try {
      const me = await Api.session()
      if (!requested || requested === '#/login') {
        enterTeamHome(me)
      } else {
        Store.company = { name: '', manager: me.username, role: me.role }
      }
    } catch {
      Store.company = null
    }
  }
  render()
})
