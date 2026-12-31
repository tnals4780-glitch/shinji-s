// CVT_REVIEW_01 내용 확인: 확인이 필요한 항목만 원문과 대조해 교육에 쓸 값을 고른다
// 분류 4가지(값이 다름 · 값이 없음 · 뜻이 애매함 · 이름이 다름)는 접어 두고 개수만 보여 준다.
// 서버 연결 시(LIVE): 매뉴얼의 작업 단계 중 확인 필요 문구(issues)가 있는 것을 항목으로 만든다.
//   확인 = 문제가 있는 칸만 고치고(또는 그대로 두고) 해당 문구를 지운 뒤 PUT /api/manuals/{id}/review 로 저장.
//   읽어 보고 맞으면 되는 확인(작업 순서, 작업 제목)은 목록으로 보고 한꺼번에 확인한다. 서버가 단계의 together로 알려 준 것만 된다.
//   남은 항목이 없으면 승인(approve)하고 POST /api/manuals/{id}/generate 로 교육 자료를 만든다.
//   남은 항목을 모두 보류했으면 보류한 단계만 빼고(without_held) 승인해 만들 수 있다.
//   고른 값이 원문과 다르면 서버가 source_mismatch로 거절한다 → 사유를 적고 "이 값으로 확정"하면 단계의 confirmed에 넣어 다시 저장한다.
function freshReview() {
  return { index: 0, done: [], hold: [], choice: null, open: [], doc: null, error: '', busy: false, holding: false, mismatch: null, field: '', typed: '', typedFor: '', saved: '', bulk: '', notes: {}, noteError: null, notesOpen: false }
}
let reviewState = freshReview()

// 작업 단계의 칸들. 내용 확인에서는 읽기만 하고 직접 수정(edit.js)에서 고친다
const STEP_FIELDS = [['part', '부품'], ['tool', '공구'], ['spec', '규격'], ['condition', '적용 조건'], ['direction', '방향'], ['caution', '주의사항']]
// 띄어쓰기와 칸 구분을 뺀 글이 원문 근거 안에 그대로 있는지 (서버의 values.py와 같은 기준)
const plainText = (text) => String(text || '').normalize('NFKC').toLowerCase()
  .replace(/(?<![a-z])([kcm]?n|k?gf)[ \t]*[·⋅.*/-][ \t]*(?=c?m(?![a-z0-9]))/g, '$1').replace(/[\s|]+/g, '')
const cautionDiffers = (step) => String(step.caution || '').trim().split(/\n|(?<=[.!?])\s+/).some((line) => !plainText(step.quote).includes(plainText(line)))
const CAUTION_NOTE = '원문 근거에 그대로 없는 주의사항이에요. 뜻이 달라지지 않았는지 원문과 견줘 보세요.'
// 스캔한 쪽의 그림에서 AI가 읽은 단계인지. 서버가 원문 위치 끝에 붙인다(ai/ai/llm/pdf_vision.py의 IMAGE_LOCATOR_SUFFIX)
const fromImage = (locator) => / 이미지 판독$/.test(locator || '')
const imageBadge = (step) => (fromImage(step.locator) ? '<span class="badge purple">이미지에서 읽음</span>' : '')
const IMAGE_NOTE = '아래 글은 AI가 원문 그림에서 읽은 것이라 틀릴 수 있어요. 그림과 견줘 보세요.'
function stepFacts(step) {
  const rows = [['detail', '작업 설명'], ...STEP_FIELDS].filter(([key]) => step[key])
  return `<dl class="facts">${rows.map(([key, label]) => `<dt>${label}</dt><dd>${esc(step[key])}${key === 'caution' && cautionDiffers(step)
    ? ` <span class="badge orange" title="${CAUTION_NOTE}">원문과 다름</span>` : ''}</dd>`).join('')}${LIVE && step.pictures?.length
    ? `<dt>원문 그림</dt><dd>${step.pictures.map((id) => pictureImage(reviewState.doc, id)).join(' ')}</dd>` : ''}</dl>`
}

// 원문과 다른 값 확정 칸 (내용 확인·직접 수정에서 같이 쓴다). list = 서버가 알려 준 [{ step, title, value, message }]
function confirmBox(list) {
  return `<div class="hold-box confirm-box" id="confirmBox" role="group" aria-labelledby="confirmTitle">
    <strong id="confirmTitle" tabindex="-1">${list.every((row) => row.kept) ? '고치지 않고 그대로 쓸까요?' : `원문과 다른 곳이 ${list.filter((row) => !row.kept).length}개 있어요`}</strong>
    <span class="small">원문을 다시 보고, 그래도 이 내용이 맞으면 사유를 적고 확정해 주세요. 아직 저장하지 않았어요.</span>
    ${list.map((row, i) => `<label class="small">${row.step}단계 ${esc(row.title)} · ${esc(row.value)}<br><span class="muted">${esc(row.message)}</span>
      <input class="choice-input" data-why="${i}" maxlength="500" placeholder="확정 사유 (필수) 예: 12쪽 개정 표 기준" /></label>`).join('')}
    <span class="muted small">사유와 확정한 사람, 일시는 확인 기록에 남아요.</span>
    <button class="btn" type="button" id="confirmOk" disabled>${list.every((row) => row.kept) ? '이대로 확정' : '원문과 다르지만 이대로 확정'}</button>
    <button class="link" type="button" id="confirmNo">다시 고치기</button></div>`
}
// onOk는 사유를 넣은 단계 목록을 받는다
function bindConfirm(list, steps, onOk, onNo) {
  const box = document.getElementById('confirmBox')
  if (!box) return
  const inputs = [...box.querySelectorAll('[data-why]')]
  const ok = document.getElementById('confirmOk')
  inputs.forEach((el) => (el.oninput = () => { ok.disabled = !inputs.every((x) => x.value.trim()) }))
  ok.onclick = () => {
    const next = steps.map((st) => ({ ...st, confirmed: { ...(st.confirmed || {}) } }))
    list.forEach((row, i) => { next[row.step - 1].confirmed[row.value] = inputs[i].value.trim() })
    ok.disabled = true
    onOk(next)
  }
  document.getElementById('confirmNo').onclick = onNo
}
const isMismatch = (err) => err.code === 'source_mismatch' && err.mismatches?.length

// 남은 항목을 모두 보류했을 때: 보류한 단계만 빼고 만들 수 있다. 수치 항목이 섞여 있으면 게시는 막힌다고 알린다.
function heldPanel(s) {
  const held = heldSteps(s.doc.outline)
  const approved = s.doc.status === 'approved'
  return `<div class="card held-panel"><strong>${approved ? '보류한 내용은 빼고 승인했어요' : '남은 항목을 모두 보류했어요'}</strong>
    <p class="small">보류한 항목이 있는 단계는 통째로 빼고 만들어요. 학습 화면에는 "아직 확인 중이라 뺀 내용 ${held.length}개"로 알려요: ${held.map(({ step, no }) => `${no}단계 ${esc(step.title)}`).join(', ')}</p>
    ${numericHeld(s.doc.outline) ? '<div class="notice orange small">보류한 항목에 수치가 있어요. 만들어서 미리보기까지는 할 수 있지만, 이 항목을 확인하기 전에는 게시할 수 없어요.</div>' : ''}
    ${s.approveError ? `<div class="error" role="alert">${esc(s.approveError)}</div>` : ''}
    ${makeNote(s.doc)}
    ${blockedNote(s.doc)}
    ${approveButton(s, '', '보류한 내용은 빼고 만들기', '보류한 내용은 빼고 승인하기')}
    <span class="muted small">보류를 풀려면 아래 목록에서 항목을 눌러 값을 확인해 주세요.</span></div>`
}
// 영상·퀴즈를 만드는 AI가 없으면 승인까지만 한다. 승인한 뒤에는 다시 승인하라고 하지 않는다
function approveButton({ doc, busy }, size, make, approve) {
  const ended = doc.status === 'approved' && !doc.can_make
  const label = busy ? (doc.can_make ? '만드는 중…' : '승인하는 중…') : ended ? '승인했어요' : doc.can_make ? make : approve
  return `<button class="btn primary ${size}" id="approve" ${busy || ended || isBlocked(doc) || !doc.outline.length ? 'disabled' : ''}>${label}</button>`
}
const makeNote = (doc) => (doc.can_make ? '' : `<div class="notice blue small">영상·퀴즈를 만드는 AI가 아직 연결되지 않았어요. ${doc.status === 'approved' ? '승인한 내용은 저장했고, 연결되면 여기서 이어서 만들 수 있어요.' : '지금은 승인까지 할 수 있어요.'}</div>`)
// ---- 매뉴얼 전체의 안내. 중요 경고와 일반 안내는 서버(doc_notes.py)가 나눠 준 그대로 보여 준다 ----
const importantLeft = (doc) => doc.notes?.important.length || 0
const NOTES_SHOWN = 3 // 나머지는 접어 둔다
const isBlocked = (doc) => importantLeft(doc) > 0 && doc.status !== 'approved'
// 쪽마다 똑같이 되풀이되는 머리글 표: 서버가 묶어 준 것만 표와 쪽을 모두 보여 주고 한 번에 확인한다
const repeatedTable = (doc, one, draft, pdf) => `<div class="small">아래 표가 ${one.pages.length}쪽에 똑같이 나와요. 다른 것은 쪽 번호뿐이에요.</div>
  <div class="highlight">${one.table.split('\n').map(esc).join('<br>')}</div>
  <details class="small"><summary>표가 나온 쪽 모두 보기 (${one.pages.length}쪽)</summary><p>${one.pages.map((page) => (pdf ? `<a class="link" href="${Api.pageImage(doc.id, page)}" target="_blank" rel="noopener" aria-label="원문 ${page}쪽 보기">${page}쪽</a>` : `${page}쪽`)).join(' ')}</p></details>
  <label class="check"><input type="checkbox" data-page="all" ${draft.pages.length ? 'checked' : ''} /> 작업이 없는 머리글 표인 것을 원문에서 봤어요</label>`
// 중요 경고: 하나씩 원문과 비교하고 적어야 풀린다. 적던 글과 표시는 s.notes에 둬서 화면을 다시 그려도 남는다
function warnedNote(s) {
  const { doc } = s, list = doc.notes?.important || []
  if (!list.length) return ''
  const pdf = /\.pdf$/i.test(doc.filename)
  const rows = list.map((one, i) => {
    const draft = s.notes[one.id] || { pages: [], reason: '' }
    return `<li class="hold-box" data-note="${i}" role="group" aria-label="중요 경고 ${i + 1}">
      <div><span class="badge orange">${esc(one.kind)}</span> <strong class="small">${esc(one.text)}</strong></div>
      <span class="small">${esc(one.why)}</span>
      ${one.tables.length ? repeatedTable(doc, one, draft, pdf) : one.pages.length ? `<div class="check-btns">${one.pages.map((page) => `<span><label class="check"><input type="checkbox" data-page="${page}" ${draft.pages.includes(page) ? 'checked' : ''} /> ${page}쪽을 봤어요</label>
        ${pdf ? `<a class="link small" href="${Api.pageImage(doc.id, page)}" target="_blank" rel="noopener" aria-label="원문 ${page}쪽 보기">보기 ↗</a>` : ''}</span>`).join('')}</div>` : ''}
      <label class="small">확인한 내용 (필수)<input class="choice-input" data-reason maxlength="500" value="${esc(draft.reason)}" placeholder="예: 결재 칸이라 작업이 없음, 빠진 값을 4단계에 넣음" /></label>
      ${s.noteError?.id === one.id ? `<div class="error" role="alert">${esc(s.noteError.text)}</div>` : ''}
      <button class="btn" type="button" data-confirm disabled>이 경고 확인</button></li>`
  })
  return `<section class="card" id="warned" aria-labelledby="warnedTitle"><h2 id="warnedTitle" tabindex="-1">확인하지 않은 중요 경고 ${list.length}개</h2>
    <p class="small">${doc.status === 'approved' ? '이미 승인한 내용은 그대로예요. 하지만 이 경고를 모두 확인하기 전에는 새로 게시할 수 없어요.' : '원문의 작업이나 값이 빠졌을 수 있어서, 모두 확인하기 전에는 승인하고 게시할 수 없어요.'}</p>
    <ol class="small"><li>쪽을 눌러 원문을 보고 작업 단계와 비교해 주세요.</li>
      <li>빠지거나 틀린 것이 있으면 먼저 <a class="link" href="#/edit">전체 내용 보기·수정</a>에서 고치고 저장해 주세요.</li>
      <li>본 쪽에 표시하고, 무엇을 확인했는지 적은 뒤 "이 경고 확인"을 눌러 주세요.</li></ol>
    <p class="muted small">고칠 것이 많으면 매뉴얼 변환에서 더 또렷한 PDF를 새로 올려 다시 분석할 수 있어요. 새 매뉴얼로 올라가고, 이 매뉴얼은 그대로 남아요.</p>
    ${list.length > NOTES_SHOWN ? `<ul class="check-list">${rows.slice(0, NOTES_SHOWN).join('')}</ul><details id="moreNotes" ${s.notesOpen ? 'open' : ''}><summary class="small">나머지 ${list.length - NOTES_SHOWN}개 보기</summary><ul class="check-list">${rows.slice(NOTES_SHOWN).join('')}</ul></details>` : `<ul class="check-list">${rows.join('')}</ul>`}
    <span class="muted small">확인한 사람, 일시, 적은 내용은 확인 기록에 남아요.</span></section>`
}
// 서버가 저장하고 보낸 매뉴얼로 바꾼다. 저장하거나 경고를 풀면 경고의 id가 모두 바뀌므로, 남은 경고의 글과 차례가 그대로면 적던 글과 표시를 새 id로 옮긴다. done은 방금 푼 경고
function takeDoc(s, doc, done) {
  const before = (s.doc.notes?.important || []).filter((one) => one !== done), now = doc.notes?.important || []
  const list = (notes) => JSON.stringify(notes.map((one) => [one.text, one.pages, one.tables]))
  s.notes = list(before) === list(now) ? Object.fromEntries(now.map((one, i) => [one.id, s.notes[before[i].id]]).filter(([, draft]) => draft)) : {}
  s.doc = doc
}
function bindWarned(s, redraw) {
  const more = document.getElementById('moreNotes')
  if (more) more.ontoggle = () => { s.notesOpen = more.open }
  document.querySelectorAll('[data-note]').forEach((box) => {
    const one = s.doc.notes.important[Number(box.dataset.note)], ok = box.querySelector('[data-confirm]')
    const reason = box.querySelector('[data-reason]'), pages = [...box.querySelectorAll('[data-page]')]
    const keep = () => {
      const checked = pages.filter((el) => el.checked), seen = one.tables.length ? (checked.length ? one.pages : []) : checked.map((el) => Number(el.dataset.page))
      s.notes[one.id] = { pages: seen, reason: reason.value }
      ok.disabled = !!s.busy || !reason.value.trim() || seen.length < pages.length
    }
    keep()
    reason.oninput = keep
    pages.forEach((el) => (el.onchange = keep))
    ok.onclick = async () => {
      const draft = s.notes[one.id]
      s.busy = true; s.noteError = null; s.saved = ''; redraw()
      try {
        takeDoc(s, await Api.confirmNote(s.doc.id, { revision: s.doc.revision, id: one.id, text: one.text, tables: one.tables, ...draft }), one)
        s.approveError = ''
        previewState.checkingFor = '' // 미리보기로 돌아가면 자동 점검을 다시 한다
        s.saved = importantLeft(s.doc) ? `중요 경고 하나를 확인했어요. ${importantLeft(s.doc)}개 남았어요.` : '중요 경고를 모두 확인했어요.'
      } catch (err) { s.noteError = { id: one.id, text: err.message } }
      s.busy = false
      redraw()
      if (location.hash === '#/review') document.getElementById('warnedTitle')?.focus({ preventScroll: true })
    }
  })
}
// 승인 단추 옆에 막힌 까닭과 할 일을 적는다
const blockedNote = (doc) => (importantLeft(doc) ? `<div class="notice orange small">확인하지 않은 중요 경고가 ${importantLeft(doc)}개 있어 ${doc.status === 'approved' ? '새로 게시할 수 없어요.' : '아직 승인할 수 없어요.'} 이 화면 위쪽의 중요 경고를 원문과 비교하고 하나씩 확인해 주세요.</div>` : '')
// 일반 안내는 승인을 막지 않는다. 한 줄에 하나씩이고, 여러 개면 접어 둔다
function missedNote(doc) {
  const lines = doc.notes ? doc.notes.general : (doc.error || '').split('\n').filter(Boolean) // 나눈 것이 없으면 모두 보여 준다
  if (!lines.length) return ''
  if (lines.length === 1) return `<div class="notice orange small">${esc(lines[0])}</div>`
  return `<details class="notice orange small missed"><summary>안내가 ${lines.length}개 있어요. 눌러서 보기</summary><ul>${lines.map((line) => `<li>${esc(line)}</li>`).join('')}</ul></details>`
}
const reviewLogLink = (doc) => `<a class="link small" href="${Api.reviewLog(doc.id)}" download>확인 기록 받기(CSV)</a>`

// "토크: 12 N·m", "토크 40"처럼 토크 값만 적힌 줄: [1] 이름 부분, [2] 값
const TORQUE_LINE = /^(토크[ \t]*[:：]?[ \t]*)(\d[\d.,~∼±\t -]*(?:[A-Za-z][A-Za-z·⋅∙.*/\t -]*)?(?:±[ \t]*[\d.]+[ \t]*%?)?)$/m
// ---- 확인할 문구가 가리키는 칸 찾기와 그 칸만 고치기 ----
const EDIT_FIELDS = [['title', '작업 제목'], ['detail', '작업 설명'], ...STEP_FIELDS]
const fieldName = (key) => (key === 'torque' ? '토크' : EDIT_FIELDS.find(([name]) => name === key)[1])
const torqueLine = (step) => (step.detail || '').match(TORQUE_LINE)
const fieldValue = (step, key) => String((key === 'torque' ? torqueLine(step)?.[2] : step[key]) || '').trim()
const isImageCheck = (issue) => /^(AI 검수: )?이미지에서 읽은 /.test(issue)
const isOrder = (issue) => /작업 순서|단계 번호/.test(issue)
function issueField(step, issue) {
  if (isImageCheck(issue)) return step.detail ? 'detail' : 'caution' // 값 하나가 아니라 읽은 글 전체를 견준다
  // "토크 렌치로 조인다"처럼 값이 아닌 글은 고르지 않는다. 값만 적힌 줄이어야 한다
  if (/토크(?!\s*(렌치|게이지|드라이버))/.test(issue) && torqueLine(step)) return 'torque'
  if (/(단계|작업) 제목/.test(issue)) return 'title'
  const filled = STEP_FIELDS.filter(([key]) => fieldValue(step, key))
  const named = STEP_FIELDS.find(([, label]) => issue.replace(/^주의 항목/, '주의사항 항목').startsWith(`${label} 항목`))
  if (named) return named[0]
  // '전용 공구'처럼 따옴표로 짚은 말이 들어 있는 칸
  for (const [, word] of issue.matchAll(/['‘"“]([^'’"”]+)['’"”]/g)) {
    const found = filled.find(([key]) => plainText(step[key]).includes(plainText(word)))
    if (found) return found[0]
    if (plainText(step.detail).includes(plainText(word))) return 'detail'
  }
  if (/주기/.test(issue) && step.condition) return 'condition'
  const said = filled.find(([, label]) => issue.includes(label))
  if (said) return said[0]
  return !issue.startsWith('AI 검수: ') && step.spec ? 'spec' : step.detail ? 'detail' : 'caution' // 주의사항만 있는 단계는 주의사항을 확인한다
}
// 글 안에서 값이 홀로 쓰인 자리. M80 안의 M8이나 12.5 안의 2.5는 다른 값이다
const wordAt = (word) => new RegExp(`(?<![A-Za-z0-9])(?<!\\d[.,])${word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![A-Za-z0-9]|[.,]\\d)`, 'g')
// 고른 칸만 바꾼다. 작업 설명에도 같은 값이 한 번만 적혀 있으면 함께 바꾼다. 두 곳이 서로 다르면 교육에 옛 값이 나온다
function changeField(step, key, value) {
  if (key === 'torque') return { ...step, detail: step.detail.replace(TORQUE_LINE, (_, label) => label + value) }
  const next = { ...step, [key]: value }
  const old = fieldValue(step, key)
  if (['title', 'detail'].includes(key) || !old || !value) return next
  const line = new RegExp(`^([ \\t]*${key === 'caution' ? '주의(?:사항)?' : fieldName(key)}[ \\t]*[:：|][ \\t]*)(.*)$`, 'gm')
  let found = false
  next.detail = step.detail.replace(line, (all, label, text) => (text.trim() === old ? (found = true, label + value) : all))
  if (!found && step.detail.match(wordAt(old))?.length === 1) next.detail = step.detail.replace(wordAt(old), () => value)
  return next
}
// 제목과 주의사항은 이미지에서 잘못 읽은 것만 고친다(서버의 reviews.py와 같은 규칙)
const isLocked = (key) => ['title', 'caution'].includes(key)
const canFix = (step, key) => !isLocked(key) || step.from_image
const fixField = (step, key) => (canFix(step, key) ? key : 'detail')
const fixName = (key) => fieldName(key) + (isLocked(key) ? ' (판독 고치기)' : '')
const titleLeft = (step) => (step.from_image ? '필요하면 "이 단계 전체 고치기"의 "판독 고치기"에서 함께 고쳐 주세요.' : '원문에서 가져온 제목이라 고칠 수 없어요.')
// 고치면 무엇이 바뀌는지, 옛 값이 어디에 남는지
function changePreview(step, key, value) {
  const next = changeField(step, key, value)
  const old = fieldValue(step, key)
  const changed = [...(key === 'torque' ? [['torque', '토크']] : []), ...EDIT_FIELDS.filter(([name]) => !(key === 'torque' && name === 'detail'))]
    .filter(([name]) => fieldValue(step, name) !== fieldValue(next, name)).sort(([a], [b]) => (b === key) - (a === key))
  if (!changed.length) return '<p class="muted small">아직 바뀐 것이 없어요. 그대로 쓰려면 위의 버튼을 눌러 주세요.</p>'
  // 긴 글은 바뀐 줄만 보여 준다
  const rest = (from, to) => { const kept = to.split('\n'); return from.split('\n').filter((line) => !kept.includes(line)).join('\n') }
  const rows = changed.map(([name, label]) => {
    const before = fieldValue(step, name), after = fieldValue(next, name)
    return `<dt>${label}</dt><dd><del>${esc(rest(before, after)) || (before ? '' : '(비어 있음)')}</del><ins>${esc(rest(after, before)) || (after ? '' : '(비어 있음)')}</ins></dd>`
  })
  const notes = []
  if (key === 'detail') {
    const gone = STEP_FIELDS.filter(([name]) => step[name] && step.detail.includes(step[name]) && !next.detail.includes(step[name]))
    if (gone.length) notes.push(`${gone.map(([name, label]) => `${label}(${esc(step[name])})`).join(', ')} 내용이 작업 설명에서 빠져요. 그 칸만 바꾸려면 "바꿀 칸"에서 골라 주세요.`)
    else if (value.length * 2 < old.length) notes.push('작업 설명이 절반보다 짧아져요. 빠진 내용이 없는지 확인해 주세요.')
    const stale = [...new Set(old.match(/\d+(?:\.\d+)?/g))].filter((word) => !wordAt(word).test(value) && wordAt(word).test(step.title))
    if (stale.length) notes.push(`작업 제목에는 "${stale.join(', ')}"이(가) 그대로 남아요. ${titleLeft(step)}`)
  } else if (key !== 'title' && key !== 'torque' && old) {
    const left = [['title', '작업 제목'], ['detail', '작업 설명']].filter(([name]) => wordAt(old).test(next[name])).map(([, label]) => label)
    if (left.length) notes.push(`${left.join('과 ')}에는 "${esc(old)}"이(가) 그대로 남아요. ${left.includes('작업 제목') ? titleLeft(step) : '필요하면 "이 단계 전체 고치기"에서 함께 고쳐 주세요.'}`)
  }
  return `<strong class="small">이렇게 바뀌어요</strong><dl class="facts change">${rows.join('')}</dl>${notes.map((note) => `<p class="notice orange small">${note}</p>`).join('')}`
}

// 지금 보여 줄 항목 목록 (가짜 데이터 또는 서버 단계에서 만든 목록)
// candidates = [보일 글, 설명, 단계에 할 일, 그대로 두는 사유]. 사유가 없으면 서버가 관리자에게 사유를 받는다
function reviewItems() {
  const doc = reviewState.doc
  if (!LIVE) return REVIEW_ITEMS
  if (!doc) return []
  const list = []
  doc.outline.forEach((step, stepIndex) => {
    step.issues.forEach((issue) => {
      const automatic = issue.startsWith('AI 검수: ')
      const page = (step.locator.match(/(\d+)쪽/) || [])[1]
      const order = !automatic && isOrder(issue)
      const field = order ? '' : issueField(step, issue)
      const candidates = order ? [['순서가 맞아요', '원문과 같은 순서', (st) => { st.ordered = true }, '원문과 비교해 작업 순서가 맞는 것을 확인함']]
        : field === 'title' ? [[step.title, '제목이 맞아요', null, '원문과 비교해 작업 제목이 맞는 것을 확인함']]
        : isImageCheck(issue) ? [[fieldValue(step, field), '위의 모든 칸이 원문 그림과 같아요', null, '원문 그림과 비교해 같은 것을 확인함']]
        : [[fieldValue(step, field), `지금 ${fieldName(field)} 그대로`]]
      // 앞 번호나 띄어쓰기만 다르면 같은 글이라 고를 것이 없다
      const bare = (text) => plainText(String(text).replace(/^\s*\d+[.)]\s*/, ''))
      if (field === 'detail' && bare(step.quote) !== bare(step.detail) && step.quote.length <= 1600) candidates.push([step.quote, '원문 문장으로 바꾸기', (st) => { st.detail = step.quote }])
      list.push({
        type: issueType(issue), title: `${stepIndex + 1}단계 · ${step.title}`, page, locator: step.locator,
        diff: issue, problem: issue, source: step.quote, candidates, stepIndex, issue, field, order, automatic,
        held: (step.holds || {})[issue] || '', image: step.image || '',
      })
    })
  })
  return list
}
// 순서를 볼 때는 앞뒤 단계를 함께 보여 준다
function orderAround(outline, index) {
  const row = (i, name) => (outline[i] ? `<li${i === index ? ' class="now"' : ''}><span class="muted small">${name}</span> ${i + 1}. ${esc(outline[i].title)}</li>` : '')
  return `<ul class="order-around">${row(index - 1, '앞')}${row(index, '지금')}${row(index + 1, '다음')}</ul>`
}
// 바꿀 칸을 고르고 고치는 곳. 지금 값을 채워 두고, 무엇이 바뀌는지 바로 보여 준다
function changeBox(s, item, step) {
  const keys = [...(torqueLine(step) ? [['torque', '토크']] : []), ...EDIT_FIELDS.filter(([key]) => canFix(step, key))]
  return `<div class="hold-box change-box">
    <label class="small">바꿀 칸<select id="field">${keys.map(([key, label]) => `<option value="${key}" ${key === s.field ? 'selected' : ''}>${isLocked(key) ? fixName(key) : label}</option>`).join('')}</select></label>
    <p class="muted small">${step.from_image ? '제목과 주의사항은 이미지에서 잘못 읽었을 때만 고쳐 주세요. 고치기 전과 후가 확인 기록에 남아요.' : '제목과 주의사항은 원문 글자를 그대로 가져온 것이라 고칠 수 없어요.'}</p>
    <label class="small">새 내용<textarea id="typed" maxlength="${s.field === 'title' ? 180 : s.field === 'detail' ? 1600 : 4000}" ${s.field === 'detail' ? '' : 'class="short"'}>${esc(s.typed)}</textarea></label>
    <div id="change" aria-live="polite">${changePreview(step, s.field, s.typed.trim())}</div></div>`
}
const canChange = (step, s) => s.typed.trim() !== fieldValue(step, s.field) && (s.typed.trim() || !['title', 'detail', 'torque'].includes(s.field))

// ---- 한꺼번에 확인하기 ----
const BULK = {
  order: { name: '작업 순서', ask: '위에서부터 읽으면서, 앞뒤 순서가 원문과 맞는 단계를 골라 주세요.', reason: '목록에서 함께 확인: 작업 순서가 원문과 맞음' },
  title: { name: '작업 제목', ask: '제목이 원문과 맞는 단계를 골라 주세요. 원문과 다르면 고르지 말고, 닫은 뒤 그 항목에서 보류해 주세요.', reason: '목록에서 함께 확인: 작업 제목이 원문과 맞음' },
}
const bulkIssues = (step, kind) => (step.together || []).filter((issue) => (isOrder(issue) ? 'order' : 'title') === kind)
function bulkAsk(doc) {
  const kinds = Object.keys(BULK).map((kind) => [kind, doc.outline.filter((step) => bulkIssues(step, kind).length).length]).filter(([, count]) => count > 1)
  if (!kinds.length) return ''
  return `<div class="notice blue small bulk-ask"><span>비슷한 확인은 목록으로 보면서 한꺼번에 할 수 있어요.</span>
    ${kinds.map(([kind, count]) => `<button class="btn" type="button" data-bulk="${kind}">${BULK[kind].name} ${count}개 단계 보기</button>`).join('')}</div>`
}
function bulkPanel(s) {
  const { name, ask } = BULK[s.bulk]
  const waiting = (step) => step.issues.some((issue) => !step.holds?.[issue] && (s.bulk === 'order' ? isOrder(issue) : /단계 제목/.test(issue)))
  // 순서는 앞뒤를 알아야 하므로 모든 단계를 차례대로 보여 준다
  const rows = s.doc.outline.map((step, i) => ({ step, i, can: bulkIssues(step, s.bulk).length > 0 })).filter(({ step, can }) => s.bulk === 'order' || can || waiting(step))
  const alone = rows.filter(({ step, can }) => !can && waiting(step)).length
  const pdf = /\.pdf$/i.test(s.doc.filename)
  return `<section class="card bulk" aria-labelledby="bulkTitle">
    <h2 id="bulkTitle" tabindex="-1">${name} 한꺼번에 확인하기</h2>
    <p>${ask}</p>
    ${alone ? `<p class="notice orange small">${alone}개 단계는 토크 같은 수치가 있거나 원문과 다른 곳이 있어서 여기서 고를 수 없어요. 하나씩 확인해 주세요.</p>` : ''}
    <label class="check bulk-all"><input type="checkbox" id="bulkAll" /> 고를 수 있는 단계 모두 고르기</label>
    <ol class="bulk-list">${rows.map(({ step, i, can }) => {
      const page = (step.locator.match(/(\d+)쪽/) || [])[1]
      return `<li class="${can ? '' : 'off'}"><label class="check"><input type="checkbox" data-step="${i}" ${can ? '' : 'disabled'} />
        <span><b>${i + 1}. ${esc(step.title)}</b>${can ? '' : ` <span class="badge ${waiting(step) ? 'orange' : 'gray'}">${waiting(step) ? '하나씩 확인' : '확인할 것 없음'}</span>`}
        <span class="muted small bulk-quote">원문: ${esc(step.quote.length > 240 ? `${step.quote.slice(0, 240)}…` : step.quote)}</span></span></label>
        ${page && pdf ? `<a class="link small" href="${Api.pageImage(s.doc.id, page)}" target="_blank" rel="noopener" aria-label="${i + 1}단계 원문 ${page}쪽 보기">${page}쪽 ↗</a>` : ''}</li>`
    }).join('')}</ol>
    ${s.error ? `<div class="error" role="alert">${esc(s.error)}</div>` : ''}
    <div class="bottom-btns"><button class="btn big" type="button" id="bulkClose">닫기</button>
      <button class="btn primary big" type="button" id="bulkOk" disabled>고른 단계 확인하기</button></div></section>`
}
function bindBulk(s) {
  document.querySelectorAll('[data-bulk]').forEach((el) => {
    el.onclick = () => { s.bulk = el.dataset.bulk; s.error = ''; s.saved = ''; render(); document.getElementById('bulkTitle').focus() }
  })
  const ok = document.getElementById('bulkOk')
  if (!ok) return
  const boxes = [...document.querySelectorAll('.bulk-list input:not(:disabled)')], all = document.getElementById('bulkAll')
  const count = () => {
    const picked = boxes.filter((box) => box.checked).length
    ok.disabled = !picked
    ok.textContent = picked ? `고른 ${picked}개 단계 확인하기` : '고른 단계 확인하기'
    all.checked = picked === boxes.length
    all.indeterminate = picked > 0 && picked < boxes.length
  }
  boxes.forEach((box) => (box.onchange = count))
  all.onchange = () => { boxes.forEach((box) => { box.checked = all.checked }); count() }
  document.getElementById('bulkClose').onclick = () => { s.bulk = ''; s.error = ''; render() }
  ok.onclick = async () => {
    const picked = boxes.filter((box) => box.checked).map((box) => Number(box.dataset.step)), { name, reason } = BULK[s.bulk]
    const steps = s.doc.outline.map((step, i) => {
      if (!picked.includes(i)) return step
      const issues = bulkIssues(step, s.bulk)
      return { ...step, ordered: step.ordered || s.bulk === 'order', issues: step.issues.filter((issue) => !issues.includes(issue)),
        confirmed: { ...(step.confirmed || {}), ...Object.fromEntries(issues.map((issue) => [issue, reason])) } }
    })
    ok.disabled = true
    ok.textContent = '저장하는 중…'
    try {
      takeDoc(s, await Api.review(s.doc.id, steps, s.doc.revision, false, false, true))
      Object.assign(s, { bulk: '', index: 0, choice: null, holding: false, mismatch: null, error: '', saved: `${name} ${picked.length}개 단계를 확인했어요.` })
      if (location.hash === '#/review') render()
    } catch (err) {
      // 고른 표시가 사라지지 않게 목록은 그대로 두고 알린다
      count()
      s.error = ''
      let box = document.querySelector('.bulk .error')
      if (!box) ok.closest('.bottom-btns')?.before(box = Object.assign(document.createElement('div'), { className: 'error' }))
      box.setAttribute('role', 'alert')
      box.textContent = friendlyError(err.message)
    }
  }
}

Pages['/review'] = {
  title: '내용 확인',
  render() {
    const s = reviewState
    if (LIVE && !s.doc) return loadingReview()
    const ITEMS = reviewItems()
    if (!ITEMS.length) return emptyReview()
    if (s.index >= ITEMS.length) s.index = 0
    // 서버에 저장된 보류(holds)는 다시 열어도 보류로 보인다
    if (LIVE) s.hold = ITEMS.map((r, i) => (r.held ? i : -1)).filter((i) => i >= 0)
    const item = ITEMS[s.index]
    const hasPage = LIVE && item.page && /\.pdf$/i.test(s.doc.filename)
    // AI 검수가 다른 쪽과 견주었으면 그 쪽도 열어 볼 수 있게 한다
    const compared = hasPage && item.automatic ? [...new Set([...item.problem.matchAll(/PDF ([1-9]\d*)쪽/g)].map(([, page]) => page))]
      .filter((page) => page !== item.page && s.doc.sections.some((section) => section.locator.startsWith(`PDF ${page}쪽`))) : []
    const left = ITEMS.length - s.done.length - s.hold.length
    const finished = !LIVE && left <= 0 // 예시 화면에서 다 확인했다
    // 쪽 그림을 만들 수 없는 원문(TXT 등)은 이 단계에 연결한 사진을 대신 보여 준다
    const picture = !LIVE ? ph('작업 그림', 'tall')
      : item.image ? `<div class="source-view"><img class="page-image" src="${Api.photo(s.doc.id, item.image)}" alt="${esc(item.title)} 작업 사진" /></div>`
      : '<p class="muted small">이 원문에는 쪽 그림이 없어요. PDF로 올리거나 "전체 내용 보기·수정"에서 이 단계에 사진을 연결하면 여기에 보여요.</p>'
    const cur = item.type
    const group = (g) => {
      const items = ITEMS.map((r, i) => [r, i]).filter(([r]) => r.type === g.type)
      const open = g.type === cur || s.open.includes(g.type)
      return `
        <li class="group">
          <button class="group-head ${open ? 'open' : ''}" data-g="${g.type}">
            <span class="badge ${g.tone}">${g.type}</span><span class="muted small">${g.hint}</span>
            <span class="grow"></span><b>${items.length}</b><span class="chev">${open ? '▴' : '▾'}</span>
          </button>
          ${open ? `<ul class="review-list">${items.map(([r, i]) => `
            <li><button class="item ${i === s.index ? 'sel' : ''} ${s.done.includes(i) ? 'checked' : ''}" data-i="${i}">
              <div>${s.done.includes(i) ? '✓ ' : s.hold.includes(i) ? '보류 · ' : ''}${esc(r.title)}</div>
              <div class="diff">${esc(r.diff)}</div>
            </button></li>`).join('')}</ul>` : ''}
        </li>`
    }
    return `
      ${header()}
      <main class="page">
        ${steps(1)}
        <div class="title-row">
          <div>
            <h1>내용 확인</h1>
            <p class="sub">확인이 필요한 항목만 골라 보여 드려요. 원문과 비교해 맞는 값을 눌러 주세요.</p>
          </div>
          <div class="title-side"><strong id="left">남은 항목 ${left}개</strong><a href="#/edit" class="btn" id="all">전체 내용 보기·수정</a>${LIVE ? reviewLogLink(s.doc) : ''}</div>
        </div>
        ${LIVE ? warnedNote(s) + missedNote(s.doc) : ''}
        ${LIVE && left <= 0 ? heldPanel(s) : ''}
        ${s.saved ? `<div class="notice green small" role="status">${esc(s.saved)}</div>` : ''}
        ${LIVE ? (s.bulk ? bulkPanel(s) : bulkAsk(s.doc)) : ''}
        ${s.bulk ? '' : `<div class="review">
          <ul class="groups">${REVIEW_GROUPS.map(group).join('')}</ul>
          <section class="card source">
            <div class="source-head">
              <strong class="small">${LIVE ? `원문 ${esc(item.locator)}` : `원문 ${item.page}쪽`}</strong>
              ${hasPage ? `<a class="link small" href="${Api.pageImage(s.doc.id, item.page)}" target="_blank" rel="noopener">원문 크게 보기 ↗</a>` : ''}
              ${compared.map((page) => `<a class="link small" href="${Api.pageImage(s.doc.id, page)}" target="_blank" rel="noopener">비교한 원문 ${page}쪽 ↗</a>`).join('')}
            </div>
            ${hasPage
              ? `<div class="source-view"><img class="page-image" src="${Api.pageImage(s.doc.id, item.page)}" alt="원문 ${item.page}쪽" /></div>
                 ${fromImage(item.locator) ? `<p class="muted small">${IMAGE_NOTE}</p>` : ''}
                 <div class="highlight">${esc(item.source)}</div>`
              : `<div class="paper">
              <div class="line w60"></div><div class="line"></div><div class="line w80"></div>
              ${picture}
              <div class="highlight">${esc(item.source)}</div>
              <div class="line w70"></div>
            </div>`}
          </section>
          <section class="card side">
            <h2>${esc(item.title)}</h2>
            <div class="notice orange">${LIVE ? esc(item.problem) : `${item.problem}<br><b>${item.diff}</b>`}</div>
            ${item.held ? `<div class="notice blue small">보류 중 · 사유: ${esc(item.held)}</div>` : ''}
            ${LIVE ? `${fromImage(item.locator) ? `<div>${imageBadge(item)}</div>` : ''}${stepFacts(s.doc.outline[item.stepIndex])}<a class="link small" href="#/edit" id="editStep">이 단계 전체 고치기</a>` : ''}
            ${s.error ? `<div class="error" role="alert">${esc(s.error)}</div>` : ''}
            ${item.order ? orderAround(s.doc.outline, item.stepIndex) : ''}
            <strong class="small">${item.order ? '원문과 비교해 순서를 확인해 주세요' : LIVE ? '원문과 비교한 뒤 그대로 두거나 고쳐 주세요' : '교육에 쓸 값을 눌러 주세요'}</strong>
            ${item.candidates.map(([v, from], i) => `
              <button class="choice ${s.choice === (LIVE ? String(i) : v) ? 'sel' : ''}" data-v="${LIVE ? i : esc(v)}">
                <span class="choice-value">${esc(v) || '(비어 있음)'}</span><span class="muted small">${from}</span>
              </button>`).join('')}
            ${!LIVE ? '<input class="choice-input" id="typed" placeholder="직접 입력" />' : item.order ? '<span class="muted small">순서가 다르면 보류해 주세요. 보류한 단계는 교육에서 빼고 만들 수 있어요.</span>'
              : `<button class="choice ${s.choice === 'change' ? 'sel' : ''}" data-v="change" aria-expanded="${s.choice === 'change'}"><span class="choice-value">고쳐 쓰기</span><span class="muted small">${fixName(fixField(s.doc.outline[item.stepIndex], item.field))} 칸</span></button>
                ${s.choice === 'change' ? changeBox(s, item, s.doc.outline[item.stepIndex]) : ''}`}
            ${s.mismatch ? confirmBox(s.mismatch.list) : ''}
            <button class="link" id="hold">지금 정할 수 없어요 (보류)</button>
            ${s.holding ? `<div class="hold-box"><input class="choice-input" id="holdWhy" placeholder="보류 사유 (필수) 예: 현장 담당자 확인 필요" />
              ${NUMERIC_ITEM.test(`${item.title} ${item.diff}`) ? '<div class="notice orange small">수치 항목이에요. 보류로 남기면 미리보기 자동 점검을 통과하지 못해 게시할 수 없어요.</div>' : '<div class="muted small">보류한 항목이 있는 단계는 교육영상에 넣지 않고, 학습 화면에 "아직 확인 중이라 뺀 내용"으로 알려요.</div>'}
              <button class="btn" id="holdOk" disabled>보류하기</button></div>` : ''}
            <div class="grow"></div>
            <button class="btn primary big" id="next" ${(finished || (s.choice === 'change' ? canChange(s.doc.outline[item.stepIndex], s) : s.choice !== null)) && !s.busy ? '' : 'disabled'}>${finished ? '미리보기로' : s.busy ? '저장하는 중…' : item.automatic ? '확인하고 저장' : '확인하고 다음 항목'}</button>
          </section>
        </div>`}
      </main>`
  },
  mount() {
    bindLogout()
    const s = reviewState
    // 다시 그려도 화면 스크롤과 왼쪽 목록, 오른쪽 칸(같은 항목일 때) 스크롤 위치를 그대로 둔다 (항목을 눌러도 맨 위로 튀지 않게)
    const sideItem = () => document.querySelector('.review .side h2')?.textContent + document.querySelector('.review .side .notice')?.textContent
    const rerender = () => {
      if (location.hash !== '#/review') return // 저장하는 사이에 다른 화면으로 갔다
      const y = window.scrollY
      const list = document.querySelector('.review .groups')
      s.listScroll = list ? list.scrollTop : s.listScroll
      const shown = sideItem(), sideScroll = document.querySelector('.review .side')?.scrollTop
      render()
      window.scrollTo(0, y)
      if (sideScroll && shown === sideItem()) document.querySelector('.review .side').scrollTop = sideScroll
      if (s.error) document.querySelector('.review .side .error')?.scrollIntoView({ block: 'nearest' })
    }
    // 휴대폰처럼 한 줄로 쌓인 화면에서는 고른 항목의 원문이 바로 보이게 내려 준다
    const showItem = () => {
      if (location.hash === '#/review' && window.innerWidth < 1200) document.querySelector('.review .source')?.scrollIntoView()
    }
    const groups = document.querySelector('.review .groups')
    if (groups) {
      groups.scrollTop = s.listScroll || 0
      groups.onscroll = () => { s.listScroll = groups.scrollTop }
    }
    if (LIVE) {
      editState.from = 'review' // 전체 내용을 고친 뒤 여기로 돌아온다
      // 처음 들어오면 매뉴얼을 불러온다
      if (!Store.job || !Store.job.id) return go('/home')
      if (!s.doc || s.doc.id !== Store.job.id) {
        Object.assign(s, freshReview())
        Api.manual(Store.job.id).then((doc) => { s.doc = doc; rerender() })
          .catch((err) => { s.doc = null; showReviewError(err) })
        return
      }
      bindApprove()
      bindWarned(s, rerender)
      if (!reviewItems().length) return
      bindBulk(s)
      if (s.bulk) return
    }
    const ITEMS = reviewItems()
    const nextItem = () => {
      s.choice = null; s.holding = false; s.mismatch = null
      const remain = ITEMS.findIndex((_, i) => !s.done.includes(i) && !s.hold.includes(i))
      if (remain === -1) {
        // 다 확인하면 미리보기로. 확인한 표시는 남겨서, 돌아와도 같은 항목이 다시 나오지 않는다
        s.index = 0
        go('/preview')
      } else {
        s.index = remain
        rerender()
      }
    }

    document.querySelectorAll('.group-head').forEach((el) => {
      el.onclick = () => {
        const g = el.dataset.g
        s.open = s.open.includes(g) ? s.open.filter((x) => x !== g) : [...s.open, g]
        rerender()
      }
    })
    document.querySelectorAll('.item').forEach((el) => {
      el.onclick = () => {
        const i = Number(el.dataset.i)
        if (!s.done.includes(i)) { s.index = i; s.choice = null; s.holding = false; s.mismatch = null; s.error = ''; s.saved = ''; rerender(); showItem() }
      }
    })
    document.querySelectorAll('.choice').forEach((el) => {
      el.onclick = () => {
        s.choice = el.dataset.v; s.mismatch = null
        if (LIVE && s.choice === 'change') {
          const { stepIndex, issue, field: asked } = ITEMS[s.index], step = s.doc.outline[stepIndex]
          const now = `${s.doc.id}|${s.doc.revision}|${stepIndex}|${issue}`
          // 같은 항목에서 다시 누르면 적던 글을 그대로 둔다. 글자 단계의 제목과 주의사항은 고칠 수 없어 작업 설명을 연다
          if (s.typedFor !== now) { const field = fixField(step, asked); Object.assign(s, { typedFor: now, field, typed: fieldValue(step, field) }) }
        }
        rerender()
        if (LIVE && s.choice === 'change') document.getElementById('typed').focus()
      }
    })
    const typed = document.getElementById('typed')
    if (LIVE && typed) {
      const step = s.doc.outline[ITEMS[s.index].stepIndex]
      typed.oninput = () => {
        s.typed = typed.value
        if (s.mismatch) { s.mismatch = null; document.getElementById('confirmBox')?.remove() } // 값을 바꾸면 다시 확인한다
        document.getElementById('change').innerHTML = changePreview(step, s.field, s.typed.trim())
        document.getElementById('next').disabled = !canChange(step, s)
      }
      document.getElementById('field').onchange = (e) => { s.field = e.target.value; s.typed = fieldValue(step, s.field); s.mismatch = null; rerender(); document.getElementById('field').focus() }
    } else if (typed) typed.oninput = (e) => {
      s.choice = e.target.value || null
      document.getElementById('next').disabled = s.choice === null
      document.querySelectorAll('.choice').forEach((c) => c.classList.remove('sel'))
    }
    if (LIVE) document.getElementById('editStep').onclick = () => { editState.step = ITEMS[s.index].stepIndex + 1 }
    document.getElementById('all').onclick = () => { editState.tab = 'text'; editState.sel = 0 }
    // 보류: 사유를 적어야 보류할 수 있다. 수치 항목은 보류하면 게시가 막힌다고 함께 알린다.
    document.getElementById('hold').onclick = () => { s.holding = !s.holding; s.mismatch = null; rerender() }
    const why = document.getElementById('holdWhy')
    if (why) why.oninput = () => { document.getElementById('holdOk').disabled = !why.value.trim() }
    const hok = document.getElementById('holdOk')
    if (hok) hok.onclick = async () => {
      if (!LIVE) { s.hold.push(s.index); nextItem(); return }
      // 서버에 보류 사유를 저장한다(단계의 holds).
      const item = ITEMS[s.index]
      const steps = s.doc.outline.map((st) => ({ ...st, holds: { ...(st.holds || {}) } }))
      steps[item.stepIndex].holds[item.issue] = why.value.trim().slice(0, 500)
      s.busy = true; s.error = ''; rerender()
      try {
        takeDoc(s, await Api.review(s.doc.id, steps, s.doc.revision))
        s.busy = false; s.holding = false
        const next = reviewItems().findIndex((r) => !r.held)
        if (next !== -1) s.index = next // 모두 보류했으면 위에 "보류한 내용은 빼고 만들기"가 보인다
      } catch (err) { s.busy = false; s.error = friendlyError(err.message) }
      rerender()
    }
    document.getElementById('next').onclick = async () => {
      if (!LIVE) { if (!s.done.includes(s.index) && !s.hold.includes(s.index)) s.done.push(s.index); nextItem(); return }
      // 고른 값을 단계에 넣고, 이 확인 문구를 지운 뒤 저장
      const item = ITEMS[s.index]
      const steps = s.doc.outline.map((st) => ({ ...st, issues: [...st.issues] }))
      let step = steps[item.stepIndex]
      if (s.choice === 'change') step = steps[item.stepIndex] = { ...changeField(step, s.field, s.typed.trim()), fix_reading: isLocked(s.field) }
      else {
        const [, , apply, reason] = item.candidates[Number(s.choice)]
        if (apply) apply(step)
        if (reason) step.confirmed = { ...(step.confirmed || {}), [item.issue]: reason } // 누른 버튼이 곧 사유다
      }
      const keepHold = step.fix_reading && item.held // 제목이나 주의사항을 고쳐도 보류는 남는다
      if (!keepHold) step.issues = step.issues.filter((t) => t !== item.issue)
      if (!keepHold && step.holds && step.holds[item.issue] !== undefined) { step.holds = { ...step.holds }; delete step.holds[item.issue] }
      saveValue(steps, item)
    }
    async function saveValue(steps, item) {
      const short = (text) => (text.length > 40 ? `${text.slice(0, 40)}…` : text) || '(비어 있음)'
      const no = `${item.stepIndex + 1}단계`
      const saved = s.choice === 'change' ? `${no} ${fieldName(s.field)} 칸을 바꿨어요: ${short(fieldValue(s.doc.outline[item.stepIndex], s.field))} → ${short(s.typed.trim())}${item.held && isLocked(s.field) ? ' 보류는 그대로 남아 있어요.' : ''}` : `${no}를 확인했어요.`
      s.saved = ''
      s.busy = true; s.error = ''; s.approveError = ''; rerender()
      try {
        takeDoc(s, await Api.review(s.doc.id, steps, s.doc.revision))
        // 서버가 다시 계산해 같은 문구를 붙이면 그대로 남는다 → 안내
        const back = s.doc.outline[item.stepIndex]?.issues.includes(item.issue) && !(item.held && steps[item.stepIndex].fix_reading)
        // 확인한 항목은 목록에서 빠지므로 같은 자리가 다음 항목이다. 보류한 것은 건너뛴다
        const open = reviewItems().map((r, i) => (r.held ? -1 : i)).filter((i) => i >= 0)
        Object.assign(s, { done: [], choice: null, index: open.find((i) => i >= s.index) ?? open[0] ?? 0, busy: false, mismatch: null, saved: back ? '' : saved,
          error: back ? '서버 점검에서 같은 문제가 다시 나왔어요. 원문과 맞는 값인지 다시 확인해 주세요.' : '' })
      } catch (err) {
        s.busy = false
        s.mismatch = isMismatch(err) ? { list: err.mismatches, steps, item } : null
        s.error = s.mismatch ? '' : friendlyError(err.message)
      }
      rerender()
      if (s.mismatch) document.getElementById('confirmTitle')?.focus()
      else if (s.saved) showItem()
    }
    if (s.mismatch?.item) bindConfirm(s.mismatch.list, s.mismatch.steps,
      (steps) => saveValue(steps, s.mismatch.item), () => { s.mismatch = null; rerender() })
  },
}

// 서버 오류 문구의 영어 항목 이름을 우리말로 (예: "spec 항목에 원문 근거가 없습니다" → "규격 칸에…")
function friendlyError(message) {
  const names = { spec: '규격', part: '부품', tool: '공구', condition: '적용 조건', direction: '방향', caution: '주의사항' }
  return String(message).replace(/\b(spec|part|tool|condition|direction|caution) 항목/g, (_, k) => `${names[k]} 칸`)
}
// ---- 서버 연결용 보조 화면 ----
function loadingReview() {
  return `${header()}<main class="page">${steps(1)}<h1>내용 확인</h1><p class="sub" id="reviewMsg">매뉴얼을 불러오는 중…</p></main>`
}

function showReviewError(err) {
  const el = document.getElementById('reviewMsg')
  if (el) el.innerHTML = `<span class="error">${esc(err.message)}</span> <a href="#/home" class="link">매뉴얼 변환으로</a>`
}

// 확인할 항목이 없을 때: 승인하고 교육 자료 만들기
function emptyReview() {
  const s = reviewState
  const doc = s.doc
  return `
    ${header()}
    <main class="page narrow">
      ${steps(1)}
      <h1>내용 확인</h1>
      <p class="sub">${esc(doc.process)} · ${esc(doc.version)} · 작업 단계 ${doc.outline.length}개</p>
      ${warnedNote(s)}
      ${missedNote(doc)}
      <div class="notice green">${doc.status === 'approved' ? '<b>내용 확인을 마치고 승인했어요.</b> 내용을 고치면 다시 승인해야 해요.'
        : `원문과 작업 단계를 비교한 뒤 승인해 주세요.${doc.can_make ? ' 승인하면 교육영상과 퀴즈를 만들기 시작해요.' : ''}`}</div>
      ${makeNote(doc)}
      <ol class="preview-list">${doc.outline.map((st) => `<li><strong>${esc(st.title)}</strong> <span class="muted small">${esc(st.locator)}</span> ${imageBadge(st)}${stepFacts(st)}<p class="muted small">원문: ${esc(st.quote)}</p></li>`).join('')}</ol>
      ${doc.analysis_available ? `<a class="link" href="${Api.analysis(doc.id)}">승인한 내용 파일 받기</a>` : ''}
      ${reviewLogLink(doc)}
      ${s.approveError ? `<div class="error" role="alert">${esc(s.approveError)}</div>` : ''}
      ${s.mismatch ? confirmBox(s.mismatch.list) : ''}
      ${blockedNote(doc)}
      <div class="bottom-btns">
        <a href="#/edit" class="btn big">전체 내용 보기·수정</a>
        ${approveButton(s, 'big', doc.status === 'approved' ? '교육 자료 만들기' : '승인하고 교육 자료 만들기', '승인하기')}
      </div>
    </main>`
}

function bindApprove() {
  const btn = document.getElementById('approve')
  if (!btn) return
  const s = reviewState
  // 보류한 단계가 있으면 빼고 승인한다
  // 저장하는 사이에 다른 화면으로 갔으면 그 화면을 다시 그리거나 옮기지 않는다. 적던 글이 사라진다
  const here = () => location.hash === '#/review' && reviewState === s
  const redraw = () => { if (here()) render() }
  const approve = async (steps) => {
    s.busy = true; s.error = ''; s.approveError = ''; s.mismatch = null; render()
    try {
      if (s.doc.status !== 'approved' || steps !== s.doc.outline) takeDoc(s, await Api.review(s.doc.id, steps, s.doc.revision, true, heldSteps(steps).length > 0))
      s.busy = false
      if (!s.doc.can_make) { redraw(); if (here()) window.scrollTo(0, 0); return }
      await Api.generate(s.doc.id)
      if (reviewState === s) previewState = freshPreview()
      if (!here()) return
      go('/preview')
    } catch (err) {
      s.busy = false
      s.mismatch = isMismatch(err) ? { list: err.mismatches, steps } : null
      s.approveError = s.mismatch ? '' : friendlyError(err.message)
      redraw()
      if (s.mismatch) document.getElementById('confirmTitle')?.focus()
    }
  }
  btn.onclick = () => approve(s.doc.outline)
  if (s.mismatch && !s.mismatch.item) bindConfirm(s.mismatch.list, s.mismatch.steps, approve, () => { s.mismatch = null; render() })
}
