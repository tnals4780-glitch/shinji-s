// CVT_HOME_01 변환 작업 홈
// 상태 9가지: 대기 중 · 변환 중 · 변환 실패 · 확인할 항목 n개 · 생성 중 · 생성 실패 · 미리보기 중 · 다운로드 대기 · 다운로드함
// 작업마다 삭제까지 남은 날을 보여 주고, 확인 중인 작업은 7일 연장(한 번)을 할 수 있다. 이메일 인증 전에는 새 변환이 잠긴다.
// 작업마다 "삭제" 버튼 → 확인 창 → 원본 PDF와 만든 자료를 서버에서 바로 지운다.
// 서버에 연결하면(LIVE) GET /api/manuals 목록을 보여 주고, 삭제는 DELETE /api/manuals/{id}로 지침서·교육영상·학습 기록·파일을 함께 지운다.
// 교육 자료를 만드는 중인 지침서는 서버가 409로 거절한다.
// 여러 개 삭제: 작업마다 체크박스, 맨 위 "전체 선택"과 "선택 삭제" → 확인 창 → 하나씩 DELETE. 못 지운 작업은 이유와 함께 알려 주고 체크를 남긴다.
// 대기 중·변환 중인 작업이 있으면 5초마다 목록만 다시 불러온다(홈을 떠나면 멈춤).
let homeTimer = null
const homeState = { deleted: [], asking: null, done: '', error: '', extended: [], remade: [], liveAsk: null, busy: false, selected: [], bulkAsk: null }
// 목록 위 도구줄: 전체 선택 · n개 선택 · 선택 삭제
const bulkBar = () => `
  <div class="bulk-bar" id="bulkBar">
    <label class="check bulk-all"><input type="checkbox" id="selAll" /> 전체 선택</label>
    <span class="muted small" id="selCount" aria-live="polite">0개 선택</span>
    <button class="btn danger-line" id="bulkDel" type="button" disabled>선택 삭제</button>
  </div>`
const pickBox = (id, name, on) => `<label class="pick" title="선택"><input type="checkbox" class="pick-in" data-pick="${esc(id)}" aria-label="${esc(name)} 선택"${on ? ' checked' : ''} /></label>`
Pages['/home'] = {
  title: '변환 작업',
  render() {
    // 상태별로 이어서 갈 화면과 버튼 (변환 중에는 이어서 갈 화면이 없다)
    const next = { failed: '/upload', makefail: '/home', review: '/review', preview: '/preview', ready: '/download', downloaded: '/download' }
    const tone = { waiting: 'blue', making: 'blue', converting: 'blue', failed: 'red', makefail: 'red', review: 'yellow', preview: 'purple', ready: 'green', downloaded: 'gray' }
    const btn = { failed: '다시 올리기', makefail: '다시 만들기', review: '이어서 하기', preview: '이어서 하기', ready: '다운로드', downloaded: '다시 받기' }
    const jobs = LIVE ? [] : SAMPLE_JOBS.filter((j) => !homeState.deleted.includes(j.id)).map((j) => homeState.remade.includes(j.id) ? { ...j, status: 'making', label: '생성 중 · 다시 만드는 중', note: '실패한 장면만 다시 만들어요' } : j)
    const unverified = !LIVE && (Store.company || {}).verified === false
    const leftText = (j) => { const d = j.left + (homeState.extended.includes(j.id) ? 7 : 0); return d <= 1 ? '<b class="del-soon">내일 자동 삭제</b>' : `${d}일 뒤 자동 삭제` }
    const ask = LIVE ? homeState.liveAsk : SAMPLE_JOBS.find((j) => j.id === homeState.asking)
    return `
      ${header()}
      <main class="page">
        <div class="title-row">
          <div>
            <h1>변환 작업</h1>
            <p class="sub">작업지침서 PDF를 올리면 교육 ${MADE_ITEMS}가 든 오프라인 HTML 묶음으로 바꿔 드려요.</p>
          </div>
          ${unverified ? '<span class="btn primary big" aria-disabled="true" id="newLocked">🔒 새 매뉴얼 변환</span>' : '<a href="#/upload" class="btn primary big">+ 새 매뉴얼 변환</a>'}
        </div>
        ${unverified ? '<div class="notice orange small" id="verifyBox">이메일 인증을 마쳐야 매뉴얼을 올릴 수 있어요. 인증 링크는 24시간 동안 쓸 수 있어요. · <button class="link" id="resend">인증 메일 다시 보내기</button> · <a href="#/verify">이메일 인증 화면 열기</a></div>' : ''}
        ${noStoreBanner()}
        ${homeState.done ? `<div class="notice green small" role="status">${homeState.done}</div>` : ''}
        ${homeState.error ? `<div class="notice red small" role="alert">${esc(homeState.error)}</div>` : ''}
        ${LIVE || jobs.length ? bulkBar() : ''}
        ${LIVE ? '<ul class="list" id="jobs"><li class="list-row muted">불러오는 중…</li></ul>' : jobs.length ? `<ul class="list">
          ${jobs.map((j) => `
            <li class="list-row job-${j.status}">
              ${pickBox(j.id, j.name, homeState.selected.includes(j.id))}
              <span class="doc-icon">📄</span>
              <div class="grow"><strong>${j.name}</strong><div class="muted">${j.rev} · ${j.date}${j.left != null ? ` 올림 · <span class="left-days">${leftText(j)}</span>` : ''}</div>
                ${j.status === 'converting' ? '<div class="mini-bar"><div data-w="45%"></div></div>' : j.status === 'making' ? '<div class="mini-bar"><div data-w="60%"></div></div>' : ''}
                ${j.note ? `<div class="muted small job-note">${j.note}</div>` : ''}</div>
              <span class="badge ${tone[j.status]}">${j.label}</span>
              ${j.status === 'makefail' ? '' : btn[j.status] ? `<a href="#${next[j.status]}" class="btn ${['ready', 'downloaded'].includes(j.status) ? '' : 'primary'}">${btn[j.status]}</a>` : `<span class="btn ghost-wait" aria-disabled="true">${j.status === 'waiting' ? '대기 중…' : j.status === 'making' ? '생성 중…' : '변환 중…'}</span>`}
              ${j.status === 'review' && j.left <= 1 && !homeState.extended.includes(j.id) ? `<button class="link ext" data-x="${j.id}">7일 연장</button>` : ''}
              ${j.status === 'makefail' ? `<button class="btn primary remake" data-r="${j.id}">다시 만들기</button>` : ''}
              <button class="link del" data-id="${j.id}" aria-label="${j.name} 삭제">삭제</button>
            </li>`).join('')}
        </ul>` : `<div class="empty card"><strong>아직 변환한 매뉴얼이 없어요</strong><p class="muted">PDF를 올리면 여기에서 진행 상태를 볼 수 있어요.</p><a href="#/upload" class="btn primary">+ 새 매뉴얼 변환</a></div>`}
        ${`<p class="muted small">올린 날부터 7일 안에 받지 않으면 삭제, 받으면 받은 날부터 7일 뒤 삭제(최대 14일)예요(실패·확인 중 포함). 지워지면 목록에서 사라져요. "다시 받기"로는 기간이 늘지 않고, 확인 중인 작업만 삭제 전에 한 번 7일 연장할 수 있어요. 기다리지 않고 지우려면 "삭제"를 누르세요. 여러 개는 체크한 뒤 "선택 삭제"로 한 번에 지울 수 있어요.</p>`}
      </main>
      ${homeState.bulkAsk ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="delTitle">
        <div class="modal">
          <h2 id="delTitle">선택한 ${homeState.bulkAsk.length}개 작업을 삭제할까요?</h2>
          <ul class="bulk-names">${homeState.bulkAsk.map((m) => `<li><strong>${esc(m.name)}</strong> <span class="muted">(${esc(m.rev)})</span></li>`).join('')}</ul>
          <p class="muted">${LIVE ? '올린 지침서와 이 지침서로 만든 교육 자료(' + MADE_ITEMS + '), 작업자 학습 기록, 게시 요청을 서버에서 바로 지워요. 교육 자료를 만드는 중인 작업은 지우지 못하고 남아요. 지운 뒤에는 되돌릴 수 없어요.' : '처리 중인 작업은 멈추고, 올린 PDF와 만든 자료(' + MADE_ITEMS + ')를 서버에서 바로 지워요. 지운 뒤에는 되돌리거나 다시 받을 수 없어요.'}</p>
          <div class="modal-btns"><button class="btn" id="delCancel">취소</button><button class="btn danger" id="delOk"${homeState.busy ? ' disabled' : ''}>${homeState.busy ? '삭제 중…' : `${homeState.bulkAsk.length}개 삭제`}</button></div>
        </div>
      </div>` : ask ? `
      <div class="modal-back" role="dialog" aria-modal="true" aria-labelledby="delTitle">
        <div class="modal">
          <h2 id="delTitle">이 작업을 삭제할까요?</h2>
          <p><strong>${esc(ask.name)}</strong> (${esc(ask.rev)})</p>
          <p class="muted">${LIVE ? '올린 지침서와 이 지침서로 만든 교육 자료(' + MADE_ITEMS + '), 작업자 학습 기록, 게시 요청을 서버에서 바로 지워요. 교육 자료를 만드는 중이면 끝난 뒤에 지울 수 있어요. 지운 뒤에는 되돌릴 수 없어요.' : `${['converting', 'waiting', 'making'].includes(ask.status) ? '처리를 멈추고 ' : ''}올린 PDF와 만든 자료(${MADE_ITEMS})를 서버에서 바로 지워요. 지운 뒤에는 되돌리거나 다시 받을 수 없어요.`}</p>
          <div class="modal-btns"><button class="btn" id="delCancel">취소</button><button class="btn danger" id="delOk"${homeState.busy ? ' disabled' : ''}>${homeState.busy ? '삭제 중…' : '삭제'}</button></div>
        </div>
      </div>` : ''}`
  },
  async mount() {
    bindLogout()
    const rerender = () => {
      document.getElementById('app').innerHTML = Pages['/home'].render()
      document.querySelectorAll('[data-w]').forEach((el) => (el.style.width = el.dataset.w))
      Pages['/home'].mount()
    }
    document.querySelectorAll('.ext').forEach((b) => (b.onclick = () => { homeState.extended.push(b.dataset.x); homeState.done = '7일 연장했어요. 연장은 한 번만 할 수 있어요.'; rerender() }))
    document.querySelectorAll('.remake').forEach((b) => (b.onclick = () => { homeState.remade.push(b.dataset.r); homeState.done = '실패한 장면만 다시 만들고 있어요.'; rerender() }))
    const rs = document.getElementById('resend'); if (rs) rs.onclick = () => { homeState.done = '인증 메일을 다시 보냈어요.'; rerender() }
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
    const c = document.getElementById('delCancel'); if (c) { c.onclick = () => { homeState.asking = null; homeState.liveAsk = null; homeState.bulkAsk = null; rerender() }; c.focus() }
    const ok = document.getElementById('delOk')
    if (ok && homeState.bulkAsk) ok.onclick = async () => {
      const list = homeState.bulkAsk
      if (!LIVE) {
        list.forEach((m) => homeState.deleted.push(m.id))
        homeState.selected = []; homeState.bulkAsk = null; homeState.error = ''
        homeState.done = `${list.length}개 작업을 삭제했어요.`; rerender(); return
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
      homeState.done = gone ? `${gone}개 작업을 삭제했어요.` : ''
      homeState.error = fails.length ? `${fails.length}개는 지우지 못했어요. 지우지 못한 작업은 체크가 남아 있어요. ${fails.map((f) => `"${f.name}": ${f.why}`).join(' / ')}` : ''
      homeState.busy = false; homeState.bulkAsk = null; rerender()
    }
    else if (ok && LIVE) ok.onclick = async () => {
      const m = homeState.liveAsk
      homeState.busy = true; rerender()
      try {
        await Api.removeManual(m.id)
        if (Store.job && Store.job.id === m.id) Store.job = null
        homeState.done = `"${esc(m.name)}" 작업을 삭제했어요.`; homeState.error = ''
      } catch (err) {
        homeState.error = err.message
      }
      homeState.busy = false; homeState.asking = null; homeState.liveAsk = null; rerender()
    }
    else if (ok) ok.onclick = () => {
      const j = SAMPLE_JOBS.find((x) => x.id === homeState.asking)
      homeState.deleted.push(j.id); homeState.asking = null; homeState.done = `"${j.name}" 작업을 삭제했어요.`; rerender()
    }
    if (!LIVE) return
    // 실제 목록: GET /api/manuals
    clearTimeout(homeTimer)
    const box = document.getElementById('jobs')
    let shown = null
    const load = async () => {
      let rows
      try { rows = await Api.manuals() } catch (err) {
        if (!document.body.contains(box)) return
        // 처음 불러오기에 실패했을 때만 알린다. 보던 목록이 있으면 그대로 두고 다음 차례에 다시 시도한다.
        if (shown === null) box.innerHTML = `<li class="list-row"><span class="error">${esc(err.message)}</span></li>`
        else homeTimer = setTimeout(load, 5000)
        return
      }
      if (!document.body.contains(box)) return
      if (rows.some((m) => MANUAL_STATUS[m.status]?.wait)) homeTimer = setTimeout(load, 5000)
      rows.forEach((m) => (names[m.id] = { id: m.id, name: m.process, rev: m.version }))
      const html = rows.length ? rows.map((m) => {
        const st = MANUAL_STATUS[m.status] || { label: m.status, tone: 'gray', next: '/review', btn: '열기' }
        return `
          <li class="list-row${m.status === 'unreadable' ? ' job-failed' : ''}">
            ${pickBox(m.id, m.process, homeState.selected.includes(m.id))}
            <span class="doc-icon">📄</span>
            <div class="grow"><strong>${esc(m.process)}</strong><div class="muted">${esc(m.version)} · ${m.revision_date ? '개정일 ' + esc(m.revision_date) : ymd(m.created)} · ${esc(m.filename)} · <span class="left-days">${leftLabel(m)}</span></div>
              ${m.status === 'unreadable' && m.error ? `<div class="muted small job-note">${esc(m.error)}</div>` : ''}</div>
            <span class="badge ${st.tone}">${esc(manualLabel(m))}</span>
            ${st.wait ? `<span class="btn ghost-wait" aria-disabled="true">${st.wait}</span>`
              : `<a href="#${st.next}" class="btn ${st.next === '/upload' ? '' : 'primary'}" data-id="${esc(m.id)}">${st.btn}</a>`}
            ${m.can_extend && m.days_left <= 1 ? `<button class="link ext-live" data-ext="${esc(m.id)}">7일 연장</button>` : ''}
            <button class="link del-live" data-del="${esc(m.id)}" aria-label="${esc(m.process)} 삭제">삭제</button>
          </li>`
      }).join('') : '<li class="list-row muted">아직 올린 매뉴얼이 없어요. 오른쪽 위 버튼으로 시작해 주세요.</li>'
      if (html === shown) return
      shown = html
      // 목록을 바꿔 그려도 키보드 초점은 같은 버튼에 남긴다
      const focused = box.contains(document.activeElement) ? document.activeElement : null
      const mark = focused && ['data-pick', 'data-id', 'data-ext', 'data-del'].find((name) => focused.hasAttribute(name))
      box.innerHTML = html
      if (mark) box.querySelector(`[${mark}="${CSS.escape(focused.getAttribute(mark))}"]`)?.focus()
      homeState.selected = homeState.selected.filter((id) => names[id])
      bindPicks()
      box.querySelectorAll('[data-ext]').forEach((b) => (b.onclick = async () => {
        b.disabled = true
        try {
          await Api.extend(b.dataset.ext)
          homeState.done = '7일 연장했어요. 연장은 한 번만 할 수 있어요.'; homeState.error = ''
        } catch (err) { homeState.done = ''; homeState.error = err.message }
        rerender()
      }))
      box.querySelectorAll('[data-del]').forEach((b) => {
        const m = rows.find((r) => r.id === b.dataset.del)
        b.onclick = () => {
          homeState.asking = m.id; homeState.liveAsk = { id: m.id, name: m.process, rev: m.version }
          homeState.done = ''; homeState.error = ''; rerender()
        }
      })
      box.querySelectorAll('[data-id]').forEach((a) => {
        const m = rows.find((r) => r.id === a.dataset.id)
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
