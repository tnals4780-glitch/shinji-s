// CVT_RESULT_01 학습 결과: 작업자가 퀴즈를 마치고 내보낸 CSV 파일을 올려 표로 모아 본다.
// 파일은 이 브라우저 안에서만 읽고 서버에 올리거나 저장하지 않는다(화면을 닫으면 사라짐).
// 같은 사번은 한 사람으로 합치고, 판이 다르면 줄을 나눈다.
const RESULT_ROWS = [
  ['2024001', '홍길동', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '3/5', '4/5', 1, '12.19 14:02', '현장 태블릿 1'],
  ['2024015', '이영희', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '2/5', '5/5', 0, '12.19 15:40', '현장 태블릿 1'],
  ['2023102', '박철수', '판넬 조립 작업지침서', 'Rev.3', '부스바 체결', '4/5', '3/5', 2, '12.20 09:15', '조립동 PC'],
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
        <p class="muted small merge-note">${s.files ? (s.merged ? `같은 사번·같은 판 기록 ${s.merged}개는 가장 늦게 끝낸 기록 하나로 합쳤어요. ` : '') : LIVE ? '' : '같은 사번 파일 2개(홍길동)는 한 줄로 합쳤어요. '}판이 다르면 따로 보여요. 오프라인 파일이라 고칠 수 있으니 공식 평가는 현장 확인과 함께 써요.</p>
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
      try { navigator.clipboard.writeText(txt) } catch (e) {}
      s.copied = true; render()
    }
  },
}

// 서버에 연결하면(LIVE) 직원이 학습 메뉴에서 푼 퀴즈 점수를 서버가 모아 준다 (GET /api/results)
// 한 사람이 같은 자료를 여러 번 풀면 한 줄로 합친다: 첫 점수, 가장 높은 점수, 푼 횟수.
if (LIVE) {
  const HEAD = ['이름', '이메일', '매뉴얼 · 판', '첫 점수', '가장 높은 점수', '푼 횟수', '완료', '마지막으로 푼 때']
  const live = { rows: null, error: '', manual: 'all', copied: false }
  const when = (seconds) => shortTime(new Date(seconds * 1000).toISOString())
  // 서버는 최근 것부터 준다
  const merge = (list) => {
    const people = new Map()
    for (const r of list) {
      const key = r.email + '|' + r.course
      const row = people.get(key) || { name: r.name, email: r.email, manual: `${r.process} · ${r.version}`, last: r.created, best: 0, tries: 0 }
      Object.assign(row, { first: r.score, total: r.total, best: Math.max(row.best, r.score), tries: row.tries + 1 })
      people.set(key, row)
    }
    return [...people.values()]
  }
  const cells = (r) => [r.name, r.email, r.manual, `${r.first}/${r.total}`, `${r.best}/${r.total}`, `${r.tries}번`, r.best === r.total ? '예' : '아니요', when(r.last)]
  const shown = () => live.rows.filter((r) => live.manual === 'all' || r.manual === live.manual)

  Pages['/results'] = {
    title: '학습 결과',
    render() {
      const s = live
      const top = (side = '') => `${header()}<main class="page"><div class="title-row"><div><h1>학습 결과</h1>
        <p class="sub">직원이 학습 메뉴에서 퀴즈를 풀면 점수가 여기에 모여요.</p></div>${side}</div>`
      if (!s.rows) return `${top()}<p class="${s.error ? 'error' : 'muted'}" role="${s.error ? 'alert' : 'status'}">${esc(s.error) || '불러오는 중…'}</p></main>`
      if (!s.rows.length) return `${top()}<div class="empty card"><strong>아직 퀴즈를 푼 직원이 없어요</strong><p class="muted">자료를 게시하면 직원이 학습 메뉴에서 영상을 보고 퀴즈를 풀 수 있어요.</p></div></main>`
      const manuals = [...new Set(s.rows.map((r) => r.manual))].sort()
      const rows = shown()
      const done = rows.filter((r) => r.best === r.total).length
      const average = rows.length ? Math.round(rows.reduce((sum, r) => sum + r.first / r.total, 0) / rows.length * 100) : 0
      return `${top(`<button class="btn primary big" id="copy">${s.copied ? '✓ 복사했어요' : '표 복사 (엑셀에 붙여 넣기)'}</button>`)}
        <div class="summary">
          <div class="card"><span class="muted small">퀴즈를 푼 직원</span><strong class="huge">${new Set(rows.map((r) => r.email)).size}명</strong></div>
          <div class="card"><span class="muted small">완료 (퀴즈 모두 맞힘)</span><strong class="huge">${done}건</strong></div>
          <div class="card"><span class="muted small">첫 점수 평균</span><strong class="huge">${average}%</strong></div>
          <div class="card"><label class="muted small" for="manual">매뉴얼</label><select id="manual"><option value="all">모든 매뉴얼</option>${manuals.map((m) => `<option ${s.manual === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select></div>
        </div>
        <div class="table-wrap"><table class="table">
          <thead><tr>${HEAD.map((h) => `<th>${h}</th>`).join('')}</tr></thead>
          <tbody>${rows.map((r) => `<tr>${cells(r).map((v, i) => `<td data-l="${HEAD[i]}">${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody>
        </table></div>
        <p class="muted small merge-note">매뉴얼을 지우면 그 학습 결과도 함께 지워져요. 보관하려면 표를 복사해 두세요.</p></main>`
    },
    async mount() {
      bindLogout()
      if (!live.fresh) {
        // 화면을 열 때마다 새로 불러온다
        try { live.rows = merge(await Api.results()); live.error = '' } catch (err) { live.rows = null; live.error = err.message }
        if (location.hash !== '#/results') return
        live.fresh = true
        return render()
      }
      live.fresh = false
      const pick = document.getElementById('manual')
      if (!pick) return
      const redraw = () => { live.fresh = true; render() }
      pick.onchange = () => { live.manual = pick.value; live.copied = false; redraw() }
      document.getElementById('copy').onclick = async () => {
        // 엑셀이 수식으로 읽지 않게 =+-@로 시작하는 칸 앞에 '를 붙인다
        const safe = (v) => (/^\s*[=+@-]/.test(v) ? "'" + v : v)
        const text = [HEAD, ...shown().map((r) => cells(r).map(safe))].map((r) => r.join('\t')).join('\n')
        try { await navigator.clipboard.writeText(text); live.copied = true } catch (err) { live.copied = false }
        redraw()
      }
    },
  }
}
