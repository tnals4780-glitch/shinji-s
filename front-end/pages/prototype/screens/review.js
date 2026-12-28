// CVT_REVIEW_01 내용 확인: 확인이 필요한 항목만 원문과 대조해 교육에 쓸 값을 고른다
// 분류 4가지(값이 다름 · 값이 없음 · 뜻이 애매함 · 이름이 다름)는 접어 두고 개수만 보여 준다.
// 서버 연결 시(LIVE): 매뉴얼의 작업 단계 중 확인 필요 문구(issues)가 있는 것을 항목으로 만든다.
//   확인 = 고른 값을 그 단계에 넣고 해당 문구를 지운 뒤 PUT /api/manuals/{id}/review 로 저장.
//   남은 항목이 없으면 승인(approve)하고 POST /api/manuals/{id}/generate 로 교육 자료를 만든다.
//   남은 항목을 모두 보류했으면 보류한 단계만 빼고(without_held) 승인해 만들 수 있다.
//   제목과 주의사항은 원문 그대로 보여 주기만 한다(고쳐 보내면 서버도 거절한다). 고치는 것은 내용과 부품·공구·규격 같은 칸이다.
//   고른 값이 원문과 다르면 서버가 source_mismatch로 거절한다 → 사유를 적고 "이 값으로 확정"하면 단계의 confirmed에 넣어 다시 저장한다.
function freshReview() {
  return { index: 0, done: [], hold: [], choice: null, open: [], doc: null, error: '', busy: false, holding: false, mismatch: null }
}
let reviewState = freshReview()

// 작업 단계의 칸들. 내용 확인에서는 읽기만 하고 직접 수정(edit.js)에서 고친다
const STEP_FIELDS = [['part', '부품'], ['tool', '공구'], ['spec', '규격'], ['condition', '적용 조건'], ['direction', '방향']]
function stepFacts(step) {
  const rows = [['detail', '내용'], ...STEP_FIELDS].filter(([key]) => step[key])
  return rows.length ? `<dl class="facts">${rows.map(([key, label]) => `<dt>${label}</dt><dd>${esc(step[key])}</dd>`).join('')}</dl>` : ''
}
// 고칠 수 없는 제목(title)과 주의사항(caution). 원문 글자를 그대로 보여 준다 (내용 확인·직접 수정에서 같이 쓴다)
// 잠그기 전에 고친 매뉴얼은 원문과 다를 수 있어 서버가 source_differs로 알려 준다. empty = 비어 있을 때 보여 줄 말
function lockedPart(step, name, empty = '(비어 있음)') {
  return `<div class="locked"><strong class="small">${name === 'title' ? '제목' : '주의사항'}</strong>
    ${step.source_differs?.includes(name) ? '<span class="badge orange">원문과 다름</span>' : '<span class="muted small">원문 그대로 · 고칠 수 없어요</span>'}
    <p class="keep-lines">${esc(step[name] || empty)}</p></div>`
}
const hasCaution = (step) => step.caution || step.source_differs?.includes('caution')

// 규격을 바꾸면 내용에 한 번 적힌 같은 규격도 바꾼다. 제목·주의사항·원문 근거는 원문 그대로 둔다.
// M8과 M80, 2.5와 12.5를 구분하고, 여러 곳에 있거나 새 규격에 옛 규격이 들어 있으면 직접 고치게 한다.
function changeSpec(step, value) {
  const old = (step.spec || '').trim(), next = value.trim()
  step.spec = next
  if (!old || !next || old === next) return
  const literal = old.split(/\s+/).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')
  const pattern = new RegExp('(?<![A-Za-z0-9])(?<!\\d[.,])' + literal + '(?![A-Za-z0-9]|[.,]\\d)', 'g')
  if (!next.match(pattern) && step.detail.match(pattern)?.length === 1) step.detail = step.detail.replace(pattern, () => next)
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
    ${approveButton(s, '', '보류한 내용은 빼고 만들기', '보류한 내용은 빼고 승인하기')}
    <span class="muted small">보류를 풀려면 아래 목록에서 항목을 눌러 값을 확인해 주세요.</span></div>`
}
// 영상·퀴즈를 만드는 AI가 없으면 승인까지만 한다. 승인한 뒤에는 다시 승인하라고 하지 않는다
function approveButton({ doc, busy }, size, make, approve) {
  const ended = doc.status === 'approved' && !doc.can_make
  const label = busy ? (doc.can_make ? '만드는 중…' : '승인하는 중…') : ended ? '승인했어요' : doc.can_make ? make : approve
  return `<button class="btn primary ${size}" id="approve" ${busy || ended || !doc.outline.length ? 'disabled' : ''}>${label}</button>`
}
const makeNote = (doc) => (doc.can_make ? '' : `<div class="notice blue small">영상·퀴즈를 만드는 AI가 아직 연결되지 않았어요. ${doc.status === 'approved' ? '승인한 내용은 저장했고, 연결되면 여기서 이어서 만들 수 있어요.' : '지금은 승인까지 할 수 있어요.'}</div>`)
// 어느 단계에도 들어가지 않은 원문처럼 매뉴얼 전체에서 확인할 것. 한 줄에 하나씩이고, 여러 개면 접어 둔다
function missedNote(doc) {
  const lines = doc.error.split('\n').filter(Boolean)
  if (!lines.length) return ''
  if (lines.length === 1) return `<div class="notice orange small">${esc(lines[0])}</div>`
  return `<details class="notice orange small missed"><summary>원문에서 확인할 곳이 ${lines.length}개 있어요. 눌러서 보기</summary><ul>${lines.map((line) => `<li>${esc(line)}</li>`).join('')}</ul></details>`
}
const reviewLogLink = (doc) => `<a class="link small" href="${Api.reviewLog(doc.id)}" download>확인 기록 받기(CSV)</a>`

// "토크: 12 N·m", "토크 40"처럼 토크 값만 적힌 줄: [1] 이름 부분, [2] 값
const TORQUE_LINE = /^(토크[ \t]*[:：]?[ \t]*)(\d[\d.,~∼±\t -]*(?:[A-Za-z][A-Za-z·⋅∙.*/\t -]*)?(?:±[ \t]*[\d.]+[ \t]*%?)?)$/m
// 지금 보여 줄 항목 목록 (가짜 데이터 또는 서버 단계에서 만든 목록)
function reviewItems() {
  const doc = reviewState.doc
  if (!LIVE) return REVIEW_ITEMS
  if (!doc) return []
  const list = []
  doc.outline.forEach((step, stepIndex) => {
    step.issues.forEach((issue) => {
      const automatic = issue.startsWith('AI 검수: ')
      const page = (step.locator.match(/(\d+)쪽/) || [])[1]
      // 토크 문제는 규격 칸이 아니라 정리 내용의 "토크 …" 줄에서 값을 고른다 (공정표 단계)
      // "토크 렌치로 조인다"처럼 값이 아닌 글은 고르지 않는다. 값만 적힌 줄이어야 한다
      // AI 검수 문구는 원문의 여러 값을 옮겨 적을 수 있어 토크 줄이나 규격 칸에 저절로 잇지 않는다
      const torque = !automatic && /토크/.test(issue) && (step.detail || '').match(TORQUE_LINE)
      const field = !automatic && step.spec ? 'spec' : 'detail'
      const locked = !step.detail // 주의사항만 있는 단계는 고칠 내용이 없다
      let candidates, apply
      if (locked) {
        candidates = [[step.caution, '주의사항 원문 그대로']]
        apply = () => {}
      } else if (torque) {
        candidates = [[torque[2].trim(), '원문 표 토크 칸 그대로']]
        apply = (st, v) => { st.detail = st.detail.replace(TORQUE_LINE, (_, label) => label + v) }
      } else {
        candidates = [[step[field], field === 'spec' ? '정리한 규격' : '정리한 내용']]
        if (field === 'detail' && step.source_detail && step.source_detail !== step.detail) candidates.push([step.source_detail, '원문 내용'])
        apply = field === 'spec' ? changeSpec : (st, v) => { st.detail = v }
      }
      list.push({
        type: issueType(issue), title: `${stepIndex + 1}단계 · ${step.title}`, page, locator: step.locator,
        diff: issue, problem: issue, source: step.quote, candidates, stepIndex, issue, apply, automatic, locked, editsSpec: apply === changeSpec,
        held: (step.holds || {})[issue] || '', image: step.image || '',
      })
    })
  })
  return list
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
    const step = LIVE && s.doc.outline[item.stepIndex]
    const hasPage = LIVE && item.page && /\.pdf$/i.test(s.doc.filename)
    // AI 검수 문구가 다른 쪽을 견주었으면 그 쪽도 열어 볼 수 있게 한다
    const relatedPages = hasPage && item.automatic ? [...new Set([...item.problem.matchAll(/PDF ([1-9]\d*)쪽/g)].map(([, page]) => page))]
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
        ${LIVE ? missedNote(s.doc) : ''}
        ${LIVE && left <= 0 ? heldPanel(s) : ''}
        <div class="review">
          <ul class="groups">${REVIEW_GROUPS.map(group).join('')}</ul>
          <section class="card source">
            <div class="source-head">
              <strong class="small">${LIVE ? `원문 ${esc(item.locator)}` : `원문 ${item.page}쪽`}</strong>
              ${hasPage ? `<a class="link small" href="${Api.pageImage(s.doc.id, item.page)}" target="_blank" rel="noopener">원문 크게 보기 ↗</a>` : ''}
              ${relatedPages.map((page) => `<a class="link small" href="${Api.pageImage(s.doc.id, page)}" target="_blank" rel="noopener">비교한 원문 ${page}쪽 ↗</a>`).join('')}
            </div>
            ${hasPage
              ? `<div class="source-view"><img class="page-image" src="${Api.pageImage(s.doc.id, item.page)}" alt="원문 ${item.page}쪽" /></div>
                 <div class="highlight keep-lines">${esc(item.source)}</div>`
              : `<div class="paper">
              <div class="line w60"></div><div class="line"></div><div class="line w80"></div>
              ${picture}
              <div class="highlight keep-lines">${esc(item.source)}</div>
              <div class="line w70"></div>
            </div>`}
          </section>
          <section class="card side">
            <h2>${LIVE ? `${item.stepIndex + 1}단계` : esc(item.title)}</h2>
            <div class="notice orange">${LIVE ? esc(item.problem) : `${item.problem}<br><b>${item.diff}</b>`}</div>
            ${item.held ? `<div class="notice blue small">보류 중 · 사유: ${esc(item.held)}</div>` : ''}
            ${LIVE ? `${lockedPart(step, 'title')}${stepFacts(step)}${hasCaution(step) && !item.locked ? lockedPart(step, 'caution') : ''}
              <a class="link small" href="#/edit" id="editStep">이 단계의 내용·부품·공구·규격 고치기</a>` : ''}
            ${s.error ? `<div class="error" role="alert">${esc(s.error)}</div>` : ''}
            <strong class="small">${item.locked ? '주의사항만 있는 단계예요. 원문과 같은지 확인해 주세요' : item.automatic ? '원문과 비교한 뒤 그대로 두거나 고쳐 주세요' : '교육에 쓸 값을 눌러 주세요'}</strong>
            ${item.candidates.map(([v, from]) => `
              <button class="choice ${s.choice === v ? 'sel' : ''}" data-v="${esc(v)}">
                <span class="choice-value ${v.length > 40 || v.includes('\n') ? 'long' : ''}">${esc(v) || '(비어 있음)'}</span><span class="muted small">${from}</span>
              </button>`).join('')}
            <input class="choice-input" id="typed" ${item.locked ? 'hidden' : ''} maxlength="4000" placeholder="${item.automatic ? '내용 전체를 직접 입력' : '직접 입력'}"${LIVE && s.choice !== null && !item.candidates.some(([v]) => v === s.choice) ? ` value="${esc(s.choice)}"` : ''} />
            ${item.editsSpec ? '<p class="muted small">규격을 바꾸면 내용에 한 번 적힌 같은 규격도 바뀌어요. 제목과 주의사항은 원문 그대로 둬요.</p>' : ''}
            ${s.mismatch ? confirmBox(s.mismatch.list) : ''}
            <button class="link" id="hold">지금 정할 수 없어요 (보류)</button>
            ${s.holding ? `<div class="hold-box"><input class="choice-input" id="holdWhy" placeholder="보류 사유 (필수) 예: 현장 담당자 확인 필요" />
              ${NUMERIC_ITEM.test(`${item.title} ${item.diff}`) ? '<div class="notice orange small">수치 항목이에요. 보류로 남기면 미리보기 자동 점검을 통과하지 못해 게시할 수 없어요.</div>' : '<div class="muted small">보류한 항목이 있는 단계는 교육영상에 넣지 않고, 학습 화면에 "아직 확인 중이라 뺀 내용"으로 알려요.</div>'}
              <button class="btn" id="holdOk" disabled>보류하기</button></div>` : ''}
            <div class="grow"></div>
            <button class="btn primary big" id="next" ${(finished || s.choice !== null) && !s.busy ? '' : 'disabled'}>${finished ? '미리보기로' : s.busy ? '저장하는 중…' : item.automatic ? '확인하고 저장' : '확인하고 다음 항목'}</button>
          </section>
        </div>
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
      if (!reviewItems().length) return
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
        if (!s.done.includes(i)) { s.index = i; s.choice = null; s.holding = false; s.mismatch = null; s.error = ''; rerender() }
      }
    })
    document.querySelectorAll('.choice').forEach((el) => {
      el.onclick = () => { s.choice = el.dataset.v; s.mismatch = null; rerender() }
    })
    document.getElementById('typed').oninput = (e) => {
      s.choice = (ITEMS[s.index].editsSpec ? e.target.value.trim() : e.target.value) || null
      if (s.mismatch) { s.mismatch = null; document.getElementById('confirmBox')?.remove() } // 값을 바꾸면 다시 확인한다
      document.getElementById('next').disabled = s.choice === null
      document.querySelectorAll('.choice').forEach((c) => c.classList.remove('sel'))
    }
    if (LIVE) document.getElementById('editStep').onclick = () => { editState.step = ITEMS[s.index].stepIndex + 1 }
    document.getElementById('all').onclick = () => {
      if (LIVE) editState.step = ITEMS[s.index].stepIndex + 1 // 보던 단계를 연다
      editState.tab = 'text'; editState.sel = 0
    }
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
        s.doc = await Api.review(s.doc.id, steps, s.doc.revision)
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
      const step = steps[item.stepIndex]
      item.apply(step, s.choice)
      step.issues = step.issues.filter((t) => t !== item.issue)
      if (step.holds && step.holds[item.issue] !== undefined) { step.holds = { ...step.holds }; delete step.holds[item.issue] }
      saveValue(steps, item)
    }
    async function saveValue(steps, item) {
      s.busy = true; s.error = ''; s.approveError = ''; rerender()
      try {
        s.doc = await Api.review(s.doc.id, steps, s.doc.revision)
        // 서버가 다시 계산해 같은 문구를 붙이면 그대로 남는다 → 안내
        const back = s.doc.outline[item.stepIndex]?.issues.includes(item.issue)
        Object.assign(s, { done: [], choice: null, index: 0, busy: false, mismatch: null,
          error: back ? '서버 점검에서 같은 문제가 다시 나왔어요. 원문과 맞는 값인지 다시 확인해 주세요.' : '' })
      } catch (err) {
        s.busy = false
        s.mismatch = isMismatch(err) ? { list: err.mismatches, steps, item } : null
        s.error = s.mismatch ? '' : friendlyError(err.message)
      }
      rerender()
      if (s.mismatch) document.getElementById('confirmTitle')?.focus()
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
      ${missedNote(doc)}
      <div class="notice green">${doc.status === 'approved' ? '<b>내용 확인을 마치고 승인했어요.</b> 내용을 고치면 다시 승인해야 해요.'
        : `원문과 작업 단계를 비교한 뒤 승인해 주세요.${doc.can_make ? ' 승인하면 교육영상과 퀴즈를 만들기 시작해요.' : ''}`}</div>
      ${makeNote(doc)}
      <ol class="preview-list">${doc.outline.map((st) => `<li><strong>${esc(st.title)}</strong> ${st.source_differs?.includes('title') ? '<span class="badge orange">원문과 다름</span> ' : ''}<span class="muted small">${esc(st.locator)}</span>${stepFacts(st)}${hasCaution(st) ? lockedPart(st, 'caution') : ''}<p class="muted small">원문: ${esc(st.quote)}</p></li>`).join('')}</ol>
      ${doc.analysis_available ? `<a class="link" href="${Api.analysis(doc.id)}">승인한 내용 파일 받기</a>` : ''}
      ${reviewLogLink(doc)}
      ${s.approveError ? `<div class="error" role="alert">${esc(s.approveError)}</div>` : ''}
      ${s.mismatch ? confirmBox(s.mismatch.list) : ''}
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
  const approve = async (steps) => {
    s.busy = true; s.error = ''; s.approveError = ''; s.mismatch = null; render()
    try {
      if (s.doc.status !== 'approved' || steps !== s.doc.outline) s.doc = await Api.review(s.doc.id, steps, s.doc.revision, true, heldSteps(steps).length > 0)
      s.busy = false
      if (!s.doc.can_make) { render(); window.scrollTo(0, 0); return }
      await Api.generate(s.doc.id)
      previewState = freshPreview()
      go('/preview')
    } catch (err) {
      s.busy = false
      s.mismatch = isMismatch(err) ? { list: err.mismatches, steps } : null
      s.approveError = s.mismatch ? '' : friendlyError(err.message)
      render()
      if (s.mismatch) document.getElementById('confirmTitle')?.focus()
    }
  }
  btn.onclick = () => approve(s.doc.outline)
  if (s.mismatch && !s.mismatch.item) bindConfirm(s.mismatch.list, s.mismatch.steps, approve, () => { s.mismatch = null; render() })
}
