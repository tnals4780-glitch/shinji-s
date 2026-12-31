// 시제품 ↔ 백엔드(FastAPI) 연결
// - 서버 주소(http://…/assets/pages/prototype/)로 열면 실제 API(/api/…)를 쓴다.
// - index.html을 더블클릭(file://)하면 예전처럼 가짜 데이터로만 움직인다. 슬라이드 캡처도 이 방식.
// 첫 관리자·가입·로그인·직원 관리의 실제 구현은 back-end/auth.py, back-end/members.py, 서버 상태는 status.py, AI 매뉴얼 도우미는 questions.py. 매뉴얼은 manuals.py·reviews.py, 게시·학습·결과는 courses.py. 문서 정리와 영상·퀴즈 만들기는 LLM 담당의 기능을 llm.py가 불러온다.

const LIVE = location.protocol === 'http:' || location.protocol === 'https:'

const Api = {
  // 공통 요청. 실패하면 서버가 보낸 detail 문구로 Error를 던진다. 401이면 로그인 화면으로 보낸다.
  async call(path, { method = 'GET', data, keepalive, signal } = {}) {
    const json = data !== undefined && !(data instanceof FormData)
    const res = await fetch('/api' + path, {
      method,
      credentials: 'same-origin',
      headers: json ? { 'Content-Type': 'application/json' } : undefined,
      body: json ? JSON.stringify(data) : data,
      keepalive, // 창을 닫아도 끝까지 보낸다
      signal,
    }).catch((err) => {
      if (signal?.aborted) throw err
      throw new Error('서버에 연결하지 못했어요. 인터넷 연결을 확인하고 다시 해 주세요.') }) // 브라우저의 영어 문구 대신
    const body = await res.json().catch(() => ({}))
    // 로그인 없이 여는 화면(로그인, 가입 등)에서는 로그인 화면으로 보내지 않는다
    const open = typeof PUBLIC_ROUTES !== 'undefined' && PUBLIC_ROUTES.includes(location.hash.replace('#', '') || '/')
    if (res.status === 401 && path !== '/login' && !open) {
      // 저장하지 않은 내용이 있으면 화면을 지우지 않는다. 새 탭에서 로그인하면 이어서 저장할 수 있다
      if (unsaved) throw Object.assign(new Error('로그인이 끝났어요. 이 창은 그대로 두고 새 탭에서 로그인한 뒤, 여기로 돌아와 다시 저장해 주세요.'), { status: 401 })
      const back = location.hash.slice(1) // 로그인하면 보려던 화면으로 돌아간다
      if (path === '/session') { sessionStorage.clear(); sessionStorage.setItem('after-login', back); go('/login') } // 화면을 처음 여는 중이라 지울 것이 없다
      else endSession('로그인이 끝났어요. 다시 로그인해 주세요.', back)
    }
    if (!res.ok) {
      const err = new Error(typeof body.detail === 'string' ? body.detail : '요청을 처리하지 못했어요. 입력값을 확인해 주세요.')
      Object.assign(err, { status: res.status, code: body.code, mismatches: body.mismatches, same: body.same })
      throw err
    }
    return body
  },

  login: (username, password, new_password) => Api.call('/login', { method: 'POST', data: { username, password, new_password } }),
  session: () => Api.call('/session'),
  // 첫 관리자 만들기 (관리자가 한 명도 없을 때만). code는 자동으로 열린 첫 설정 창에서 읽는다
  setupNeeded: () => Api.call('/setup'),
  setup: (data) => Api.call('/setup', { method: 'POST', data }),
  // 회원가입. 회사가 등록한 사원 번호만 된다: { number, password, agree }
  signup: (data) => Api.call('/signup', { method: 'POST', data }),
  // 직원 관리. action: stop 정지 · open 정지 해제 · reset 비밀번호 초기화(답에 임시 비밀번호) · leave 퇴사 · back 퇴사 취소
  members: () => Api.call('/members'),
  addMember: (data) => Api.call('/members/add', { method: 'POST', data }),
  editMember: (data) => Api.call('/members/edit', { method: 'POST', data }),
  memberAction: (number, action, reason) => Api.call('/members/action', { method: 'POST', data: { number, action, reason } }),
  // 관리자 추가. 답에 임시 비밀번호가 온다. 넘기기는 memberAction(받을 관리자 ID, 'hand', 사유)
  addAdmin: (admin_id) => Api.call('/members/admins', { method: 'POST', data: { admin_id } }),
  // 명단 CSV. approval 없이 부르면 확인만 하고, 받은 approval을 같이 보내면 저장한다
  importMembers: (file, approval) => {
    const data = new FormData()
    data.append('file', file)
    if (approval) data.append('approval', approval)
    return Api.call('/members/import', { method: 'POST', data })
  },
  logout: () => Api.call('/logout', { method: 'POST' }).catch(() => {}),
  // 내 정보: 부서, 가입일, 로그인한 기기 수
  me: () => Api.call('/me'),
  logoutOthers: () => Api.call('/me/logout-others', { method: 'POST' }),
  // 서버 상태(관리자): 저장 공간, 데이터베이스, LLM 연결, 접속 주소
  status: () => Api.call('/status'),
  changePassword: (current, next) => Api.call('/me/password', { method: 'POST', data: { current, new: next } }),
  manuals: () => Api.call('/manuals'),
  manual: (id) => Api.call('/manuals/' + encodeURIComponent(id)),
  // 같은 매뉴얼 이름·판으로 올린 작업이 있는지 (올리기 전 안내)
  same: (process, version) => Api.call(`/manuals/same?process=${encodeURIComponent(process)}&version=${encodeURIComponent(version)}`),
  // 올리기 전에 PDF 앞쪽에서 매뉴얼 이름과 개정일 찾기. 서버는 파일과 결과를 저장하지 않는다.
  // 답: { name: {value, where, how} 또는 name_note: 못 찾은 까닭, date: {value: 'YYYY-MM-DD', where, how} 또는 date_note }
  manualInfo: (file, signal) => {
    const data = new FormData()
    data.append('file', file)
    return Api.call('/manuals/info', { method: 'POST', data, signal })
  },
  // 등록한 매뉴얼의 이름과 개정일 고치기. 답: { process, version, revision_date, old: {...}, version_kept, videos, same_name_published }
  editManual: (id, process, revision_date) => Api.call('/manuals/' + encodeURIComponent(id) + '/edit', { method: 'POST', data: { process, revision_date } }),
  reviewLog: (id) => `/api/manuals/${encodeURIComponent(id)}/review-log.csv`,
  // 업로드는 보낸 양을 알 수 있게 XMLHttpRequest로 보낸다. onSent(0~1)
  upload: (form, onSent) => new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/manuals')
    xhr.withCredentials = true
    xhr.upload.onprogress = (e) => { if (onSent && e.lengthComputable) onSent(e.loaded / e.total) }
    xhr.upload.onload = () => onSent && onSent(1)
    xhr.onload = () => {
      let body = {}
      try { body = JSON.parse(xhr.responseText) } catch (e) {}
      if (xhr.status === 401) endSession('로그인이 끝났어요. 다시 로그인해 주세요.')
      if (xhr.status >= 200 && xhr.status < 300) return resolve(body)
      const err = new Error(typeof body.detail === 'string' ? body.detail : '요청을 처리하지 못했어요. 입력값을 확인해 주세요.')
      err.status = xhr.status
      reject(err)
    }
    xhr.onerror = () => reject(new Error('서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.'))
    xhr.send(form)
  }),
  // LLM 담당의 기능이 연결됐는지({connected, sample}), 예시 자료 넣기
  llm: () => Api.call('/llm'),
  addSample: () => Api.call('/manuals/sample', { method: 'POST' }),
  retryManual: (id) => Api.call('/manuals/' + encodeURIComponent(id) + '/retry', { method: 'POST' }), // 읽기 실패한 매뉴얼을 저장된 PDF로 다시 정리
  removeManual: (id) => Api.call('/manuals/' + encodeURIComponent(id), { method: 'DELETE' }),
  // AI 매뉴얼 도우미: 물어볼 매뉴얼 목록과 AI 상태({problem, manuals}), 질문하기
  questions: () => Api.call('/questions'),
  ask: (manual, question) => Api.call('/questions', { method: 'POST', data: { manual: Number(manual), question } }),
  // 확인 중인 작업만 받기 전에 한 번 7일 연장. 응답은 GET /manuals/{id}와 같은 모양(expires·days_left·can_extend 포함).
  extend: (id) => Api.call('/manuals/' + encodeURIComponent(id) + '/extend', { method: 'POST' }),
  // removed: 지운 단계 [{ id, reason }]. 순서는 steps의 차례대로 저장된다
  // withoutHeld: 보류한 단계는 빼고 승인. 원문과 다른 값이 있으면 code가 source_mismatch인 오류와 mismatches 목록이 온다.
  review: (id, steps, revision, approve = false, withoutHeld = false, together = false, removed = []) =>
    Api.call(`/manuals/${encodeURIComponent(id)}/review`, { method: 'PUT', data: { steps, revision, approve, without_held: withoutHeld, together, removed } }),
  generate: (id, data) => Api.call(`/manuals/${encodeURIComponent(id)}/generate`, { method: 'POST', data }),
  courses: () => Api.call('/courses'),
  course: (id) => Api.call('/courses/' + encodeURIComponent(id)),
  checks: (id) => Api.call('/courses/' + encodeURIComponent(id) + '/checks'),
  // 게시 전 퀴즈 한 문제: decision은 'checked'(확인함), 'removed'(이 문제 빼기), 'none'(되돌리기). 새 점검 결과가 온다
  // 작업자 위치 조정(관리자, 함체 장면만): 장면 목록, 그 자리의 정지 그림(저장 안 함), 저장, 자동 위치로 되돌리기, 같은 작업 위치 단계, 한꺼번에 저장, 영상만 다시 만들기
  stands: (id) => Api.call(`/courses/${encodeURIComponent(id)}/stands`),
  standImage: (id, step) => Api.call(`/courses/${encodeURIComponent(id)}/stands/${step}/image`),
  standPreview: (id, step, x, y) => Api.call(`/courses/${encodeURIComponent(id)}/stands/${step}/preview`, { method: 'POST', data: { x, y } }),
  saveStand: (id, step, x, y, version) => Api.call(`/courses/${encodeURIComponent(id)}/stands/${step}`, { method: 'PUT', data: { x, y, version } }),
  resetStand: (id, step, version) => Api.call(`/courses/${encodeURIComponent(id)}/stands/${step}?version=${version}`, { method: 'DELETE' }),
  sameStands: (id, step, x, y) => Api.call(`/courses/${encodeURIComponent(id)}/stands/${step}/same?x=${x}&y=${y}`),
  saveStands: (id, items) => Api.call(`/courses/${encodeURIComponent(id)}/stands`, { method: 'PUT', data: { items } }),
  remakeVideo: (id) => Api.call(`/courses/${encodeURIComponent(id)}/remake-video`, { method: 'POST' }),
  checkQuestion: (id, no, decision) => Api.call(`/courses/${encodeURIComponent(id)}/quiz/${encodeURIComponent(no)}/check`, { method: 'POST', data: { decision } }),
  // 이름이 같은 게시 자료가 있으면 code가 same_name인 오류와 same 목록이 온다. same_name에 'down'(예전 것 내리기)이나 'keep'(같이 두기)을 넣어 다시 보낸다
  publish: (id, same_name = 'ask') => Api.call('/courses/' + encodeURIComponent(id) + '/publish', { method: 'POST', data: { same_name } }),
  unpublish: (id) => Api.call('/courses/' + encodeURIComponent(id) + '/unpublish', { method: 'POST' }),
  // 퀴즈 점수. 관리자는 모두, 직원은 자기 기록만 온다
  results: () => Api.call('/results'),
  // 누가 아직 안 했는지 볼 때 쓰는 직원, 게시한 자료, 영상 시청 기록(관리자)
  learners: () => Api.call('/results/learners'),
  watched: (id) => Api.call('/courses/' + encodeURIComponent(id) + '/watched', { method: 'POST' }), // 영상을 끝까지 봤다
  // 이어 볼 위치(초). 응답의 seen은 서버가 본 것으로 적은 곳이다
  position: (id, seconds) => Api.call('/courses/' + encodeURIComponent(id) + '/position', { method: 'POST', data: { seconds }, keepalive: true }),
  packageUrl: (id) => '/api/courses/' + encodeURIComponent(id) + '/package',
  player: (id, kind) => `?course=${encodeURIComponent(id)}#/pkg/${kind}`,
  analysis: (id) => `/api/manuals/${encodeURIComponent(id)}/analysis.json`,
  pageImage: (id, page) => `/api/manuals/${encodeURIComponent(id)}/pages/${page}`,
  photo: (id, name) => `/api/manuals/${encodeURIComponent(id)}/photos/${encodeURIComponent(name)}`,
  videoUrl: (id) => `/api/courses/${encodeURIComponent(id)}/video`,
}

// 서버의 확인 필요 문구(issues)를 화면설계서의 4가지 분류로 나눈다.
// 백엔드가 분류를 따로 주지 않아서 문구의 낱말로 고른다. 분류 API가 생기면 이 함수만 바꾸면 된다.
function issueType(text) {
  // 옮겨 적은 원문에 다른 분류의 낱말이 있어도 AI 검수가 적은 분류를 따른다
  const finding = text.match(/^AI 검수: (값이 없음|값이 다름)(?: · |$)/)
  if (finding) return finding[1]
  if (/이름(?!표)|명칭|용어/.test(text)) // '규격 이름표에…'는 이름이 다르다는 뜻이 아니다
    return '이름이 다름'
  if (/다릅니다|달라|여러 개|서로/.test(text)) return '값이 다름'
  if (/없습니다|없어|비어|빠/.test(text)) return '값이 없음'
  return '뜻이 애매함'
}

// 매뉴얼 상태 → 홈 목록 표시
// 대기 중·변환 중은 이어서 갈 화면이 없다(next 없음). 변환이 끝나면 확인 필요·읽기 실패 중 하나가 된다.
const MANUAL_STATUS = {
  waiting: { label: '대기 중', tone: 'blue', wait: '대기 중…' },
  converting: { label: '변환 중', tone: 'blue', wait: '변환 중…' },
  llm_wait: { label: 'AI 연결 대기', tone: 'gray' }, // AI가 켜지면(LLM 담당의 기능이 없으면 연결되면) 서버가 저절로 이어서 정리한다
  draft: { label: '확인 필요', tone: 'yellow', next: '/review', btn: '이어서 하기' },
  needs_review: { label: '확인 필요', tone: 'yellow', next: '/review', btn: '이어서 하기' },
  approved: { label: '확인 완료', tone: 'green', next: '/preview', btn: '미리보기' },
  unreadable: { label: '읽기 실패', tone: 'red', next: '/upload', btn: '다시 올리기' },
}

// 대기 중이면 앞 순서까지 붙인 상태 이름
function manualLabel(m) {
  const label = (MANUAL_STATUS[m.status] || {}).label || m.status
  return m.status === 'waiting' ? `${label} · ${m.ahead ? `앞 순서 ${m.ahead}개` : '다음 차례'}` : label
}

// 보류하면 게시가 막히는 수치 항목인지. 서버(Back_end/app/reviews/holds.py의 NUMERIC)와 같은 낱말을 쓴다.
const NUMERIC_ITEM = /토크|규격|치수|길이|온도|압력|수치|단위|N·m|(?<![a-z])mm(?![a-z])|(?<![a-z])M\d/i
const heldSteps = (outline) => outline.map((step, i) => ({ step, no: i + 1 })).filter(({ step }) => Object.keys(step.holds || {}).length)
const numericHeld = (outline) => heldSteps(outline).some(({ step }) => Object.keys(step.holds).some((issue) => NUMERIC_ITEM.test(`${step.title} ${issue}`)))

// 서버에 아직 API가 없어 가짜 데이터로 보여 주는 화면에 붙이는 안내
function mockBanner(what) {
  return LIVE ? `<div class="notice orange small">이 화면은 아직 쓸 수 없어요. ${what} 기능이 생기기 전까지 예시 내용을 보여 드려요.</div>` : ''
}

// 서버(LIVE)에 아직 API가 없는 기능: 숨기지 않고 보여 주되 "아직 쓸 수 없어요" 표시를 붙인다(원인을 찾기 쉽게).
function noApi(what) {
  return LIVE ? `<span class="badge orange no-api" title="${what} 기능은 아직 만들고 있어요">아직 쓸 수 없어요</span>` : ''
}

// 서버의 보관 정보(days_left·auto_delete) → "n일 뒤 자동 삭제" 문구. 하루 남으면 빨갛게.
function leftLabel(m) {
  if (!m || m.auto_delete === false) return '자동 삭제 꺼짐'
  return m.days_left <= 1 ? '<b class="del-soon">내일 자동 삭제</b>' : `${m.days_left}일 뒤 자동 삭제`
}

// 날짜(초 단위) → 2026.12.16
function ymd(seconds) {
  if (!seconds) return ''
  const d = new Date(seconds * 1000)
  return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`
}
