// CVT_HOME_01 매뉴얼 변환 홈
// 화면에 보이는 상태는 4가지: 진행 중 · 확인 필요 · 완료 · 실패. (LLM 담당의 기능이 없거나 AI가 꺼져 있으면 "AI 연결 대기"도 나온다) 데이터와 서버의 상태 값은 더 자세하고, SHOWN에서 합쳐 보여 준다.
// 관리자만 연다. 올린 매뉴얼과 만든 자료는 관리자가 지울 때까지 남는다. 게시한 작업은 "게시 내리기"로 학습 메뉴에서 뺄 수 있다.
// 작업마다 "삭제" 버튼 → 확인 창 → 목록과 학습 메뉴에서 뺀다.
// 서버에 연결하면(LIVE) GET /api/manuals 목록을 보여 주고, 삭제는 DELETE /api/manuals/{id}. 서버는 화면에서만 빼고 학습 기록과 자료는 남긴다.
// 교육 자료를 만드는 중인 지침서는 서버가 409로 거절한다.
// 여러 개 삭제: 작업마다 체크박스, 맨 위 "전체 선택"과 "선택 삭제" → 확인 창 → 하나씩 DELETE. 못 지운 작업은 이유와 함께 알려 주고 체크를 남긴다.
// 대기 중·변환 중이거나 AI를 기다리는 작업이 있으면 5초마다 목록만 다시 불러온다(홈을 떠나면 멈춤).
let homeTimer = null
const homeState = { deleted: [], asking: null, done: '', error: '', remade: [], liveAsk: null, busy: false, selected: [], bulkAsk: null, unpubAsk: null, retrying: null, editAsk: null }
// 개정일로 저절로 붙인 판인가('2026-01-05', '2026-01-05 (2)'). 서버 manuals.auto_version과 같다
const autoVersion = (version, date) => !!date && (version === date || (version.startsWith(date + ' (') && /^ \(\d+\)$/.test(version.slice(date.length))))
// 이름·개정일 고치기 창. editAsk: { id, name, rev, date, videos, typedName, typedDate, error }
const editBox = (m) => `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="editTitle">
        <div class="modal">
          <h2 id="editTitle">이름·개정일 고치기</h2>
          <p class="muted small">지금: <strong>${esc(m.name)}</strong> · 판 ${esc(m.rev)} · 개정일 ${m.date ? esc(m.date) : '없음'}</p>
          <label>매뉴얼 이름<input id="editName" maxlength="120" value="${esc(m.typedName ?? m.name)}" /></label>
          <label>개정일<input id="editDate" type="date" value="${esc(m.typedDate ?? m.date ?? '')}" /></label>
          <p class="muted small">${autoVersion(m.rev, m.date) ? '판은 개정일에 맞춰 바뀌어요. 이름과 개정일이 같은 매뉴얼이 있으면 순번이 붙어요.' : `판 "${esc(m.rev)}"은(는) 직접 적은 것이라 그대로 둬요.`}
            내용 확인·승인, 교육 자료, 직원의 학습 기록과 점수는 그대로 이어져요. 게시 상태도 바뀌지 않아요.</p>
          ${m.videos ? `<div class="notice orange small" role="note">이미 만든 교육 영상 ${m.videos}개는 화면 위쪽에 만들 때의 이름과 판이 그대로 나와요. 여기서 고쳐도 영상은 저절로 다시 만들지 않아요. 새 이름으로 보이게 하려면 교육 자료를 다시 만들어 주세요.</div>` : ''}
          <div class="error" id="editError" role="alert">${esc(m.error || '')}</div>
          <div class="modal-btns"><button class="btn" id="editCancel" data-esc${homeState.busy ? ' disabled' : ''}>취소</button><button class="btn primary" id="editOk"${homeState.busy ? ' disabled' : ''}>${homeState.busy ? '고치는 중…' : '고치기'}</button></div>
        </div>
      </div>`
// 목록 위 도구줄: 전체 선택 · n개 선택 · 선택 삭제
const bulkBar = () => `
  <div class="bulk-bar" id="bulkBar">
    <label class="check bulk-all"><input type="checkbox" id="selAll" /> 전체 선택</label>
    <span class="muted small" id="selCount" aria-live="polite">0개 선택</span>
    <button class="btn danger-line" id="bulkDel" type="button" disabled>선택 삭제</button>
  </div>`
const pickBox = (id, name, on) => `<label class="pick" title="선택"><input type="checkbox" class="pick-in" data-pick="${esc(id)}" aria-label="${esc(name)} 선택"${on ? ' checked' : ''} /></label>`
// 자세한 상태 값 → 화면에 보이는 상태 이름과 색. 서버 값(MANUAL_STATUS)과 예시 데이터 값이 모두 들어 있다.
const DOING = ['진행 중', 'blue'], CHECK = ['확인 필요', 'yellow'], DONE = ['완료', 'green'], FAILED = ['실패', 'red']
const SHOWN = {
  waiting: DOING, converting: DOING, making: DOING,
  llm_wait: ['AI 연결 대기', 'gray'],
  review: CHECK, preview: CHECK, draft: CHECK, needs_review: CHECK,
  ready: DONE, published: DONE, downloaded: DONE,
  approved: ['확인 완료', 'green'],
  failed: FAILED, makefail: FAILED, unreadable: FAILED,
}
// j: { id, name, open, info, status, note, side, action, del } (open: 이름을 누르면 열 화면. info·note·side·버튼은 esc()를 거친 HTML)
const jobRow = (j) => {
  const [label, tone] = SHOWN[j.status] || [esc(j.status), 'gray']
  return `
  <li class="job-row">
    ${pickBox(j.id, j.name, homeState.selected.includes(j.id))}
    <div class="job-name"><strong>${j.open ? `<a href="#${j.open}" data-title="${esc(j.id)}">${esc(j.name)}</a>` : esc(j.name)}</strong><div class="muted small">${j.info}</div>
      ${j.note ? `<div class="small ${j.status === 'llm_wait' ? 'muted' : 'job-note'}">${j.note}</div>` : ''}</div>
    <div class="job-state"><span class="badge ${tone}">${label}</span></div>
    <div class="job-left small">${j.side || ''}</div>
    <div class="job-act">${j.action}</div>
    ${j.del}
  </li>`
}
const jobList = (rows) => `<ul class="job-list">${rows.map(jobRow).join('')}</ul>`
Pages['/home'] = {
  title: '매뉴얼 변환',
  render() {
    // 상태별로 이어서 갈 화면과 버튼 (변환 중에는 이어서 갈 화면이 없다)
    const next = { failed: '/upload', makefail: '/home', review: '/review', preview: '/preview', ready: '/publish', published: '/learn/video' }
    const btn = { failed: '다시 올리기', makefail: '다시 만들기', review: '이어서 하기', preview: '이어서 하기', ready: '게시', published: '학습에서 보기' }
    const jobs = LIVE ? [] : SAMPLE_JOBS.filter((j) => !homeState.deleted.includes(j.id)).map((j) => homeState.remade.includes(j.id) ? { ...j, status: 'making' } : j)
    const rows = jobs.map((j) => ({
      id: j.id, name: j.name, open: next[j.status], info: `${esc(j.rev)} · ${j.date} 올림`, status: j.status, note: j.note,
      side: j.status === 'published' ? `<button class="link unpub" data-unpub="${j.id}" aria-label="${esc(j.name)} 게시 내리기">게시 내리기</button>` : '',
      action: j.status === 'makefail' ? `<button class="btn remake" data-r="${j.id}">다시 만들기</button>`
        : btn[j.status] ? `<a href="#${next[j.status]}" class="btn" data-job="${j.id}">${btn[j.status]}</a>` : '',
      del: `<button class="link del" data-id="${j.id}" aria-label="${esc(j.name)} 삭제">삭제</button>`,
    }))
    const ask = LIVE ? homeState.liveAsk : SAMPLE_JOBS.find((j) => j.id === homeState.asking)
    return `
      ${header()}
      <main class="page">
        <div class="title-row">
          <div>
            <h1>매뉴얼 변환</h1>
            <p class="sub">매뉴얼 PDF로 교육영상과 퀴즈를 만들고, 게시하면 학습 메뉴에서 볼 수 있어요.</p>
          </div>
          <a href="#/upload" class="btn primary big">+ 새 매뉴얼 변환</a>
        </div>
        <div id="serverNote"></div>
        ${homeState.done ? `<div class="notice green small" role="status" id="doneNote">${homeState.done}</div>` : ''}
        ${homeState.error ? `<div class="notice red small" role="alert">${esc(homeState.error)}</div>` : ''}
        ${LIVE || jobs.length ? bulkBar() : ''}
        ${LIVE ? '<div id="jobs"><p class="muted">불러오는 중…</p></div>' : jobs.length ? jobList(rows) : `<div class="empty card"><strong>아직 변환한 매뉴얼이 없어요</strong><p class="muted">PDF를 올리면 여기에서 진행 상태를 볼 수 있어요.</p><a href="#/upload" class="btn primary">+ 새 매뉴얼 변환</a></div>`}
      </main>
      ${homeState.editAsk ? editBox(homeState.editAsk) : homeState.unpubAsk ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="delTitle">
        <div class="modal">
          <h2 id="delTitle">게시를 내릴까요?</h2>
          <p><strong>${esc(homeState.unpubAsk.name)}</strong></p>
          <p class="muted">학습 메뉴에서 바로 빠져요. 지금 퀴즈를 풀고 있는 직원은 제출할 수 없어요. 자료와 학습 기록은 남아서 다시 게시할 수 있어요.</p>
          <div class="modal-btns"><button class="btn" id="delCancel" data-esc>취소</button><button class="btn danger" id="unpubOk">게시 내리기</button></div>
        </div>
      </div>` : homeState.bulkAsk ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="delTitle">
        <div class="modal">
          <h2 id="delTitle">선택한 매뉴얼 ${homeState.bulkAsk.length}개를 삭제할까요?</h2>
          <ul class="bulk-names">${homeState.bulkAsk.map((m) => `<li><strong>${esc(m.name)}</strong> <span class="muted">(${esc(m.rev)})</span></li>`).join('')}</ul>
          <p class="muted">${LIVE ? '목록에서 사라지고, 게시한 ' + MADE_ITEMS + '도 학습 메뉴에서 바로 빠져요. 직원의 학습 기록은 "학습 결과"에 그대로 남아요. 만드는 중인 매뉴얼은 지우지 못하고 남아요. 지운 매뉴얼은 화면에서 되살릴 수 없어요.' : '처리 중인 매뉴얼은 멈추고, 올린 PDF와 만든 자료(' + MADE_ITEMS + ')를 서버에서 바로 지워요. 게시한 자료는 학습 메뉴에서도 사라져요. 지운 뒤에는 되돌릴 수 없어요.'}</p>
          <div class="modal-btns"><button class="btn" id="delCancel" data-esc${homeState.busy ? ' disabled' : ''}>취소</button><button class="btn danger" id="delOk"${homeState.busy ? ' disabled' : ''}>${homeState.busy ? '삭제 중…' : `${homeState.bulkAsk.length}개 삭제`}</button></div>
        </div>
      </div>` : ask ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="delTitle">
        <div class="modal">
          <h2 id="delTitle">이 매뉴얼을 삭제할까요?</h2>
          <p><strong>${esc(ask.name)}</strong> (${esc(ask.rev)})</p>
          <p class="muted">${LIVE ? '목록에서 사라지고, 게시한 ' + MADE_ITEMS + '도 학습 메뉴에서 바로 빠져요. 직원의 학습 기록은 "학습 결과"에 그대로 남아요. 만드는 중이면 끝난 뒤에 지울 수 있어요. 지운 매뉴얼은 화면에서 되살릴 수 없어요.' : `${['converting', 'waiting', 'making'].includes(ask.status) ? '처리를 멈추고 ' : ''}올린 PDF와 만든 자료(${MADE_ITEMS})를 서버에서 바로 지워요.${ask.status === 'published' ? ' 학습 메뉴에서도 사라져요.' : ''} 지운 뒤에는 되돌릴 수 없어요.`}</p>
          <div class="modal-btns"><button class="btn" id="delCancel" data-esc${homeState.busy ? ' disabled' : ''}>취소</button><button class="btn danger" id="delOk"${homeState.busy ? ' disabled' : ''}>${homeState.busy ? '삭제 중…' : '삭제'}</button></div>
        </div>
      </div>` : ''}`
  },
  async mount() {
    bindLogout()
    const rerender = () => {
      if (location.hash !== '#/home') return // 지우는 동안 다른 화면으로 갔으면 그 화면을 덮지 않는다
      document.getElementById('app').innerHTML = Pages['/home'].render()
      document.querySelectorAll('[data-w]').forEach((el) => (el.style.width = el.dataset.w))
      Pages['/home'].mount()
    }
    // 이어서 갈 화면에서 어느 작업인지 알 수 있게 기억한다
    document.querySelectorAll('[data-job], [data-title]').forEach((a) => (a.onclick = () => { const j = SAMPLE_JOBS.find((x) => x.id === (a.dataset.job || a.dataset.title)); if (Store.job?.id !== j.id) reviewState = freshReview(); Store.job = { id: j.id, name: j.name, rev: j.rev } }))
    const askUnpublish = (one) => { Object.assign(homeState, { unpubAsk: one, done: '', error: '' }); rerender() }
    // 게시를 내리면 학습 메뉴에서만 빠지고 만든 자료는 남는다
    document.querySelectorAll('[data-unpub]').forEach((b) => (b.onclick = () => {
      const j = SAMPLE_JOBS.find((x) => x.id === b.dataset.unpub)
      askUnpublish({ id: j.id, name: j.name })
    }))
    const unpub = document.getElementById('unpubOk')
    if (unpub) unpub.onclick = async () => {
      const { id, name } = homeState.unpubAsk
      unpub.disabled = true
      try {
        if (LIVE) await Api.unpublish(id)
        else SAMPLE_JOBS.find((x) => x.id === id).status = 'ready'
        homeState.done = `"${esc(name)}" 게시를 내렸어요. 자료는 남아 있어서 다시 게시할 수 있어요.`
      } catch (err) { homeState.error = err.message }
      homeState.unpubAsk = null
      if (location.hash === '#/home') rerender()
    }
    document.querySelectorAll('.remake').forEach((b) => (b.onclick = () => { homeState.remade.push(b.dataset.r); homeState.done = '실패한 장면만 다시 만들고 있어요.'; rerender() }))
    document.querySelectorAll('.del').forEach((b) => (b.onclick = () => { homeState.asking = b.dataset.id; homeState.done = ''; rerender() }))
    // 체크박스: 고를 때마다 도구줄(전체 선택 상태, 개수, 선택 삭제 버튼)을 맞춘다. 다시 그리지 않아 초점이 그대로 남는다.
    const names = {}
    const syncBulk = () => {
      const boxes = [...document.querySelectorAll('.pick-in')]
      const n = boxes.filter((x) => x.checked).length
      const all = document.getElementById('selAll'), cnt = document.getElementById('selCount'), del = document.getElementById('bulkDel')
      if (!all) return
      all.disabled = !boxes.length; all.checked = !!boxes.length && n === boxes.length; all.indeterminate = n > 0 && n < boxes.length
      cnt.textContent = `${n}개 선택`
      del.disabled = !n; del.textContent = n ? `선택 삭제 (${n})` : '선택 삭제'
    }
    const bindPicks = () => {
      document.querySelectorAll('.pick-in').forEach((x) => (x.onchange = () => {
        const id = x.dataset.pick
        homeState.selected = x.checked ? [...new Set([...homeState.selected, id])] : homeState.selected.filter((s) => s !== id)
        syncBulk()
      }))
      syncBulk()
    }
    const selAll = document.getElementById('selAll')
    if (selAll) selAll.onchange = () => {
      const boxes = [...document.querySelectorAll('.pick-in')]
      boxes.forEach((x) => (x.checked = selAll.checked))
      homeState.selected = selAll.checked ? boxes.map((x) => x.dataset.pick) : []
      syncBulk()
    }
    const bulkDel = document.getElementById('bulkDel')
    if (bulkDel) bulkDel.onclick = () => {
      if (!homeState.selected.length) return
      homeState.bulkAsk = homeState.selected.map((id) => names[id] || { id, name: id, rev: '' })
      homeState.done = ''; homeState.error = ''; rerender()
    }
    if (!LIVE) { SAMPLE_JOBS.forEach((j) => (names[j.id] = { id: j.id, name: j.name, rev: j.rev })); homeState.selected = homeState.selected.filter((id) => !homeState.deleted.includes(id)); bindPicks() }
    const c = document.getElementById('delCancel'); if (c) { c.onclick = () => { homeState.asking = null; homeState.liveAsk = null; homeState.bulkAsk = null; homeState.unpubAsk = null; homeState.editAsk = null; rerender() }; c.focus() }
    const ok = document.getElementById('delOk')
    if (ok && homeState.bulkAsk) ok.onclick = async () => {
      const list = homeState.bulkAsk
      if (!LIVE) {
        list.forEach((m) => homeState.deleted.push(m.id))
        homeState.selected = []; homeState.bulkAsk = null; homeState.error = ''
        homeState.done = `매뉴얼 ${list.length}개를 삭제했어요.`; rerender(); return
      }
      homeState.busy = true; rerender()
      const fails = []; let gone = 0
      for (const [i, m] of list.entries()) {
        const b = document.getElementById('delOk'); if (b) b.textContent = `삭제 중… (${i + 1}/${list.length})`
        try {
          await Api.removeManual(m.id); gone++
          if (Store.job && Store.job.id === m.id) Store.job = null
        } catch (err) { fails.push({ ...m, why: err.message }) }
      }
      homeState.selected = fails.map((f) => f.id)
      homeState.done = gone ? `매뉴얼 ${gone}개를 삭제했어요.` : ''
      homeState.error = fails.length ? `${fails.length}개는 지우지 못했어요. 지우지 못한 매뉴얼은 체크가 남아 있어요. ${fails.map((f) => `"${f.name}": ${f.why}`).join(' / ')}` : ''
      homeState.busy = false; homeState.bulkAsk = null; rerender()
    }
    else if (ok && LIVE) ok.onclick = async () => {
      const m = homeState.liveAsk
      homeState.busy = true; rerender()
      try {
        await Api.removeManual(m.id)
        if (Store.job && Store.job.id === m.id) Store.job = null
        homeState.done = `매뉴얼을 삭제했어요: ${esc(m.name)}`; homeState.error = ''
      } catch (err) {
        homeState.error = err.message
      }
      homeState.busy = false; homeState.asking = null; homeState.liveAsk = null; rerender()
    }
    else if (ok) ok.onclick = () => {
      const j = SAMPLE_JOBS.find((x) => x.id === homeState.asking)
      homeState.deleted.push(j.id); homeState.asking = null; homeState.done = `매뉴얼을 삭제했어요: ${j.name}`; rerender()
    }
    // 이름·개정일 고치기: 적던 값은 다시 그려도 남긴다. 이름이 비었거나 날짜가 잘못되면 보내지 않는다
    const editName = document.getElementById('editName'), editDate = document.getElementById('editDate')
    if (homeState.editAsk && editName) {
      const m = homeState.editAsk
      editName.oninput = () => (m.typedName = editName.value)
      editDate.oninput = () => (m.typedDate = editDate.value)
      document.getElementById('editCancel').onclick = () => { homeState.editAsk = null; rerender() }
      if (!homeState.busy) editName.focus()
      document.getElementById('editOk').onclick = async () => {
        const name = editName.value.trim().replace(/\s+/g, ' '), date = editDate.value
        const say = (text) => { m.error = text; document.getElementById('editError').textContent = text }
        if (!name) return say('매뉴얼 이름을 적어 주세요.')
        if (editDate.validity.badInput || !realDate(date)) return say('개정일이 올바른 날짜가 아니에요. 달력에서 다시 골라 주세요.')
        homeState.busy = true; m.error = ''; rerender()
        try {
          const r = await Api.editManual(m.id, name, date)
          if (Store.job?.id === m.id) Store.job = { ...Store.job, name: r.process, rev: r.version }
          const changed = [r.old.process !== r.process && `이름 "${esc(r.old.process)}" → "${esc(r.process)}"`,
            r.old.revision_date !== r.revision_date && `개정일 ${esc(r.old.revision_date || '없음')} → ${esc(r.revision_date)}`,
            r.old.version !== r.version && `판 ${esc(r.old.version)} → ${esc(r.version)}`].filter(Boolean)
          homeState.done = (changed.length ? `고쳤어요: ${changed.join(', ')}.` : '바뀐 것이 없어요.')
            + (r.version_kept && r.old.revision_date !== r.revision_date ? ` 판 "${esc(r.version)}"은(는) 직접 적은 것이라 그대로 두었어요.` : '')
            + (r.videos && changed.length ? `<br>이미 만든 교육 영상 ${r.videos}개는 화면 위쪽에 만들 때의 이름과 판이 그대로 나와요(고치기 전 값: ${esc(r.old.process)} ${esc(r.old.version)}). 새 이름으로 보이게 하려면 교육 자료를 다시 만들어 주세요.` : '')
            + (r.same_name_published ? `<br>이름이 같은 다른 매뉴얼의 자료가 게시 중이에요. 그 자료는 그대로 두었어요.` : '')
          homeState.error = ''; homeState.editAsk = null
        } catch (err) { m.error = err.message }
        homeState.busy = false
        if (location.hash === '#/home') rerender()
      }
    }
    if (!LIVE) return
    // 실제 목록: GET /api/manuals
    clearTimeout(homeTimer)
    const box = document.getElementById('jobs')
    let shown = null
    let llm = null, autoDelete = ''
    // 목록 위의 안내. 자동 삭제 안내가 먼저이고, 그다음이 AI를 지금 쓸 수 없다는 안내다
    const showNote = () => {
      const note = document.getElementById('serverNote')
      if (autoDelete || !llm || (!llm.problem && llm.connected && llm.content)) { note.innerHTML = autoDelete; return }
      note.innerHTML = `<div class="notice ${llm.problem ? 'orange' : 'blue'} small" id="llmNote" ${llm.problem ? 'role="status"' : ''}>${llm.problem ? esc(llm.problem.replace('매뉴얼 변환에서 ', '아래 목록에서 '))
        : llm.connected ? '<b>영상·퀴즈 만들기는 아직 연결되지 않았어요.</b> 매뉴얼 정리와 내용 확인까지 할 수 있고, 연결되면 이어서 만들 수 있어요.'
        : '<b>AI 연결 대기 중이에요.</b> 올린 PDF는 저장해 두고, AI가 연결되면 이어서 정리해요.'}
        ${llm.sample && llm.problem ? '예시 자료는 AI가 없어도 써 볼 수 있어요. <button class="link" id="addSample">예시 자료 넣기</button>' : llm.sample ? '그 전에는 예시 자료로 내용 확인부터 게시, 학습까지 해 볼 수 있어요. <button class="link" id="addSample">예시 자료 넣기</button>' : ''}</div>`
      const add = document.getElementById('addSample')
      if (add) add.onclick = async () => {
        add.disabled = true; homeState.done = ''; homeState.error = ''
        try { await Api.addSample(); homeState.done = '예시 자료를 넣었어요. "이어서 하기"를 눌러 보세요.' } catch (err) { homeState.error = err.message }
        if (location.hash === '#/home') rerender()
      }
    }
    const load = async () => {
      let rows, made
      try {
        const [list, courses] = await Promise.all([Api.manuals(), Api.courses().catch(() => [])])
        rows = list
        // 지침서마다 가장 최근에 만든 자료(목록의 첫 번째)와 게시 중인 자료
        made = (m) => {
          const last = courses.find((c) => c.manual === m.id)
          // 위치를 반영해 영상만 다시 만드는 중이거나 실패했으면 원래 자료(검토 중·게시 중)를 그대로 보여 준다
          const source = last?.source && ['generating', 'failed'].includes(last.status) && courses.find((c) => c.id === last.source && ['review', 'published'].includes(c.status))
          return { last: source || last, remake: source ? last : null, live: courses.find((c) => c.manual === m.id && c.status === 'published'),
            videos: courses.filter((c) => c.manual === m.id && ['review', 'published', 'replaced'].includes(c.status)).length }
        }
      } catch (err) {
        if (!document.body.contains(box)) return
        // 처음 불러오기에 실패했을 때만 알린다. 보던 목록이 있으면 그대로 두고 다음 차례에 다시 시도한다.
        if (shown === null) box.innerHTML = `<p class="error">${esc(err.message)}</p>`
        else homeTimer = setTimeout(load, 5000)
        return
      }
      if (!document.body.contains(box)) return
      if (rows.some((m) => MANUAL_STATUS[m.status]?.wait || m.status === 'llm_wait' || made(m).last?.status === 'generating' || made(m).remake?.status === 'generating')) homeTimer = setTimeout(load, 5000)
      // 화면은 "지울 때까지 남는다"인데 서버는 아직 7일 뒤 지울 수 있어서 숨기지 않고 알린다
      autoDelete = rows.some((m) => m.auto_delete) ? '<div class="notice orange small" role="alert"><b>올린 지 7일이 지나면 자동으로 지우게 되어 있어요.</b> 계속 두려면 서버 담당자에게 WISYNC_AUTO_DELETE를 0으로 바꿔 달라고 해 주세요.</div>' : ''
      showNote()
      Api.llm().then((state) => { llm = state; if (document.body.contains(box)) showNote() }, () => {}) // AI가 꺼져 있으면 답이 늦으므로 목록은 먼저 보여 준다
      // 다시 정리하기가 끝났으면(또 실패했거나 됐거나) "정리하고 있어요"를 지운다
      const again = homeState.retrying && rows.find((m) => m.id === homeState.retrying)
      if (homeState.retrying && !MANUAL_STATUS[again?.status]?.wait) {
        homeState.retrying = null
        homeState.done = ''
        document.getElementById('doneNote')?.remove()
      }
      rows.forEach((m) => (names[m.id] = { id: m.id, name: m.process, rev: m.version, date: m.revision_date || '', videos: made(m).videos }))
      const html = rows.length ? jobList(rows.map((m) => {
        const { last, live, remake } = made(m)
        const remakeNote = remake ? (remake.status === 'failed' ? `위치를 반영한 새 영상을 만들지 못했어요. 지금 자료는 그대로예요. ${remake.error || ''}`.trim() : '위치를 반영한 새 영상을 만드는 중이에요. 지금 자료는 그대로예요.') : ''
        // 승인한 뒤에는 만든 자료의 상태를 보여 준다
        const course = m.status !== 'approved' ? null : !last ? { status: 'approved', next: '/review', ...(m.can_make ? { btn: '교육 자료 만들기' } : { btn: '내용 보기', done: '영상·퀴즈를 만드는 AI가 연결되면 교육 자료를 만들 수 있어요.' }) } : {
          generating: { status: 'making', next: '/preview', btn: '진행 보기' },
          review: { status: 'preview', next: '/preview', btn: '이어서 하기' },
          failed: { status: 'makefail', next: '/review', btn: '다시 만들기', note: last.error },
          published: { status: 'published', next: '/learn/video', btn: '학습에서 보기', see: '/preview' },
        }[last.status]
        if (course && remakeNote) course.note = remakeNote
        const st = course || MANUAL_STATUS[m.status] || { next: '/review', btn: '열기' }
        return {
          id: m.id, name: m.process, open: st.wait || ['llm_wait', 'unreadable'].includes(m.status) ? '' : st.see || st.next, status: course ? course.status : m.status,
          info: `${esc(m.version)} · ${m.revision_date ? '개정일 ' + esc(m.revision_date) : ymd(m.created)} · ${esc(m.filename)}${course?.done || m.progress ? `<br>${course?.done || esc(m.progress)}` : ''}`,
          note: esc(m.status === 'unreadable' ? m.error : m.status === 'llm_wait' ? 'AI가 켜지면 저절로 이어서 정리해요. 다시 올리지 않아도 돼요.' : course?.note || ''),
          side: (live ? `<button class="link unpub" data-unpub-live="${esc(live.id)}" data-name="${esc(m.process)}" aria-label="${esc(m.process)} 게시 내리기">게시 내리기</button>` : '')
            + (m.status === 'unreadable' ? `<a class="link" href="#/upload" aria-label="${esc(m.process)} 새 파일로 올리기">새 파일로 올리기</a>` : '')
            + (st.see ? `<a class="link" href="#${st.see}" data-see="${esc(m.id)}" aria-label="${esc(m.process)} 미리보기">미리보기</a>` : '')
            + `<button class="link" type="button" data-edit="${esc(m.id)}" aria-label="${esc(m.process)} 이름·개정일 고치기">이름·개정일 고치기</button>`,
          action: st.wait || m.status === 'llm_wait' ? '' : m.status === 'unreadable'
            ? `<button class="btn" type="button" data-retry="${esc(m.id)}" aria-label="${esc(m.process)} 다시 시도">다시 시도</button>` : `<a href="#${st.next}" class="btn" data-id="${esc(m.id)}">${st.btn}</a>`,
          del: `<button class="link del-live" data-del="${esc(m.id)}" aria-label="${esc(m.process)} 삭제">삭제</button>`,
        }
      })) : '<p class="muted">아직 올린 매뉴얼이 없어요. 오른쪽 위 버튼으로 시작해 주세요.</p>'
      if (html === shown) return
      shown = html
      // 목록을 바꿔 그려도 키보드 초점은 같은 버튼에 남긴다
      const focused = box.contains(document.activeElement) ? document.activeElement : null
      const mark = focused && ['data-pick', 'data-id', 'data-del', 'data-title', 'data-see', 'data-edit'].find((name) => focused.hasAttribute(name))
      box.innerHTML = html
      if (mark) box.querySelector(`[${mark}="${CSS.escape(focused.getAttribute(mark))}"]`)?.focus()
      homeState.selected = homeState.selected.filter((id) => names[id])
      bindPicks()
      box.querySelectorAll('[data-edit]').forEach((b) => (b.onclick = () => {
        homeState.editAsk = { ...names[b.dataset.edit] }
        homeState.done = ''; homeState.error = ''; rerender()
      }))
      box.querySelectorAll('[data-unpub-live]').forEach((b) => (b.onclick = () => askUnpublish({ id: b.dataset.unpubLive, name: b.dataset.name })))
      // 읽기 실패: 다시 올리지 않고 저장된 PDF로 다시 정리한다
      box.querySelectorAll('[data-retry]').forEach((b) => (b.onclick = async () => {
        b.disabled = true
        homeState.done = ''; homeState.error = ''
        try {
          await Api.retryManual(b.dataset.retry)
          homeState.retrying = b.dataset.retry
          homeState.done = `"${esc(names[b.dataset.retry].name)}"을(를) 다시 정리하고 있어요.`
        } catch (err) { homeState.error = err.message }
        if (location.hash === '#/home') rerender()
      }))
      box.querySelectorAll('[data-del]').forEach((b) => {
        const m = rows.find((r) => r.id === b.dataset.del)
        b.onclick = () => {
          homeState.asking = m.id; homeState.liveAsk = { id: m.id, name: m.process, rev: m.version }
          homeState.done = ''; homeState.error = ''; rerender()
        }
      })
      box.querySelectorAll('a[data-id], a[data-title], a[data-see]').forEach((a) => {
        const m = rows.find((r) => r.id === (a.dataset.id || a.dataset.title || a.dataset.see))
        a.onclick = () => {
          Store.job = { id: m.id, name: m.process, rev: m.version }
          reviewState = freshReview()
          previewState = freshPreview()
        }
      })
    }
    await load()
  },
}
