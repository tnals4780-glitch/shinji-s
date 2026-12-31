// CVT_UPLOAD_01 매뉴얼 업로드
let uploadDraft = {} // 올리기 전에 다른 화면에 다녀와도 적던 내용과 고른 파일이 남는다. 올리면 비운다
let reading = null // PDF에서 이름·개정일을 읽는 중이면 { file, controller }. 다른 PDF를 고르면 끊고 그 답은 버린다
let readingDone = null // 읽기가 끝나면 지금 화면을 새로 그리는 함수(화면이 바뀌면 바뀐다)
let sending = null // PDF를 보내는 중이면 { part: 보낸 양(0~1) }. 다른 화면에 다녀와도 두 번 올리지 않게 한다
Pages['/upload'] = {
  title: '매뉴얼 업로드',
  render() {
    return `
      ${header()}
      <main class="page">
        ${steps(0)}
        <h1>매뉴얼 업로드</h1>
        <p class="sub">PDF를 고르면 매뉴얼 이름과 개정일을 PDF에서 찾아요. 찾지 못한 것만 입력하면 내용 정리가 시작돼요.</p>
        <div id="aiNote"></div>
        <div class="two-col">
          <div class="form">
            <label class="drop" id="drop">
              <input type="file" id="file" accept="application/pdf" class="hidden-file" aria-label="PDF 고르기" />
              <span id="dropText">PDF를 끌어 놓거나 눌러서 고르세요<br />
                <span class="muted small">PDF(스캔도 가능) · 50MB·500쪽 이하</span></span>
            </label>
            <button class="link small" id="clearFile" hidden>고른 PDF 빼기</button>
          </div>
          <div class="card form">
            <div id="nameField">
              <label>매뉴얼 이름<input id="name" placeholder="예: 판넬 조립 작업지침서" maxlength="120" /></label>
              <p id="nameFound" hidden></p>
              <p class="muted small" id="nameNote" role="status"></p>
            </div>
            <div id="dateField">
              <label>개정일<input id="date" type="date" /></label>
              <p id="dateFound" hidden></p>
              <p class="muted small" id="dateNote" role="status"></p>
            </div>
            <div class="notice orange small" id="sameRev" role="status" hidden>이름과 개정일이 같은 매뉴얼이 있어요.
              <div id="sameInfo"></div>
              <button class="link" id="newAnyway">기존 자료를 그대로 두고 새로 올리기</button>
            </div>
            <div class="error" id="error"></div>
            <button class="btn primary big" id="submit" disabled>업로드하고 정리 시작</button>
            <p class="muted small" id="needHint" role="status"></p>
            <p class="muted small" id="afterHint">개정일이 판으로 표시돼요. 같은 날 새로 올리면 순번이 붙어요.</p>
            <div id="progress" hidden>
              <div class="bar"><div id="bar" data-w="0%"></div></div>
              <p class="muted small" id="progressText"></p>
${`
              <p class="muted small">${LIVE ? '다 올린 뒤에는 창을 닫아도 변환이 계속돼요. 끝나면 홈에서 상태가 바뀌고 "이어서 하기"가 켜져요.' : '창을 닫아도 변환은 계속돼요. 끝나면 홈 상태가 "확인할 항목 n개"로 바뀌어요.'}</p>
              <a href="#/home" class="btn" id="waitHome">홈에서 기다리기</a>
              `}
            </div>
          </div>
        </div>
      </main>`
  },
  mount() {
    bindLogout()
    const $ = (id) => document.getElementById(id)
    let fileName = ''
    let picked = null // 실제로 올릴 파일

    const here = document.getElementById('progressText')
    const onPage = () => document.body.contains(here)
    const name = () => $('name').value.trim().replace(/\s+/g, ' ')
    const editionKey = () => name() + '\n' + $('date').value
    let anyway = null
    let found = { key: null, rows: [] }
    let sameTimer, request = 0 // 입력이 바뀌면 이전 조회 결과를 무시한다
    async function findSame() {
      clearTimeout(sameTimer)
      const ticket = ++request
      const key = editionKey(), title = name(), date = $('date').value
      // 예전 Rev.3 등도 개정일로 찾고, 기존 표기는 그대로 둔다.
      const all = LIVE ? await Api.manuals() : SAMPLE_JOBS.map(j => ({
        id: j.id, process: j.name, version: j.rev, revision_date: j.revision_date || j.date.replaceAll('.', '-'),
        status: j.status === 'review' ? 'draft' : j.status,
      }))
      if (!onPage() || ticket !== request || key !== editionKey()) return false
      const named = all.filter(m => m.process === title)
      const rows = named.filter(m => m.revision_date === date)
      const used = new Set(named.map(m => m.version))
      let version = date
      let n = Math.max(2, rows.length + 1)
      if (rows.length || used.has(date)) {
        do { version = date + ' (' + n++ + ')' } while (used.has(version))
      }
      const choice = JSON.stringify([key, rows.map(m => m.id), version])
      found = { key, rows, version, choice }
      $('sameInfo').replaceChildren()
      for (const m of rows) {
        const st = MANUAL_STATUS[m.status] || {}
        const line = document.createElement('div')
        line.textContent = [m.version, '등록 번호 ' + m.id, m.filename, manualLabel(m)].filter(Boolean).join(' · ') + ' '
        const link = document.createElement('a')
        link.className = 'link'
        link.textContent = st.btn && st.next !== '/upload' ? st.btn : '홈에서 보기'
        link.href = '#' + (st.next && st.next !== '/upload' ? st.next : '/home')
        link.onclick = () => { if (!st.wait) openJob(m) }
        line.append(link)
        $('sameInfo').append(line)
      }
      check()
      return true
    }
    const openJob = (m) => {
      Store.job = { id: m.id, name: m.process, rev: m.version }
      reviewState = freshReview()
      previewState = freshPreview()
    }
    // 이름과 개정일은 따로 판단한다. info[key].mode: reading(PDF에서 읽는 중) · auto(PDF에서 찾음) · manual(못 찾아 입력) · edited(관리자가 고침)
    // 입력칸(#name, #date)의 값이 언제나 올릴 값이다. auto일 때는 칸을 숨기고 찾은 값을 읽기 쉽게 보인다.
    const LABEL = { name: '매뉴얼 이름', date: '개정일' }
    const info = () => uploadDraft.info || {}
    const busyReading = () => !!fileName && ['name', 'date'].some((key) => info()[key]?.mode === 'reading')
    const dateText = (v) => { const [y, m, d] = v.split('-').map(Number); return `${y}년 ${m}월 ${d}일` }
    function showField(key) {
      const field = info()[key] || { mode: 'empty' }
      const input = $(key), box = $(key + 'Found'), note = $(key + 'Note')
      input.hidden = field.mode === 'auto' || field.mode === 'reading'
      box.hidden = field.mode !== 'auto'
      box.replaceChildren()
      note.replaceChildren()
      if (field.mode === 'auto') {
        const strong = document.createElement('strong')
        strong.textContent = key === 'date' ? dateText(input.value) : input.value
        const where = document.createElement('span')
        where.className = 'muted small'
        where.textContent = ` · PDF에서 찾음 (${field.where}${field.how ? ', ' + field.how : ''}) `
        const edit = document.createElement('button')
        edit.className = 'link'
        edit.id = key + 'Edit'
        edit.textContent = '고치기'
        edit.onclick = () => { setField(key, { mode: 'edited', found: input.value }); input.focus() }
        box.append(strong, where, edit)
      } else if (field.mode === 'reading') {
        note.textContent = `PDF에서 ${LABEL[key]}을(를) 찾는 중이에요… `
        const own = document.createElement('button')
        own.className = 'link'
        own.id = key + 'Own'
        own.textContent = '기다리지 않고 직접 입력'
        own.onclick = () => { setField(key, { mode: 'edited' }); input.focus() }
        note.append(own)
      } else if (field.mode === 'manual') {
        note.textContent = field.note || `PDF에서 ${LABEL[key]}을(를) 찾지 못했어요. 직접 입력해 주세요.`
      } else if (field.mode === 'edited' && field.found) {
        note.textContent = `PDF에서 찾은 값: ${key === 'date' ? dateText(field.found) : field.found}. 고친 값으로 등록돼요.`
      }
    }
    function setField(key, field) {
      uploadDraft.info = { ...info(), [key]: field }
      showField(key)
      changed()
    }
    // 읽은 결과를 넣는다. 그사이 다른 PDF를 골랐거나 관리자가 직접 입력하기 시작한 칸은 덮어쓰지 않는다
    function applyInfo(file, result, err) {
      if (uploadDraft.file !== file) return
      const next = { ...info() }
      for (const key of ['name', 'date']) {
        if (next[key]?.mode !== 'reading') continue
        const got = result && result[key]
        const value = got && (key === 'name' ? String(got.value).trim().replace(/\s+/g, ' ').slice(0, 120) : realDate(got.value) ? got.value : '')
        if (value) {
          uploadDraft[key] = value
          next[key] = { mode: 'auto', where: got.where, how: got.how }
        } else next[key] = { mode: 'manual', note: (result && result[key + '_note']) || (err ? `PDF를 읽지 못했어요(${err.message}). ${LABEL[key]}을(를) 직접 입력해 주세요.` : '') }
      }
      uploadDraft.info = next
    }
    function startReading(file) {
      if (reading) reading.controller.abort()
      const job = { file, controller: new AbortController() }
      reading = job
      const ask = LIVE ? Api.manualInfo(file, job.controller.signal)
        : Promise.resolve({ name_note: '예시 화면에서는 PDF를 읽지 않아요. 직접 입력해 주세요.', date_note: '예시 화면에서는 PDF를 읽지 않아요. 직접 입력해 주세요.' })
      ask.then((result) => applyInfo(file, result), (err) => { if (!job.controller.signal.aborted) applyInfo(file, null, err) })
        .finally(() => {
          if (reading !== job) return
          reading = null
          if (readingDone) readingDone()
        })
    }
    const check = () => {
      const current = found.key === editionKey()
      const same = current && found.rows.length > 0
      const pass = same && anyway === found.choice
      $('sameRev').hidden = !same || pass
      $('submit').textContent = pass ? found.version + ' 새로 등록하기' : '업로드하고 정리 시작'
      const need = [[fileName, 'PDF'], [name(), '매뉴얼 이름'], [realDate($('date').value), '개정일']].filter(([value]) => !value).map(([, label]) => label)
      const busy = busyReading()
      $('submit').disabled = busy || need.length > 0 || (same && !pass)
      $('needHint').textContent = busy ? 'PDF에서 매뉴얼 이름과 개정일을 찾는 중이에요. 잠시만 기다려 주세요.'
        : $('date').validity.badInput ? '개정일이 올바른 날짜가 아니에요. 달력에서 다시 골라 주세요.'
          : need.length ? `아직 넣지 않은 것: ${need.join(', ')}` : ''
    }
    function changed() {
      anyway = null
      request++
      clearTimeout(sameTimer)
      check()
      if (!busyReading() && name() && realDate($('date').value)) sameTimer = setTimeout(() => {
        if (onPage()) findSame().catch(() => {}) // 제출 직전에 다시 확인
      }, 400)
    }
    ;['name', 'date'].forEach((id) => {
      $(id).value = uploadDraft[id] || ''
      $(id).oninput = () => {
        uploadDraft[id] = $(id).value
        // 읽는 중이거나 못 찾아 입력하던 칸에 적기 시작하면, 늦게 온 읽은 결과가 덮어쓰지 않는다
        if (info()[id]?.mode === 'reading') uploadDraft.info = { ...info(), [id]: { mode: 'edited' } }
        changed()
      }
    })
    $('newAnyway').onclick = () => { anyway = found.choice; check() }

    function showFile() {
      $('drop').classList.toggle('has-file', !!fileName)
      $('clearFile').hidden = !fileName || !!sending
      if (fileName) $('dropText').innerHTML = `📄 ${esc(fileName)}<br><span class="muted small">눌러서 다른 파일 고르기</span>`
      else $('dropText').innerHTML = 'PDF를 끌어 놓거나 눌러서 고르세요<br /><span class="muted small">PDF(스캔도 가능) · 50MB·500쪽 이하</span>'
      showField('name')
      showField('date')
    }
    // 다른 PDF를 고르면 앞 파일에서 찾거나 고친 이름·개정일을 지우고 새로 읽는다. 파일 이름은 매뉴얼 이름으로 쓰지 않는다
    function pickFile(f, restore) {
      if (!f || (sending && !restore)) return
      // 시제품: PDF가 아니면 막는 예외만 흉내 낸다 (파일 내용은 읽지 않음)
      if (!f.name.toLowerCase().endsWith('.pdf')) {
        $('error').textContent = '지원하지 않는 파일이에요. PDF만 올릴 수 있어요.'
        return
      }
      if (LIVE && f.size > 50 * 1024 * 1024) {
        $('error').textContent = '50MB 이하 파일만 올릴 수 있어요.'
        return
      }
      $('error').textContent = ''
      fileName = f.name
      picked = f
      if (!restore) {
        uploadDraft = { file: f, name: '', date: '', info: { name: { mode: 'reading' }, date: { mode: 'reading' } } }
        $('name').value = $('date').value = ''
        startReading(f)
      } else if (busyReading() && reading?.file !== f) startReading(f) // 읽던 중에 화면이 새로 그려졌다
      showFile()
      changed()
    }
    function clearFile() {
      if (sending) return
      if (reading) reading.controller.abort()
      reading = null
      uploadDraft = {}
      fileName = ''
      picked = null
      $('file').value = $('name').value = $('date').value = ''
      $('error').textContent = ''
      showFile()
      changed()
    }
    $('clearFile').onclick = clearFile
    readingDone = () => {
      if (!onPage()) return
      $('name').value = uploadDraft.name || ''
      $('date').value = uploadDraft.date || ''
      showFile()
      changed()
    }
    if (uploadDraft.file) pickFile(uploadDraft.file, true)
    else { showFile(); changed() }
    // AI가 꺼져 있으면 올리기 전에 알린다
    if (LIVE) Api.llm().then(({ problem }) => {
      if (problem && $('aiNote')) $('aiNote').innerHTML = '<div class="notice orange small" role="status"><strong>지금은 AI를 쓸 수 없어요.</strong> 올린 PDF는 저장해 두고, AI가 켜지면 저절로 이어서 정리해요.</div>'
    }, () => {})
    $('file').onchange = (e) => pickFile(e.target.files[0]) // 고르기 창을 닫기만 하면 고른 PDF와 값을 그대로 둔다
    $('drop').ondragover = (e) => e.preventDefault()
    $('drop').ondrop = (e) => { e.preventDefault(); pickFile(e.dataTransfer.files[0]) }

    // 실제 업로드: POST /api/manuals (process=매뉴얼 이름, version=판, revision_date=개정일, file)
    // background=true로 보내면 서버가 받자마자 답하고 차례대로 변환한다. 2초마다 상태를 물어보고, 화면을 떠나면 그만 묻는다.
    // 보낸 양(0~60%). 다녀와서 새로 그린 화면에도 이어서 보인다
    const showSending = () => {
      if (!sending || !$('progressText')) return
      $('submit').hidden = true
      $('clearFile').hidden = true
      $('progress').hidden = false
      $('bar').style.width = Math.round(sending.part * 60) + '%'
      $('progressText').textContent = sending.part < 1 ? `PDF 올리는 중… ${Math.round(sending.part * 100)}%` : '다 올렸어요. 서버가 파일을 받는 중…'
    }
    showSending()
    if (uploadDraft.error) { $('error').textContent = uploadDraft.error; delete uploadDraft.error }
    async function waitConverted(m) {
      let misses = 0
      while (MANUAL_STATUS[m.status]?.wait) {
        $('bar').style.width = m.status === 'waiting' ? '60%' : '80%'
        $('progressText').textContent = m.status === 'waiting'
          ? `다 올렸어요. ${m.ahead ? `차례를 기다리는 중 · 앞 순서 ${m.ahead}개` : '곧 변환을 시작해요'}`
          : `변환 중 · ${m.progress || '텍스트와 표를 읽고 있어요.'}`
        await new Promise((resolve) => setTimeout(resolve, 2000))
        if (!onPage()) return null
        try { m = await Api.manual(m.id); misses = 0 } catch (err) {
          if (err.status || ++misses >= 5) throw new Error(err.status ? err.message : '서버와 연결이 끊겼어요. 변환은 서버에서 계속되니 잠시 뒤 홈에서 확인해 주세요.')
        }
        if (!onPage()) return null
      }
      return m
    }
    async function sendFile() {
      if (sending) return
      sending = { part: 0 }
      showSending()
      const form = new FormData()
      form.append('process', name())
      form.append('version', found.version)
      form.append('revision_date', $('date').value)
      form.append('consent', 'true') // 지금 서버가 꼭 받는 값. 관리자만 올리고 자료가 회사 서버에만 있어서 화면에서는 따로 묻지 않는다
      form.append('background', 'true')
      form.append('file', picked)
      try {
        // 올리기는 실제 보낸 양(0~60%), 그 뒤는 대기 중·변환 중 상태를 보여 준다(스캔한 쪽은 몇 번째를 읽는지 서버가 progress로 알려 준다)
        const sent = await Api.upload(form, (part) => { sending = { part }; showSending() })
        sending = null
        uploadDraft = {}
        if (!onPage()) {
          if (location.hash !== '#/upload') return
          homeState.done = `매뉴얼을 올렸어요: ${esc(sent.process)}. 정리가 끝나면 상태가 바뀌어요.`
          return go('/home')
        }
        const m = await waitConverted(sent)
        if (!m) return
        $('bar').style.width = '100%'
        if (m.status === 'llm_wait') {
          homeState.done = `매뉴얼을 올렸어요: ${esc(m.process)}` // 기다리는 까닭은 목록에 나온다. 여기에 적으면 AI가 켜진 뒤에도 남는다
          return go('/home')
        }
        openJob(m)
        if (m.status === 'unreadable') throw Object.assign(new Error(m.error || '파일을 읽지 못했어요. PDF가 열리는지, 글자가 또렷한지 확인해 주세요.'), { kept: true })
        setTimeout(() => { if (onPage()) go('/review') }, 300)
      } catch (err) {
        const failed = sending // 보내다가 실패했다
        sending = null
        if (!onPage()) {
          if (failed) uploadDraft.error = err.message
          if (failed && location.hash === '#/upload') render()
          return
        }
        $('error').textContent = err.message
        if (err.kept) $('error').insertAdjacentHTML('beforeend', '<br>올린 PDF는 저장해 두었어요. <a class="link" href="#/home">매뉴얼 변환</a>에서 "다시 시도"를 누르면 다시 올리지 않아도 돼요.')
        $('progress').hidden = true
        $('submit').hidden = false
        $('clearFile').hidden = !fileName
        found = { key: null, rows: [] }
        changed()
      }
    }

    // 제출 직전 목록이 달라졌으면 새 등록 여부를 다시 선택한다.
    $('submit').onclick = async () => {
      const today = new Date()
      const limit = `${today.getFullYear() + 1}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}` // 1년 뒤 같은 날짜까지. 서버의 manuals.py와 같다
      if (busyReading()) return
      if (!name()) return ($('error').textContent = '매뉴얼 이름을 적어 주세요.')
      if (!realDate($('date').value)) return ($('error').textContent = '개정일이 올바른 날짜가 아니에요. 달력에서 다시 골라 주세요.')
      if ($('date').value > limit) return ($('error').textContent = '개정일이 1년 넘게 남은 날짜예요. 연도를 확인해 주세요.')
      $('error').textContent = ''
      $('submit').disabled = true
      try {
        if (!(await findSame()) || $('submit').disabled) return
      } catch (err) {
        if (onPage()) {
          $('error').textContent = '기존 매뉴얼을 확인하지 못했어요. 다시 시도해 주세요.'
          check()
        }
        return
      }
      if (LIVE) return sendFile()
      const job = { id: 'n' + Date.now(), name: name(), rev: found.version, revision_date: $('date').value, date: todayLabel(), status: 'review' }
      uploadDraft = {}
      $('submit').hidden = true; $('afterHint').hidden = true
      $('progress').hidden = false
      const stages = ['차례 기다리는 중 · PDF 올리는 중', '텍스트·표 추출 중', '작업 단계별로 나누는 중', '확인할 곳 찾는 중']
      let p = 0
      const timer = setInterval(() => {
        p += 5
        $('bar').style.width = p + '%'
        $('progressText').textContent = `${stages[Math.min(Math.floor(p / 25), 3)]}… ${p}%`
        if (p >= 100) {
          clearInterval(timer)
          SAMPLE_JOBS.unshift(job) // 매뉴얼 변환 목록에도 나타나게
          Store.job = { id: job.id, name: job.name, rev: job.rev }
          setTimeout(() => go('/review'), 400)
        }
      }, 120)
    }
  },
}

// 실제 달력에 있는 YYYY-MM-DD인가. 2026-02-30 같은 날짜는 거른다
function realDate(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '')
  if (!m) return false
  const day = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))
  return day.getUTCFullYear() === +m[1] && day.getUTCMonth() === +m[2] - 1 && day.getUTCDate() === +m[3]
}
