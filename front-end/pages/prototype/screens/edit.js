// CVT_EDIT_01 직접 수정: 자동으로 만든 정리 내용·영상·퀴즈를 사람이 직접 고친다
// 내용 확인의 "전체 내용 보기·수정"과 미리보기의 "수정"에서 들어온다.
// 맨 위 탭은 그대로 두고, 아래 목록·수정 칸만 바꿔 그린다(화면 전체를 다시 열지 않음).
// 고친 값은 저장 버튼 없이 뒤에서 자동 저장하고, 영상 자막을 고치면 그 장면 음성을 뒤에서 다시 만든다.
let editState = { from: 'review', tab: 'quiz', sel: 0, dirty: false, saved: '10:20', voice: '' }

function editLower() {
  const s = editState
  const field = (label, value, id = '') => `<label>${label}<input ${id ? `id="${id}"` : ''} value="${value}" /></label>`
  let list = []
  let editor = ''
  if (s.tab === 'quiz') {
    list = QUIZ.map((q, i) => `${i + 1}. ${q.q}`)
    const q = QUIZ[s.sel]
    editor = `
      ${field('문제', q.q)}
      <div class="label-s">보기 (정답 하나를 고르세요)</div>
      ${q.opts.map((o) => `
        <div class="opt-row"><input type="radio" name="ans" ${o === q.a ? 'checked' : ''} aria-label="정답" /><input value="${o}" aria-label="보기" /><button class="x" aria-label="보기 삭제">✕</button></div>`).join('')}
      <button class="link left">+ 보기 추가</button>
      ${field('해설', q.why)}
      <div class="row-between src"><span class="small">원문 근거: 부스바 체결 ${q.step} · 3쪽 표</span><button class="link">원문 보기</button></div>`
  } else if (s.tab === 'game') {
    list = GAMES.map((g, i) => `${i + 1}게임 · ${g.title}`)
    const g = GAMES[s.sel]
    editor = `
      ${field('게임 이름', g.title)}
      <div class="label-s">바 이름·사진·정답 순서 (위에서부터 정답 순서)</div>
      ${g.bars.map((b, i) => `
        <div class="opt-row"><span class="num">${i + 1}</span>${ph('사진', 'mini')}<input value="${b}" aria-label="바 이름" /><button class="x" aria-label="위로">↑</button><button class="x" aria-label="아래로">↓</button></div>`).join('')}
      <button class="link left">+ 바 추가</button>`
  } else if (s.tab === 'video') {
    list = VIDEO_STEPS.map((v) => v.name)
    const v = VIDEO_STEPS[s.sel]
    editor = `
      <div class="video small-video"><span class="marker">①</span><span class="muted">장면 미리보기</span></div>
      ${field('자막 (고치면 이 장면 음성만 다시 만듦)', v.caption)}
      ${field('정보 카드 문구', '토크 40 N·m · 토크 렌치 · M10 볼트 4개')}
      <div class="voice-state small" id="voice">${s.voice === 'make' ? '<span class="spin"></span> 이 장면 음성을 다시 만드는 중이에요. 다른 내용을 계속 고쳐도 돼요.' : s.voice === 'done' ? '✓ 이 장면 음성을 새로 만들었어요.' : '<span class="muted">자막을 고치면 이 장면 음성만 뒤에서 다시 만들어요.</span>'}</div>`
  } else {
    list = VIDEO_STEPS.map((v) => v.name)
    const v = VIDEO_STEPS[s.sel]
    editor = `
      ${field('단계 이름', v.name)}
      ${field('작업 내용', v.caption)}
      ${field('부품', 'M10 볼트')}
      ${field('공구', '토크 렌치')}
      ${field('규격', 'M10')}
      ${field('주의사항', '조인 볼트는 다시 조이지 않아요')}
      <p class="muted small">문제없다고 본 항목도 여기서 고칠 수 있어요.</p>`
  }
  return `
    <ul class="review-list">
      ${list.map((t, i) => `<li><button class="item ${i === s.sel ? 'sel' : ''}" data-i="${i}">${t}</button></li>`).join('')}
      ${s.tab === 'quiz' ? '<li><button class="link left">+ 문제 추가</button></li><li class="muted small qset">사후 5 · 사전 5 · 다시 풀기 5 (교육영상마다 15문항, 이보다 적게 지울 수 없음)</li>' : ''}
    </ul>
    <section class="card side" id="editor">
      ${editor}
      ${s.dirty ? EDIT_WARN : ''}
      <div class="grow"></div>
      <div class="row-between">
        <span class="muted small">고친 내용은 바로 자동 저장돼요.</span>
        <button class="btn" id="undo">↶ 되돌리기</button>
      </div>
    </section>`
}

const EDIT_WARN = '<div class="notice orange small" id="warn">원문 근거와 다른 값이에요. 저장은 됐고, 원문 보기로 근거를 확인해 주세요. 게시 전 자동 점검에서 다시 확인해요.</div>'
const editTime = () => { const d = new Date(); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
let saveTimer = null
let voiceTimer = null

// 저장 상태 표시: 저장 중… → 저장됨
function setSave(state) {
  const el = document.getElementById('saveState')
  if (!el) return
  el.className = 'save-state small ' + state
  el.innerHTML = state === 'saving' ? '<span class="spin"></span> 저장 중…' : `✓ 모두 저장됨 · ${editState.saved}`
}

// 아래 칸만 다시 그리고 이벤트를 붙인다
function drawLower() {
  const s = editState
  const box = document.getElementById('editLower')
  if (!box) return
  box.innerHTML = editLower()
  box.querySelectorAll('.item').forEach((b) => (b.onclick = () => { s.sel = Number(b.dataset.i); s.dirty = false; s.voice = ''; drawLower() }))
  box.querySelectorAll('#editor input').forEach((el) => (el.oninput = el.onchange = () => {
    if (!s.dirty) { s.dirty = true; document.querySelector('#editor .grow').insertAdjacentHTML('beforebegin', EDIT_WARN) }
    setSave('saving')
    clearTimeout(saveTimer)
    saveTimer = setTimeout(() => { s.saved = editTime(); setSave('saved') }, 900)
    if (s.tab === 'video' && el.closest('label') && el.closest('label').textContent.includes('자막')) {
      s.voice = 'make'
      const v = document.getElementById('voice')
      if (v) v.innerHTML = '<span class="spin"></span> 이 장면 음성을 다시 만드는 중이에요. 다른 내용을 계속 고쳐도 돼요.'
      clearTimeout(voiceTimer)
      voiceTimer = setTimeout(() => { s.voice = 'done'; const v2 = document.getElementById('voice'); if (v2) v2.innerHTML = '✓ 이 장면 음성을 새로 만들었어요.' }, 3000)
    }
  }))
  document.getElementById('undo').onclick = () => { s.dirty = false; s.voice = ''; drawLower(); setSave('saving'); setTimeout(() => { s.saved = editTime(); setSave('saved') }, 600) }
}

Pages['/edit'] = {
  title: '직접 수정',
  render() {
    const s = editState
    const tabs = [['text', '정리 내용'], ['video', '교육영상'], ['game', '미니게임'], ['quiz', '퀴즈']].filter(([id]) => SHOW_GAME || id !== 'game')
    return `
      ${header()}
      <main class="page">
        ${steps(s.tab === 'text' ? 1 : 2)}
        <div class="title-row">
          <div>
            <h1>직접 수정</h1>
            <p class="sub">자동으로 만든 내용을 직접 고쳐요. 고친 내용은 바로 자동 저장되고, 원문 근거와 다르면 알려 드려요.</p>
          </div>
          <a href="#/${s.tab === 'text' ? 'review' : 'preview'}" class="btn">‹ ${s.tab === 'text' ? '내용 확인' : '미리보기'}로 돌아가기</a>
        </div>
        <div class="tabs-row">
          <div class="tabs">${tabs.map(([id, label]) => `<button class="${s.tab === id ? 'on' : ''}" data-tab="${id}">${label}</button>`).join('')}</div>
          <span class="save-state small saved" id="saveState">✓ 모두 저장됨 · ${s.saved}</span>
        </div>
        <div class="edit" id="editLower"></div>
      </main>`
  },
  mount() {
    bindLogout()
    const s = editState
    // 탭을 눌러도 화면 전체가 아니라 아래 칸만 바꾼다
    document.querySelectorAll('[data-tab]').forEach((b) => (b.onclick = () => {
      s.tab = b.dataset.tab; s.sel = 0; s.dirty = false; s.voice = ''
      document.querySelectorAll('[data-tab]').forEach((x) => x.classList.toggle('on', x === b))
      drawLower()
    }))
    drawLower()
  },
}

if (LIVE) {
  let draft = null
  let selected = 0
  let message = ''
  let failed = false // message가 오류인지
  let note = '' // 단계 단추 아래에 보일 안내
  let removing = false // 지우는 이유를 묻는 중
  let reason = ''
  const messageLine = () => `<p id="edit-message" class="${message ? `notice small ${failed ? 'orange' : 'green'}` : ''}" role="${failed ? 'alert' : 'status'}">${esc(message)}</p>`
  // 다시 그려도 보던 자리를 지킨다
  const redraw = () => { const y = window.scrollY; render(); window.scrollTo(0, y) }
  let leftover = null // 고친 단계에 확인할 항목이 남았을 때 묻는 중: { steps, run }
  let mismatch = null // 원문과 다른 값 확정을 기다리는 중: { list, run }
  // 고친 단계의 확인할 항목을 해결했는지 저장하기 전에 묻는다. 묻지 않으면 내용 확인에 같은 항목이 다시 나온다
  const leftoverBox = (list) => `<div class="hold-box confirm-box" id="leftoverBox" role="group" aria-labelledby="leftoverTitle">
    <strong id="leftoverTitle" tabindex="-1">고친 단계의 확인할 항목을 해결했나요?</strong>
    ${list.map((one) => `<span class="small">${draft.outline.indexOf(one) + 1}단계 ${esc(one.title)}: ${openIssues(one).map(esc).join(' ')}</span>`).join('')}
    <span class="muted small">아직 저장하지 않았어요. 남겨 두면 내용 확인에 계속 보여요.</span>
    <button class="btn" type="button" id="leftoverDone">해결했어요. 저장하기</button>
    <button class="link" type="button" id="leftoverKeep">남겨 두고 저장하기</button></div>`
  // 한 줄로 보이는 좁은 화면에서는 원문을 입력 칸 바로 위에 접어 둔다. 넓은 화면에서는 오른쪽에 펼쳐 둔다
  const oneColumn = matchMedia('(max-width: 1199px)')
  let originOpen = false // 좁은 화면에서 펼쳤는지. 단계를 옮겨도 그대로 둔다
  const placeOrigin = () => {
    const box = document.getElementById('origin'), form = document.getElementById('step-editor')
    if (!box) return
    const fold = box.querySelector('details'), narrow = oneColumn.matches && form
    if (narrow) form.before(box)
    else document.querySelector('.two-col').append(box)
    fold.open = narrow ? originOpen : true
    fold.ontoggle = () => { if (oneColumn.matches) originOpen = fold.open }
  }
  oneColumn.addEventListener?.('change', placeOrigin)
  // 단계 옮기기와 지우기. 저장을 눌러야 서버에 남는다
  const stepTools = () => {
    const last = draft.outline.length - 1
    const undo = draft.removed.at(-1)
    return `<div class="step-nav"><button class="btn" type="button" data-go="-1" ${selected > 0 ? '' : 'disabled'}>← 이전 단계</button>
        <span class="muted small">${selected + 1} / ${last + 1}</span>
        <button class="btn" type="button" data-go="1" ${selected < last ? '' : 'disabled'}>다음 단계 →</button></div>
      <div class="step-tools"><button class="btn" type="button" data-move="-1" ${selected > 0 ? '' : 'disabled'}>위로 옮기기</button>
        <button class="btn" type="button" data-move="1" ${selected < last ? '' : 'disabled'}>아래로 옮기기</button>
        <button class="btn danger-line" type="button" id="remove-step" ${last > 0 ? '' : 'disabled'}>단계 지우기</button></div>
      ${removing ? `<div class="hold-box" role="group" aria-labelledby="removeTitle"><strong id="removeTitle">${selected + 1}단계를 지울까요?</strong>
        <span class="small">교육 영상과 퀴즈에서 이 단계가 빠져요. 지운 내용과 이유는 확인 기록에 남아요.</span>
        <label class="small">지우는 이유 (필수)<input class="choice-input" id="removeWhy" maxlength="500" value="${esc(reason)}" placeholder="예: 변경 이력 표라서 작업 단계가 아님"></label>
        <button class="btn danger-line" type="button" id="removeOk" ${reason.trim() ? '' : 'disabled'}>지우기</button>
        <button class="link" type="button" id="removeNo">그만두기</button></div>` : ''}
      <div id="step-note" class="${note ? `notice small ${unsaved ? 'orange' : 'green'}` : ''}" role="status">${esc(note)}</div>
      ${(note || undo) && unsaved ? `<div class="step-tools">${undo ? `<button class="btn" type="button" id="undo-remove">지운 단계 되돌리기</button>` : ''}
        <button class="btn primary" type="submit" form="step-editor" id="save-top">저장</button></div>` : ''}`
  }
  // 그림에서 읽은 단계는 원문 쪽 그림을 함께 보여 준다
  const sourcePage = (doc, locator) => {
    const page = (locator?.match(/(\d+)쪽/) || [])[1]
    return fromImage(locator) && page && /\.pdf$/i.test(doc.filename) ? `<div class="source-view"><img class="page-image" src="${Api.pageImage(doc.id, page)}" alt="원문 ${page}쪽"></div>
      <p class="muted small"><a class="link small" href="${Api.pageImage(doc.id, page)}" target="_blank" rel="noopener">원문 크게 보기 ↗</a> ${IMAGE_NOTE}</p>` : ''
  }
  // 제목과 주의사항은 새로 넣은 단계와, 이미지에서 읽은 단계의 "판독 고치기"를 눌렀을 때만 적는다. 서버(reviews.py)도 같은 규칙으로 막는다
  const canWrite = (step) => !step.id || Boolean(step.fix_reading)
  const lockNote = (step) => !step.id ? '' : step.fix_reading ? '<p class="notice blue small" id="lock-note">원문 그림과 견줘 제목과 주의사항을 고쳐 주세요. 고치기 전과 후, 고친 사람과 시각이 확인 기록에 남아요.</p>'
    : step.from_image ? `<p class="muted small" id="lock-note">이미지에서 읽은 제목과 주의사항이에요. 잘못 읽었을 때만 고쳐 주세요.</p>
      <button class="btn" type="button" id="fix-reading">판독 고치기</button>`
    : '<p class="muted small" id="lock-note">제목과 주의사항은 원문 글자를 그대로 가져온 것이라 고칠 수 없어요.</p>'
  const openIssues = (step) => step.issues.filter((issue) => !step.holds?.[issue])
  // 있던 작업 설명은 비울 수 없다. 처음부터 비어 있던 단계는 작업 설명이나 주의사항 중 하나만 있으면 된다
  const needsDetail = (doc, step) => Boolean(doc.outline.find((one) => one.id === step.id)?.detail) || !step.caution.trim()
  const blank = () => ({title: '', detail: '', part: '', tool: '', spec: '', condition: '', direction: '', caution: '', locator: '', quote: '', ordered: false, issues: [], pictures: []})

  Pages['/edit'] = {
    title: '작업 단계 수정',
    render() {
      const doc = reviewState.doc
      if (!doc || doc.id !== Store.job?.id) return loadingReview()
      if (!draft || draft.id !== doc.id || draft.revision !== doc.revision) {
        draft = { id: doc.id, revision: doc.revision, outline: structuredClone(doc.outline), solved: [], edited: [], removed: [] }
        selected = 0
        message = note = reason = ''
        removing = false
        mismatch = null
        leftover = null
      }
      // 미리보기의 "고치러 가기"에서 오면 그 단계를 바로 연다
      if (editState.step) { selected = Math.min(editState.step, draft.outline.length) - 1; editState.step = 0 }
      const held = heldSteps(draft.outline)
      const step = draft.outline[selected]
      const photoChoices = doc.assets || []
      const hasPhotos = photoChoices.length > 0 || step?.image // 연결할 사진이 없으면 작업 사진 칸을 보이지 않는다
      const selectedPhoto = photoChoices.find(asset => asset.name === step?.image)
      const photoFinding = selectedPhoto?.vision
      const regions = (photoFinding?.regions || []).filter(region => Array.isArray(region) &&
        region.length === 4 && region.every(value => Number.isFinite(value) && value >= 0 && value <= 1))
      return `${header()}<main class="page"><h1>전체 내용 보기·수정</h1>
        <p class="sub">${esc(doc.process)} · ${esc(doc.version)}</p>
        <div class="two-col">
          <section class="card form"><label>작업 단계<select id="step-select">
            ${draft.outline.map((entry,i)=>`<option value="${i}" ${i===selected?'selected':''}>${i+1}. ${esc(entry.title || '새 단계')}</option>`).join('')}
          </select></label><button class="btn" type="button" id="append-step">단계 추가</button>
            ${step ? stepTools() : ''}
            ${step ? `<form id="step-editor" class="form">
              <label>작업 제목<input name="title" maxlength="${canWrite(step) ? 180 : 200}" value="${esc(step.title)}" required aria-describedby="lock-note" ${canWrite(step) ? '' : 'readonly'}></label>
              ${lockNote(step)}
              <label>작업 설명<textarea name="detail" maxlength="1600" ${needsDetail(doc, step) ? 'required' : ''}>${esc(step.detail)}</textarea></label>
              <p class="muted small" id="detail-note" ${needsDetail(doc, step) ? 'hidden' : ''}>주의사항이 있어서 작업 설명은 비워 두어도 돼요.</p>
              <p class="muted small">규격 같은 칸을 바꾸면 작업 설명에 한 번 적힌 같은 값도 함께 바뀌어요. 여러 번 적혀 있으면 작업 설명에서 직접 고쳐 주세요.</p>
              ${STEP_FIELDS.map(([name, label]) => name === 'caution'
                ? `<label>${label}<textarea name="caution" maxlength="4000" aria-describedby="caution-note lock-note" ${canWrite(step) ? '' : 'readonly'}>${esc(step.caution)}</textarea></label>
                  <p class="notice orange small" id="caution-note" ${cautionDiffers(step) ? '' : 'hidden'}>${CAUTION_NOTE} 그대로 쓰려면 저장할 때 사유를 적어요.</p>`
                : `<label>${label}<textarea name="${name}" maxlength="4000" class="short">${esc(step[name])}</textarea></label>`).join('')}
              <label>원문 위치<select name="locator" required><option value="">원문 위치 선택</option>
                ${doc.sections.map(section => `<option value="${esc(section.locator)}" ${step.locator===section.locator?'selected':''}>${esc(section.locator)}</option>`).join('')}
              </select></label>
              <label>원문 근거<textarea name="quote" maxlength="16000" required>${esc(step.quote)}</textarea></label>
              <div class="pictures" id="pictures" role="group" aria-labelledby="picturesTitle"></div>
              ${hasPhotos ? `<label>작업 사진<select name="image">
                <option value="">사진 연결 안 함</option>
                ${photoChoices.map(asset => `<option value="${esc(asset.name)}" ${step.image === asset.name ? 'selected' : ''}>${esc(asset.locator)} · ${esc(asset.name)}</option>`).join('')}
              </select></label>` : ''}
              <label><input name="ordered" type="checkbox" ${step.ordered?'checked':''}> 작업 순서를 확인했어요</label>
              ${step.issues.length ? `<p class="notice orange">${step.issues.map((issue) => esc(issue) + (step.holds?.[issue] ? ` <b>(보류 중 · 사유: ${esc(step.holds[issue])})</b>` : '')).join('<br>')}</p>
                <label><input name="resolved" type="checkbox" ${draft.solved.includes(step) ? 'checked' : ''}> 원문과 비교해 확인할 항목을 해결했어요</label>` : ''}
              ${Object.entries(step.confirmed || {}).map(([value, why]) => `<p class="notice blue small">원문과 다르지만 확정한 값: <b>${esc(value)}</b> · 사유: ${esc(why)}</p>`).join('')}
              <button class="btn primary" type="submit">저장</button>
              ${messageLine()}
              <div class="step-nav"><button class="btn" type="button" data-go="-1" ${selected > 0 ? '' : 'disabled'}>← 이전 단계</button>
                <button class="btn" type="button" data-go="1" ${selected < draft.outline.length - 1 ? '' : 'disabled'}>다음 단계 →</button></div>
              <button class="btn" type="button" id="rebuild">승인하고 ${MADE_ITEMS} 다시 만들기</button>
              <p class="muted small">${MADE_ITEMS}는 승인한 작업 단계와 똑같이 만들어요. 내용을 바꾸려면 여기서 단계를 고친 뒤 다시 만들어 주세요.</p>
              ${held.length ? `<p class="notice orange small">보류한 단계 ${held.length}개는 빼고 만들어요: ${held.map(({ step: st, no }) => `${no}단계 ${esc(st.title)}`).join(', ')}${numericHeld(draft.outline) ? '<br>수치 항목이 있어서, 확인하기 전에는 게시할 수 없어요.' : ''}</p>` : ''}
             </form>` : ''}
            ${mismatch ? confirmBox(mismatch.list) : ''}
            ${leftover ? leftoverBox(leftover.steps) : ''}
            <p class="muted small" id="unsavedNote" ${unsaved ? '' : 'hidden'}>저장하지 않은 내용이 있어요.</p>
            ${step ? '' : messageLine()}
          </section>
          <section class="card" id="origin"><details open><summary class="link">${hasPhotos ? '원문과 사진 보기' : '원문 보기'}</summary><h2>원문</h2>
            <div id="step-page">${sourcePage(doc, step?.locator)}</div>
            <pre id="step-source">${esc(doc.sections.find(section => section.locator === step?.locator)?.text)}</pre>
            ${hasPhotos ? '<h2>연결한 사진</h2>' : ''}
            ${selectedPhoto ? `<div class="vision-image"><img class="page-image" src="${Api.photo(doc.id, selectedPhoto.name)}" alt="매뉴얼에 연결한 사진">
              <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-label="표시 위치 후보">
                ${regions.map(([x,y,w,h], i) => `<rect x="${x*1000}" y="${y*1000}" width="${w*1000}" height="${h*1000}" class="${step.roi && step.roi.every((value,j)=>value===regions[i][j])?'selected':''}"/><text x="${x*1000}" y="${Math.max(20,y*1000)}">${i+1}</text>`).join('')}
              </svg></div>
              <p class="muted">${esc(selectedPhoto.locator)} · 작업 위치가 맞는지 확인해 주세요.</p>` : hasPhotos ? '<p>연결한 사진이 없어요.</p>' : ''}
            ${photoFinding?.status === 'review' ? `<div class="notice blue small"><strong>AI가 사진을 확인한 결과</strong>
              <p>${photoFinding.image_kind === 'uncertain' ? '유형 확인 필요' : photoFinding.has_photo ? (photoFinding.has_diagram ? '현장 사진 · 도면/CAD' : '현장 사진') : photoFinding.has_diagram ? '도면/CAD' : '기타 사진'}</p>
              <p>${esc(photoFinding.description)}</p>
              <p>원문과 같은 글자: ${esc((photoFinding.verified_labels || []).join(', ') || '확인 필요')}</p></div>` :
              photoFinding?.status === 'unavailable' ? '<p>AI가 사진을 확인하지 못했어요. 직접 확인해 주세요.</p>' : ''}
            ${regions.map((_, index) => `<button type="button" class="btn" data-region="${index}">표시 위치 ${index+1}</button>`).join('')}
          </details></section>
        </div><a class="btn" href="#/${editState.from}">${editState.from === 'preview' ? '미리보기로' : '내용 확인으로'} 돌아가기</a></main>`
    },
    mount() {
      bindLogout()
      const doc = reviewState.doc
      if (!doc || doc.id !== Store.job?.id) {
        if (!Store.job?.id) return go('/home')
        Api.manual(Store.job.id).then(value => {
          if (location.hash !== '#/edit') return
          reviewState = { ...freshReview(), doc: value }
          render()
        }).catch(showReviewError)
        return
      }
      placeOrigin()
      const form = document.getElementById('step-editor')
      function updateDraft() {
        if (!form || !form.isConnected) return
        const data = new FormData(form)
        const step = draft.outline[selected]
        for (const name of ['title', 'detail', 'locator', 'quote', ...STEP_FIELDS.map(([key]) => key)]) {
          if (canWrite(step) || !['title', 'caution'].includes(name)) step[name] = data.get(name)
        }
        if (data.has('image') && step.image !== data.get('image')) {
          step.image = data.get('image') || ''
          step.roi = null
        }
        step.ordered = data.has('ordered')
        draft.solved = draft.solved.filter((one) => one !== step)
        if (data.has('resolved')) draft.solved.push(step)
      }
      // 고칠 때마다 초안에 담아 두고, 저장하지 않고 나가려 하면 묻는다
      const touched = (event) => {
        updateDraft(); mark()
        const step = draft.outline[selected]
        if (event.target.name !== 'resolved' && !draft.edited.includes(step)) draft.edited.push(step)
      }
      const mark = () => {
        unsaved = { save: async (leave) => { await save(leave); return !unsaved }, drop: () => { draft = null } }
        const line = document.getElementById('unsavedNote')
        if (line) line.hidden = false
        if (note.startsWith('저장했어요.')) { note = ''; document.getElementById('step-note').replaceChildren(); document.getElementById('step-note').removeAttribute('class') }
        message = '' // 고치기 시작하면 '저장했어요'를 지운다
        document.getElementById('edit-message')?.replaceChildren()
        document.getElementById('edit-message')?.removeAttribute('class')
      }
      // 해결했다고 표시한 단계는 확인할 문구를 지워서 보낸다
      const toSend = () => draft.outline.map((step) => draft.solved.includes(step) ? { ...step, issues: [], holds: {} } : step)
      // 저장한 적 없는 새 단계를 지운 것은 서버에 알릴 것이 없다
      const sendDraft = () => Api.review(doc.id, toSend(), draft.revision, false, false, false,
        draft.removed.filter(({ step }) => step.id).map(({ step, reason: why }) => ({ id: step.id, reason: why })))
      const open = (place) => {
        updateDraft()
        mismatch = leftover = null
        removing = false
        reason = message = ''
        if (!unsaved) note = ''
        selected = place
        render()
      }
      document.getElementById('step-select').onchange = event => open(Number(event.target.value))
      document.querySelectorAll('[data-go]').forEach((button) => (button.onclick = () => { open(selected + Number(button.dataset.go)); document.getElementById('step-select').focus({ preventScroll: true }) }))
      // 옮기거나 지운 뒤: 초안에만 담고, 저장해야 한다고 알린다
      const changed = (text, focus) => {
        mismatch = leftover = null
        removing = false
        reason = ''
        mark()
        note = `${text} 저장을 눌러야 적용돼요.`
        redraw()
        document.querySelector(focus)?.focus({ preventScroll: true })
      }
      document.querySelectorAll('[data-move]').forEach((button) => {
        button.onclick = () => {
          updateDraft()
          const to = selected + Number(button.dataset.move)
          const [step] = draft.outline.splice(selected, 1)
          draft.outline.splice(to, 0, step)
          const from = selected
          selected = to
          const same = `[data-move="${button.dataset.move}"]`
          changed(`${from + 1}단계를 ${to + 1}단계로 옮겼어요.`, to > 0 && to < draft.outline.length - 1 ? same : '#save-top')
        }
      })
      const takeOut = (why) => {
        const [step] = draft.outline.splice(selected, 1)
        draft.removed.push({ step, place: selected, reason: why })
        const no = selected + 1
        selected = Math.min(selected, draft.outline.length - 1)
        changed(`${no}단계(${step.title || '새 단계'})를 지웠어요.`, '#undo-remove')
      }
      const removeButton = document.getElementById('remove-step')
      if (removeButton) removeButton.onclick = () => {
        updateDraft()
        if (!draft.outline[selected].id) return takeOut('') // 아직 저장하지 않은 새 단계는 묻지 않는다
        removing = true
        redraw()
        document.getElementById('removeWhy').focus()
      }
      if (removing) {
        const why = document.getElementById('removeWhy'), ok = document.getElementById('removeOk')
        why.oninput = () => { reason = why.value; ok.disabled = !reason.trim() }
        why.onkeydown = (event) => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); ok.click() } }
        ok.onclick = () => { updateDraft(); takeOut(reason.trim()) }
        document.getElementById('removeNo').onclick = () => { updateDraft(); removing = false; reason = ''; redraw(); document.getElementById('remove-step').focus({ preventScroll: true }) }
      }
      const undo = document.getElementById('undo-remove')
      if (undo) undo.onclick = () => {
        updateDraft()
        const { step, place } = draft.removed.pop()
        selected = Math.min(place, draft.outline.length)
        draft.outline.splice(selected, 0, step)
        changed(`${selected + 1}단계를 되돌렸어요.`, '#save-top')
      }
      document.getElementById('append-step').onclick = () => {
        updateDraft()
        mismatch = null
        leftover = null
        selected = draft.outline.length ? selected + 1 : 0
        draft.outline.splice(selected, 0, blank())
        // 지운 단계를 되돌릴 자리도 새 단계만큼 민다. 마지막에 지운 것부터 되돌린다
        let at = selected
        for (const one of [...draft.removed].reverse()) one.place >= at ? one.place++ : at++
        removing = false
        reason = note = ''
        mark()
        render()
      }
      if (!form) return
      form.addEventListener('input', touched)
      form.addEventListener('change', touched)
      // 칸을 고치고 나오면 작업 설명도 바로 바꿔 보여 준다. 규칙은 내용 확인과 같다
      for (const [name] of STEP_FIELDS) {
        const box = form.elements[name]
        let was = box.value
        box.onchange = () => {
          form.elements.detail.value = changeField({ detail: form.elements.detail.value, [name]: was }, name, box.value.trim()).detail
          was = box.value
        }
      }
      form.elements.caution.oninput = form.elements.quote.oninput = () => {
        document.getElementById('caution-note').hidden = !cautionDiffers({ caution: form.elements.caution.value, quote: form.elements.quote.value })
        const needed = needsDetail(doc, { ...draft.outline[selected], caution: form.elements.caution.value })
        form.elements.detail.required = needed
        document.getElementById('detail-note').hidden = needed
      }
      const fix = document.getElementById('fix-reading')
      if (fix) fix.onclick = () => { updateDraft(); draft.outline[selected].fix_reading = true; redraw(); document.querySelector('#step-editor [name=title]').focus({ preventScroll: true }) }
      if (form.elements.image) form.elements.image.onchange = () => { updateDraft(); redraw() }
      const drawPictures = () => {
        const step = draft.outline[selected]
        document.getElementById('pictures').innerHTML = pictureList(doc, step, step.no_pictures || doc.outline.find((one) => one.id === step.id)?.pictures.length)
        bindPictures(doc, step, (ids, focus) => {
          updateDraft()
          step.pictures = ids
          mark()
          drawPictures()
          document.querySelector(focus)?.focus({ preventScroll: true })
        })
      }
      drawPictures()
      document.querySelectorAll('[data-region]').forEach(button => {
        button.onclick = () => {
          updateDraft()
          const step = draft.outline[selected]
          const asset = doc.assets.find(asset => asset.name === step.image)
          step.roi = asset?.vision?.regions?.[Number(button.dataset.region)] || null
          mark()
          message = step.roi ? '위치를 골랐어요. 원문을 확인한 뒤 저장을 눌러 주세요.' : ''
          failed = false
          redraw()
        }
      })
      form.elements.locator.onchange = () => {
        document.getElementById('step-page').innerHTML = sourcePage(doc, form.elements.locator.value)
        document.getElementById('step-source').textContent =
          doc.sections.find(section => section.locator === form.elements.locator.value)?.text || ''
      }
      // 저장하고 화면의 초안을 서버 값으로 맞춘다 (보던 단계는 그대로)
      const keep = (saved) => {
        reviewState = { ...freshReview(), doc: saved }
        draft = { id: doc.id, revision: saved.revision, outline: structuredClone(saved.outline), solved: [], edited: [], removed: [] }
        unsaved = null
        note = reason = ''
        removing = false
        selected = Math.min(selected, draft.outline.length - 1)
      }
      const fail = (err, run) => {
        mismatch = isMismatch(err) ? { list: err.mismatches, run } : null
        message = mismatch ? '' : friendlyError(err.message)
        failed = true
      }
      const show = () => {
        if (location.hash !== '#/edit') return
        redraw()
        if (message) document.getElementById('edit-message')?.scrollIntoView({ block: 'nearest' })
        if (mismatch) document.getElementById('confirmTitle')?.focus()
        if (leftover) document.getElementById('leftoverTitle')?.focus()
      }
      // 고친 단계를 저장·승인하고 교육 자료를 새로 만든다 (2026-12-21 결정: 직접 수정은 단계 고치고 다시 만들기)
      document.getElementById('rebuild').onclick = async event => {
        updateDraft()
        event.target.disabled = true
        await rebuild()
      }
      async function rebuild() {
        mismatch = null
        if (askLeftover(rebuild)) return
        try {
          keep(await sendDraft())
          keep(await Api.review(doc.id, draft.outline, draft.revision, true, heldSteps(draft.outline).length > 0))
          if (!reviewState.doc.can_make) { failed = false; message = '승인했어요. 영상·퀴즈를 만드는 AI가 아직 연결되지 않아서, 연결되면 만들 수 있어요.'; return show() }
          await Api.generate(doc.id)
          previewState = freshPreview()
          return go('/preview')
        } catch (err) { fail(err, rebuild) }
        show()
      }
      function askLeftover(run) {
        const steps = draft.edited.filter((step) => draft.outline.includes(step) && !draft.solved.includes(step) && openIssues(step).length)
        leftover = steps.length ? { steps, run } : null
        if (leftover) { message = ''; show() }
        return Boolean(leftover)
      }
      form.onsubmit = async event => {
        event.preventDefault()
        updateDraft()
        event.submitter.disabled = true
        await save(null, event.submitter.id === 'save-top')
      }
      // leave: 나가면서 저장할 때 할 일. 저장 전에 물은 것에 답하면 저장하고 이어서 나간다
      // atTop: 위쪽 저장 버튼을 눌렀으면 안내도 그 자리에 보인다
      async function save(leave, atTop = false) {
        mismatch = null
        const again = async () => { await save(leave, atTop); if (leave && !unsaved) leave() }
        if (askLeftover(again)) return
        try {
          const held = draft.solved.some((step) => step.fix_reading && Object.keys(step.holds || {}).length)
          keep(await sendDraft())
          const saved = held && heldSteps(draft.outline).length ? '저장했어요. 판독을 고친 단계의 보류는 남아 있어요. 해결했으면 한 번 더 표시하고 저장해 주세요.' : '저장했어요.'
          if (atTop) note = saved
          message = leave || atTop ? '' : saved
          failed = false
          if (leave) return
        } catch (err) { fail(err, again) }
        show()
      }
      if (leftover) {
        const { steps, run } = leftover
        const answer = (solved) => () => { if (solved) draft.solved.push(...steps); draft.edited = []; leftover = null; run() }
        document.getElementById('leftoverDone').onclick = answer(true)
        document.getElementById('leftoverKeep').onclick = answer(false)
      }
      if (mismatch) {
        const run = mismatch.run
        bindConfirm(mismatch.list, draft.outline, (steps) => { updateDraft(); steps.forEach((st, i) => { draft.outline[i].confirmed = st.confirmed }); mark(); run() },
          () => { mismatch = null; redraw() })
      }
    },
  }
}
