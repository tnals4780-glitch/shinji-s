// CVT_UPLOAD_01 매뉴얼 업로드
let uploadDraft = {} // 올리기 전에 다른 화면에 다녀와도 적던 내용과 고른 파일이 남는다. 올리면 비운다
let sending = null // PDF를 보내는 중이면 { part: 보낸 양(0~1) }. 다른 화면에 다녀와도 두 번 올리지 않게 한다
Pages['/upload'] = {
  title: '매뉴얼 업로드',
  render() {
    return `
      ${header()}
      <main class="page">
        ${steps(0)}
        <h1>매뉴얼 업로드</h1>
        <p class="sub">PDF를 올리고 이름·판·개정일만 입력하면 내용 정리가 시작돼요.</p>
        <div id="aiNote"></div>
        <div class="two-col">
          <label class="drop" id="drop">
            <input type="file" id="file" accept="application/pdf" class="hidden-file" aria-label="PDF 고르기" />
            <span id="dropText">PDF를 끌어 놓거나 눌러서 고르세요<br />
              <span class="muted small">PDF · 스캔본 가능 · 50MB·500쪽 이하</span></span>
          </label>
          <div class="card form">
            <label>매뉴얼 이름<input id="name" placeholder="예: 판넬 조립 작업지침서" /></label>
            <label>판<input id="rev" placeholder="예: Rev.3" /></label>
            <label>개정일<input id="date" type="date" /></label>
            <div class="notice orange small" id="sameRev" role="status" hidden>같은 판의 매뉴얼이 있어요 (<span id="sameInfo">확인할 항목 5개</span>). <a href="#/review" class="link" id="sameGo">이어서 하기</a> · <button class="link" id="newAnyway">그래도 새로 올리기</button></div>
            <div class="error" id="error"></div>
            <button class="btn primary big" id="submit" disabled>업로드하고 정리 시작</button>
            <p class="muted small" id="needHint" role="status"></p>
            <p class="muted small" id="afterHint">판은 학습 화면에 이름과 함께 나와서 구판과 구별돼요.</p>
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

    // 같은 매뉴얼 이름·판이 이미 있으면 새로 올리기 전에 이어서 할지 묻는다. "그래도 새로 올리기"는 그 이름·판에만 통한다.
    let anyway = null
    let found = { key: null, rows: [] } // 서버에서 마지막으로 찾은 같은 판 작업
    let sameTimer = null
    const editionKey = () => $('name').value.trim() + '\n' + $('rev').value.trim()
    const hasSame = () => LIVE ? found.key === editionKey() && found.rows.length > 0
      : SAMPLE_JOBS.some((j) => j.name === $('name').value.trim() && j.rev === $('rev').value.trim())
    async function findSame() {
      const key = editionKey()
      const [name, rev] = [$('name').value.trim(), $('rev').value.trim()]
      const rows = name && rev ? await Api.same(name, rev) : []
      if (!$('sameRev') || key !== editionKey()) return
      found = { key, rows }
      if (rows.length) {
        const m = rows[0]
        const st = MANUAL_STATUS[m.status] || {}
        $('sameInfo').innerHTML = `${m.issues ? `확인할 항목 ${m.issues}개` : esc(manualLabel(m))}${rows.length > 1 ? ` · 모두 ${rows.length}개 중 최근 것` : ''}`
        $('sameGo').textContent = st.wait ? '홈에서 기다리기' : m.status === 'unreadable' ? '매뉴얼 변환에서 다시 시도하기' : m.status === 'llm_wait' ? '매뉴얼 변환에서 보기' : '이어서 하기'
        $('sameGo').href = '#' + (m.status === 'unreadable' ? '/home' : st.next || '/home')
        $('sameGo').onclick = () => { if (!st.wait) openJob(m) }
      }
      check()
    }
    const openJob = (m) => {
      Store.job = { id: m.id, name: m.process, rev: m.version }
      reviewState = freshReview()
      previewState = freshPreview()
    }
    const check = () => {
      const same = hasSame()
      const pass = anyway === editionKey()
      $('sameRev').hidden = !same || pass
      const need = [[fileName, 'PDF'], [$('name').value.trim(), '매뉴얼 이름'], [$('rev').value.trim(), '판'], [$('date').value, '개정일']].filter(([value]) => !value).map(([, label]) => label)
      $('submit').disabled = need.length > 0 || (same && !pass)
      const text = need.length ? `아직 넣지 않은 것: ${need.join(', ')}` : ''
      if ($('needHint').textContent !== text) $('needHint').textContent = text
      if (LIVE && found.key !== editionKey()) {
        clearTimeout(sameTimer)
        sameTimer = setTimeout(() => { if ($('sameRev')) findSame().catch(() => {}) }, 400)
      }
    }
    ;['name', 'rev', 'date'].forEach((id) => {
      $(id).value = uploadDraft[id] || ''
      $(id).oninput = () => { uploadDraft[id] = $(id).value; check() }
    })
    $('newAnyway').onclick = () => { anyway = editionKey(); check() }

    function pickFile(f) {
      if (!f) return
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
      const automaticName = fileName.replace(/\.pdf$/i, '')
      fileName = f.name
      picked = uploadDraft.file = f
      $('drop').classList.add('has-file')
      $('dropText').innerHTML = `📄 ${esc(f.name)}<br><span class="muted small">눌러서 다른 파일 고르기</span>`
      if (!$('name').value || $('name').value === automaticName) $('name').value = uploadDraft.name = f.name.replace(/\.pdf$/i, '')
      check()
    }
    if (uploadDraft.file) pickFile(uploadDraft.file)
    check()
    // AI가 꺼져 있으면 올리기 전에 알린다
    if (LIVE) Api.llm().then(({ problem }) => {
      if (problem && $('aiNote')) $('aiNote').innerHTML = '<div class="notice orange small" role="status"><strong>지금은 AI를 쓸 수 없어요.</strong> 올린 PDF는 저장해 두고, AI가 켜지면 저절로 이어서 정리해요.</div>'
    }, () => {})
    $('file').onchange = (e) => pickFile(e.target.files[0])
    $('drop').ondragover = (e) => e.preventDefault()
    $('drop').ondrop = (e) => { e.preventDefault(); pickFile(e.dataTransfer.files[0]) }

    // 실제 업로드: POST /api/manuals (process=매뉴얼 이름, version=판, revision_date=개정일, file)
    // background=true로 보내면 서버가 받자마자 답하고 차례대로 변환한다. 2초마다 상태를 물어보고, 화면을 떠나면 그만 묻는다.
    const here = document.getElementById('progressText')
    const onPage = () => document.body.contains(here)
    // 보낸 양(0~60%). 다녀와서 새로 그린 화면에도 이어서 보인다
    const showSending = () => {
      if (!sending || !$('progressText')) return
      $('submit').hidden = true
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
<<<<<<< HEAD
          : '변환 중 · 글자와 표, 그림을 읽고 단계로 나누고 있어요.'
=======
          : `변환 중 · ${m.progress || '텍스트와 표를 읽고 있어요.'}`
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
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
      $('error').textContent = ''
      $('submit').disabled = true
      // 입력한 직후에 눌러도 같은 판 안내를 놓치지 않게 한 번 더 확인한다. 확인에 실패하면 올리기를 막지 않는다.
      if (anyway !== editionKey()) await findSame().catch(() => {})
      if (!onPage()) return
      check()
      if ($('submit').disabled) return
      sending = { part: 0 }
      showSending()
      const form = new FormData()
      form.append('process', $('name').value.trim())
      form.append('version', $('rev').value.trim())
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
<<<<<<< HEAD
          homeState.done = `매뉴얼을 올렸어요: ${esc(m.process)}. 지금은 AI가 꺼져 있어요. 서버 PC에서 AI를 켜면 저절로 이어서 정리해요.`
          return go('/home')
        }
        openJob(m)
        if (m.status === 'unreadable') throw new Error(m.error || '파일을 읽지 못했어요. PDF가 바르게 열리는지 확인해 주세요.')
=======
          homeState.done = `매뉴얼을 올렸어요: ${esc(m.process)}. 지금은 AI를 쓸 수 없어 기다리고 있어요. AI가 켜지면 저절로 이어서 정리해요.`
          return go('/home')
        }
        openJob(m)
        if (m.status === 'unreadable') throw Object.assign(new Error(m.error || '파일을 읽지 못했어요. 텍스트형 PDF인지 확인해 주세요.'), { kept: true })
>>>>>>> 1365ca186f3b5abe861ecb04fe34c7d995c60272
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
        found = { key: null, rows: [] }
        check()
      }
    }

    // 진행률을 흉내 내고 끝나면 내용 확인 화면으로 자동 이동
    $('submit').onclick = () => {
      const today = new Date()
      const limit = `${today.getFullYear() + 1}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}` // 1년 뒤 같은 날짜까지. 서버의 manuals.py와 같다
      if ($('date').value > limit) return ($('error').textContent = '개정일이 1년 넘게 남은 날짜예요. 연도를 확인해 주세요.')
      if (LIVE) return sendFile()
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
          const job = { id: 'n' + Date.now(), name: $('name').value.trim(), rev: $('rev').value.trim(), date: todayLabel(), status: 'review' }
          SAMPLE_JOBS.unshift(job) // 매뉴얼 변환 목록에도 나타나게
          Store.job = { id: job.id, name: job.name, rev: job.rev }
          setTimeout(() => go('/review'), 400)
        }
      }, 120)
    }
  },
}
