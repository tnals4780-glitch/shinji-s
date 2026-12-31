// CVT_RESULT_01 학습 결과: 작업자가 퀴즈를 마치고 내보낸 CSV 파일을 올려 표로 모아 본다.
// 파일은 이 브라우저 안에서만 읽고 서버에 올리거나 저장하지 않는다(화면을 닫으면 사라짐).
// 같은 사번은 한 사람으로 합치고, 판이 다르면 줄을 나눈다.
const RESULT_ROWS = [
  ['2024001', '가상사', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '3/5', '4/5', 1, '12.19 14:02', '현장 태블릿 1'],
  ['2024015', '가상다', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '2/5', '5/5', 0, '12.19 15:40', '현장 태블릿 1'],
  ['2023102', '가상나', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '4/5', '3/5', 2, '12.20 09:15', '조립동 PC'],
  ['2023088', '최민수', '판넬 조립 작업지침서', 'Rev.2', '부스바 체결', '3/5', '4/5', 1, '12.02 11:30', '조립동 PC'],
]
const RESULT_HEAD = ['사번', '이름', '매뉴얼 · 판', '교육영상', '사전', '사후 첫 점수', '다시 푼 횟수', '완료 일시', '기기']
// rows: 화면에 보일 줄. 서버(LIVE)에서는 빈 표로 시작하고, 파일로 열면 예시 4줄로 시작한다.
let resultState = { rev: 'all', copied: false, rows: LIVE ? [] : RESULT_ROWS, files: 0, skipped: [], merged: 0 }

// 결과물(pkg.js)의 "학습 결과 내보내기" CSV 머리줄. 다섯째 칸은 2026-12-23 전에 받은 묶음에서는 '강좌'라서 둘 다 읽는다
const RESULT_CSV_HEAD = ['사번', '이름', '매뉴얼', '판', '교육영상', '사전 평가', '사후 첫 점수', '다시 푼 횟수', '완료', '완료 일시', '기기']

// 따옴표·쉼표·줄바꿈이 든 칸까지 읽는 작은 CSV 읽기
function parseCsv(text) {
  const rows = [[]]
  let cell = '', quoted = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++ }
      else if (ch === '"') quoted = false
      else cell += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') { rows[rows.length - 1].push(cell); cell = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      rows[rows.length - 1].push(cell); cell = ''; rows.push([])
    } else cell += ch
  }
  rows[rows.length - 1].push(cell)
  return rows.filter((r) => r.some((v) => v.trim()))
}

// 내보낼 때 수식 막으려고 붙인 ' 를 떼고 보여 준다
const unguard = (v) => String(v).replace(/^'(?=[\s=+@-])/, '')

function shortTime(iso) {
  const d = new Date(iso)
  if (isNaN(d)) return iso
  return `${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

// 파일 여러 개 → 표의 줄. 같은 사번·같은 판은 가장 늦게 끝낸 기록 하나로 합치고, 판이 다르면 따로 둔다.
async function readResultFiles(files) {
  const byKey = new Map(), skipped = []
  let count = 0
  for (const file of files) {
    const rows = parseCsv((await file.text()).replace(/^\ufeff/, ''))
    const head = (rows[0] || []).map((v) => v.trim())
    if (RESULT_CSV_HEAD.some((h, i) => head[i] !== h && !(i === 4 && head[i] === '강좌')) || rows.length < 2) { skipped.push(file.name); continue }
    for (const r of rows.slice(1)) {
      const v = r.map(unguard)
      if (!v[0]) continue
      count++
      const key = `${v[0]}|${v[2]}|${v[3]}`
      const old = byKey.get(key)
      if (!old || String(v[9]) > String(old[9])) byKey.set(key, v)
    }
  }
  const rows = [...byKey.values()].map((v) => [v[0], v[1], v[2], v[3], v[4], v[5], v[6], Number(v[7]) || 0, shortTime(v[9]), v[10], v[8]])
  return { rows, skipped, merged: count - rows.length }
}

Pages['/results'] = {
  title: '학습 결과',
  render() {
    const s = resultState
    const revs = [...new Set(s.rows.map((r) => r[3]))].sort()
    const rows = s.rows.filter((r) => s.rev === 'all' || r[3] === s.rev)
    const done = rows.filter((r) => r[10] === undefined || r[10] === '예').length
    const avg = (i) => { const n = rows.map((r) => Number(String(r[i]).split('/')[0])).filter((x) => !isNaN(x)); return n.length ? (n.reduce((a, x) => a + x, 0) / n.length).toFixed(1) : '-' }
    return `
      ${header()}
      <main class="page">
        <div class="title-row">
          <div><h1>학습 결과</h1>
          <p class="sub">작업자가 퀴즈를 마치고 "학습 결과 내보내기"로 저장한 CSV를 올리면 한 표로 모아 봐요.</p></div>
          <button class="btn primary big" id="copy">${s.copied ? '✓ 복사했어요' : '표 복사 (엑셀에 붙여 넣기)'}</button>
        </div>
        <div class="notice blue small">🔒 올린 CSV는 이 브라우저 안에서만 읽고 서버에 보내거나 저장하지 않아요. 화면을 닫으면 사라지니 표를 복사해 회사에 보관해 주세요.</div>
        <label class="drop small-drop" id="drop"><input type="file" id="csvFiles" accept=".csv,text/csv" multiple hidden />CSV 파일 여러 개를 끌어 놓거나 눌러서 고르세요<br><span class="muted small">${s.files ? `파일 ${s.files}개를 읽었어요` : LIVE ? '아직 올린 파일이 없어요' : '지금은 예시 파일 4개를 불러온 상태예요'}</span></label>
        ${s.skipped.length ? `<div class="notice orange small" role="alert">학습 결과 파일이 아니에요: ${s.skipped.map(esc).join(', ')} (이 파일은 빼고 모았어요)</div>` : ''}
        <div class="summary">
          <div class="card"><span class="muted small">작업자</span><strong class="huge">${new Set(rows.map((r) => r[0])).size}명</strong></div>
          <div class="card"><span class="muted small">완료 (퀴즈 모두 맞힘)</span><strong class="huge">${done}명</strong></div>
          <div class="card"><span class="muted small">사전 → 사후 첫 점수 평균</span><strong class="huge">${avg(5)} → ${avg(6)}</strong></div>
          <div class="card"><span class="muted small">판</span><select id="rev"><option value="all">모든 판</option>${revs.map((r) => `<option ${s.rev === r ? 'selected' : ''}>${esc(r)}</option>`).join('')}</select></div>
        </div>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>사번</th><th>이름</th><th>매뉴얼 · 판</th><th>교육영상</th><th>사전</th><th>사후 첫 점수</th><th>다시 푼 횟수</th><th>완료 일시</th><th>기기</th></tr></thead>
          <tbody>${rows.length ? rows.map((r) => `<tr>${[r[0], r[1], r[2] + ' · ' + r[3], r[4], r[5], r[6], r[7], r[8], r[9]].map((v, i) => `<td data-l="${RESULT_HEAD[i]}">${esc(v)}</td>`).join('')}</tr>`).join('') : `<tr><td colspan="9" class="muted">작업자가 내보낸 CSV를 올리면 여기에 모여요.</td></tr>`}</tbody>
        </table></div>
        <p class="muted small merge-note">${s.files ? (s.merged ? `같은 사번·같은 판 기록 ${s.merged}개는 가장 늦게 끝낸 기록 하나로 합쳤어요. ` : '') : LIVE ? '' : '같은 사번 파일 2개(가상사)는 한 줄로 합쳤어요. '}판이 다르면 따로 보여요. 오프라인 파일이라 고칠 수 있으니 공식 평가는 현장 확인과 함께 써요.</p>
      </main>`
  },
  mount() {
    bindLogout()
    const s = resultState
    document.getElementById('rev').onchange = (e) => { s.rev = e.target.value; render() }
    const load = async (files) => {
      if (!files.length) return
      const got = await readResultFiles([...files])
      Object.assign(s, got, { files: files.length, rev: 'all', copied: false })
      render()
    }
    document.getElementById('csvFiles').onchange = (e) => load(e.target.files)
    const drop = document.getElementById('drop')
    drop.ondragover = (e) => e.preventDefault()
    drop.ondrop = (e) => { e.preventDefault(); load(e.dataTransfer.files) }
    document.getElementById('copy').onclick = () => {
      const shown = s.rows.filter((r) => s.rev === 'all' || r[3] === s.rev)
      const txt = [RESULT_HEAD, ...shown.map((r) => [r[0], r[1], r[2] + ' · ' + r[3], r[4], r[5], r[6], r[7], r[8], r[9]])].map((r) => r.join('\t')).join('\n')
      copyText(txt)
      s.copied = true; render()
    }
  },
}

// 서버에 연결하면(LIVE) 직원이 학습 메뉴에서 푼 퀴즈 점수를 서버가 모아 준다 (GET /api/results)
// 한 사람이 같은 자료를 여러 번 풀면 한 줄로 합친다: 첫 점수, 가장 높은 점수, 푼 횟수.
// 게시한 자료마다 아직 퀴즈를 풀지 않은 직원도 한 줄씩 넣는다 (GET /api/results/learners)
if (LIVE) {
  const HEAD = ['이름', '사원 번호', '부서', '매뉴얼 · 판', '상태', '첫 점수', '가장 높은 점수', '푼 횟수', '마지막으로 푼 때']
  const STATUS = { none: ['가입 전', 'gray'], new: ['시작 전', 'gray'], open: ['영상 보는 중', 'blue'], seen: ['퀴즈 남음', 'blue'], wrong: ['틀린 문제 남음', 'orange'], closed: ['더 풀 수 없음', 'gray'], done: ['완료', 'green'] }
  const VIEWS = { all: '모두', todo: '아직 안 끝낸 직원', done: '완료한 직원' }
  const MAX = 200 // 한 번에 보여 줄 줄 수. 복사는 모두 한다
  const live = { rows: null, courses: [], people: [], error: '', manual: 'all', team: 'all', view: 'all', q: '', copied: false, more: new Set() } // more: 휴대폰에서 펼쳐 둔 줄
  const when = (seconds) => shortTime(new Date(seconds * 1000).toISOString())
  // 서버는 최근 것부터 준다
  const merge = (list, { people, courses, watches }) => {
    const who = new Map(people.map((p) => [p.number, p])), open = new Set(courses.map((c) => c.id)), rows = new Map()
    const label = (r, end) => `${r.process} · ${r.version}${end}`
    for (const r of list) {
      const key = r.number + '|' + r.course
      const row = rows.get(key) || { name: r.name, number: r.number, team: who.get(r.number)?.department || '', state: who.get(r.number)?.state,
        manual: label(r, r.deleted ? ' (지운 매뉴얼)' : open.has(r.course) ? '' : ' (내린 자료)'), last: r.created, best: 0, tries: 0 }
      Object.assign(row, { first: r.score, total: r.total, best: Math.max(row.best, r.score), tries: row.tries + 1 })
      // 내린 자료나 정지·퇴사한 직원은 더 풀 수 없다. 안 끝낸 것으로 세지 않는다
      row.status = row.best === row.total ? 'done' : open.has(r.course) && row.state === 'on' ? 'wrong' : 'closed'
      rows.set(key, row)
    }
    const seen = new Map(watches.map((w) => [w.number + '|' + w.course, w.done ? 'seen' : 'open']))
    const todo = []
    // 퇴사했거나 이용을 정지한 직원은 할 수 없으니 넣지 않는다
    for (const course of courses) for (const p of people) {
      const key = p.number + '|' + course.id
      if (rows.has(key) || !['on', 'none'].includes(p.state)) continue
      todo.push({ name: p.name, number: p.number, team: p.department, manual: label(course, ''), status: p.state === 'none' ? 'none' : seen.get(key) || 'new', tries: 0 })
    }
    return [...rows.values(), ...todo]
  }
  const rowKey = (r) => r.number + '|' + r.manual
  const cells = (r) => [r.name + ({ left: ' (퇴사)', off: ' (이용 정지)' }[r.state] || ''), r.number, r.team, r.manual, STATUS[r.status][0],
    ...(r.tries ? [`${r.first}/${r.total}`, `${r.best}/${r.total}`, `${r.tries}번`, when(r.last)] : ['-', '-', '-', '-'])]
  const key = (text) => String(text).normalize('NFKC').toLowerCase().replace(/\s+/g, '')
  // 카드의 숫자는 매뉴얼, 부서, 이름으로 고른 것을 세고, 표는 거기서 보기까지 고른다
  const match = (one, team) => (live.team === 'all' || team === live.team) && (!live.q.trim() || key(one.name + ' ' + one.number).includes(key(live.q)))
  const picked = () => live.rows.filter((r) => (live.manual === 'all' || r.manual === live.manual) && match(r, r.team))
  const isTodo = (r) => !['done', 'closed'].includes(r.status)
  const shown = () => picked().filter((r) => live.view === 'all' || (live.view === 'done' ? r.status === 'done' : isTodo(r)))
  const options = (list, now, all) => `<option value="all">${all}</option>${list.map((v) => `<option value="${esc(v)}" ${now === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}`
  const body = () => {
    const base = picked(), rows = shown()
    const people = live.people.filter((p) => match(p, p.department)), able = people.filter((p) => ['on', 'none'].includes(p.state)).length
    const done = base.filter((r) => r.status === 'done').length, tried = base.filter((r) => r.tries)
    const average = tried.length ? `${Math.round(tried.reduce((sum, r) => sum + r.first / r.total, 0) / tried.length * 100)}%` : '-'
    return `<div class="summary">
        <div class="card"><span class="muted small">등록한 직원</span><strong class="huge">${people.length}명</strong>${able < people.length ? `<span class="muted small">정지·퇴사를 빼면 ${able}명</span>` : ''}</div>
        <div class="card"><span class="muted small">완료 (퀴즈 모두 맞힘)</span><strong class="huge">${done}건</strong></div>
        <div class="card"><span class="muted small">아직 안 끝냄</span><strong class="huge">${base.filter(isTodo).length}건</strong></div>
        <div class="card"><span class="muted small">첫 점수 평균 (푼 직원만)</span><strong class="huge">${average}</strong></div>
      </div>
      <div class="table-wrap"><table class="table">
        <thead><tr>${HEAD.map((h) => `<th>${h}</th>`).join('')}</tr></thead>
        <tbody>${rows.slice(0, MAX).map((r) => `<tr${live.more.has(rowKey(r)) ? ' class="open"' : ''}>${cells(r).map((v, i) => `<td data-l="${HEAD[i]}"${v === '-' ? ' class="blank"' : ''}>${i === 4 ? `<span class="badge ${STATUS[r.status][1]}">${v}</span><button class="link more" type="button" data-more="${esc(rowKey(r))}" aria-expanded="${live.more.has(rowKey(r))}" aria-label="${esc(r.name)} 자세히">${live.more.has(rowKey(r)) ? '접기' : '펼치기'}</button>` : esc(v)}</td>`).join('')}</tr>`).join('')
          || `<tr><td colspan="${HEAD.length}" class="muted">조건에 맞는 직원이 없어요.</td></tr>`}</tbody>
      </table></div>
      ${rows.length > MAX ? `<p class="muted small">${rows.length}줄 중 ${MAX}줄만 보여요. 표 복사는 모두 복사해요.</p>` : ''}`
  }

  Pages['/results'] = {
    title: '학습 결과',
    render() {
      const s = live
      const top = (side = '') => `${header()}<main class="page"><div class="title-row"><div><h1>학습 결과</h1>
        <p class="sub">게시한 자료를 누가 끝냈고 누가 아직 안 했는지 봐요.</p></div>${side}</div>`
      if (!s.rows) return `${top()}<p class="${s.error ? 'error' : 'muted'}" role="${s.error ? 'alert' : 'status'}">${esc(s.error) || '불러오는 중…'}</p></main>`
      if (!s.rows.length) return `${top()}<div class="empty card">${s.courses.length
        ? s.people.length
          ? `<strong>지금 학습할 수 있는 직원이 없어요</strong><p class="muted">등록한 직원 ${s.people.length}명이 모두 이용 정지나 퇴사 상태예요. 직원 관리에서 직원을 등록하거나 정지를 풀면 누가 했는지 여기에 보여요.</p><a class="btn" href="#/admin/members">직원 관리로 가기</a>`
          : '<strong>등록한 직원이 없어요</strong><p class="muted">직원 관리에서 직원을 등록하면 누가 했는지 여기에 보여요.</p><a class="btn" href="#/admin/members">직원 관리로 가기</a>'
        : '<strong>게시한 자료가 없어요</strong><p class="muted">자료를 게시하면 직원이 학습 메뉴에서 영상을 보고 퀴즈를 풀 수 있어요.</p>'}</div></main>`
      const all = (name) => [...new Set(s.rows.map((r) => r[name]).filter(Boolean))].sort()
      return `${top(`<button class="btn primary big" id="copy">${s.copied ? '✓ 복사했어요' : '표 복사 (엑셀에 붙여 넣기)'}</button>`)}
        <div class="result-pick">
          <label>매뉴얼<select id="manual">${options(all('manual'), s.manual, '모든 매뉴얼')}</select></label>
          <label>부서<select id="team">${options(all('team'), s.team, '모든 부서')}</select></label>
          <label>보기<select id="view">${Object.entries(VIEWS).map(([v, name]) => `<option value="${v}" ${s.view === v ? 'selected' : ''}>${name}</option>`).join('')}</select></label>
          <label>직원 찾기<input id="q" type="search" placeholder="이름, 사원 번호" value="${esc(s.q)}" autocomplete="off"></label>
        </div>
        <div id="resultBody">${body()}</div>
        <p class="muted small merge-note">이용을 정지했거나 퇴사한 직원은 퀴즈를 푼 기록만 보여요. 매뉴얼을 지우거나 게시를 내려도 그 학습 결과는 여기에 남아요. 이런 기록은 모두 맞히지 못했으면 "더 풀 수 없음"으로 나오고, "아직 안 끝냄"에 세지 않아요.</p></main>`
    },
    async mount() {
      bindLogout()
      if (!live.fresh) {
        // 화면을 열 때마다 새로 불러온다
        try {
          const [list, more] = await Promise.all([Api.results(), Api.learners()])
          Object.assign(live, { rows: merge(list.filter((r) => r.kind === 'quiz'), more), courses: more.courses, people: more.people, error: '', copied: false })
          // 고른 매뉴얼이나 부서가 없어졌으면 모두로 되돌린다
          for (const name of ['manual', 'team']) if (!live.rows.some((r) => r[name] === live[name])) live[name] = 'all'
        } catch (err) { live.rows = null; live.error = err.message }
        if (location.hash !== '#/results') return
        live.fresh = true
        return render()
      }
      live.fresh = false
      const copy = document.getElementById('copy')
      if (!copy) return
      // 표만 다시 그려 적던 글자와 초점을 지킨다
      const redraw = () => { document.getElementById('resultBody').innerHTML = body(); copy.textContent = live.copied ? '✓ 복사했어요' : '표 복사 (엑셀에 붙여 넣기)' }
      for (const name of ['manual', 'team', 'view']) document.getElementById(name).onchange = (e) => { live[name] = e.target.value; live.copied = false; redraw() }
      document.getElementById('q').oninput = (e) => { live.q = e.target.value; live.copied = false; redraw() }
      document.getElementById('resultBody').onclick = (e) => {
        const b = e.target.closest('[data-more]')
        if (!b) return
        const on = !live.more.has(b.dataset.more)
        live.more[on ? 'add' : 'delete'](b.dataset.more)
        b.closest('tr').classList.toggle('open', on)
        b.setAttribute('aria-expanded', on)
        b.textContent = on ? '접기' : '펼치기'
      }
      copy.onclick = async () => {
        // 엑셀이 수식으로 읽지 않게 =+-@로 시작하는 칸 앞에 '를 붙인다. 비어 있다는 뜻의 -는 그대로 둔다
        const safe = (v) => (v !== '-' && /^\s*[=+@-]/.test(v) ? "'" + v : v)
        live.copied = await copyTable([HEAD, ...shown().map((r) => cells(r).map(safe))])
        redraw()
      }
    },
  }
}
