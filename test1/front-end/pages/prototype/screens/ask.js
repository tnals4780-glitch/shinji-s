// CVT_ASK_01 AI 매뉴얼 도우미 (관리자: 올린 매뉴얼, 직원: 교육 자료를 게시한 매뉴얼만 승인한 내용으로)
// 매뉴얼을 고르고 질문하면 답과 출처(쪽·단계·원문)를 보여 준다. 답은 LLM 담당의 ai/ai/rag.py가 만들고, 서버 주소는 back-end/questions.py.
// 질문마다 따로 답한다(앞 질문을 기억하지 않는다). 대화는 이 탭에만 두고 저장하지 않는다.
const ASK_MAX = 400
const freshAsk = () => ({ who: '', manual: '', list: null, problem: '', error: '', talks: {}, draft: '', waiting: null })
let askState = freshAsk()
let askTimer = null

// 답에 넣지 않은 단계의 이유 (ai/README.md의 reason)
const ASK_LEFT_OUT = {
  held: '내용 확인에서 보류한 단계', conflict: '제목이나 규격이 작업 내용과 다른 단계', unreadable: '읽을 수 없는 글자가 있는 단계',
  directive: '작업 내용이 아닌 글이 섞인 단계', not_sent: '한 번에 볼 수 있는 양을 넘은 단계. 질문을 더 자세히 하면 줄어요',
}
const askPlace = (one) => `${one.page ? `${one.page}쪽 · ` : ''}${one.step}단계`

// 파일로 열었을 때 보여 줄 예시 (서버와 같은 모양)
const askSample = {
  list: () => ({ problem: '', manuals: [
    { id: 'j6', process: '부스바 체결 작업지침서', version: 'Rev.2', approved: true, blocked: '', newer: '' },
    { id: 'j3', process: '판넬 조립 작업지침서', version: 'Rev.3', approved: false, blocked: '', newer: '' },
    { id: 'j1', process: '배전반 결선 작업지침서', version: 'Rev.4', approved: false, blocked: '아직 정리하는 중이에요', newer: '' },
  ] }),
  ask(manual, question) {
    const steps = [
      { step: 1, page: 2, title: '부스바 위치 확인', detail: '판넬 안쪽 ①번 위치에 부스바를 맞춘다.', caution: '' },
      { step: 2, page: 2, title: '볼트 가체결', detail: '볼트 4개를 손으로 먼저 끼운다.', caution: '' },
      { step: 3, page: 3, title: '토크 체결', detail: 'M10 볼트를 토크 렌치로 조인다.\n토크: 40 N·m', caution: '주의: 이미 조인 볼트는 다시 조이지 않는다.' },
    ].map((one) => ({ ...one, quote: `${one.step}. ${[one.detail, one.caution].filter(Boolean).join('\n')}` }))
    const answer = (text, generated, sources, cautions_only = false) =>
      ({ status: text ? 'answered' : 'no_evidence', answer: text, generated, cautions_only, approved: manual === 'j6', sources, omitted: [] })
    if (/순서|방법/.test(question)) return answer(steps.map((one) => one.detail).join('\n'), false, steps)
    if (/주의/.test(question)) return answer(steps[2].caution, false, [steps[2]], true)
    if (/토크|볼트/.test(question)) return answer('M10 볼트는 토크 렌치로 40 N·m로 조입니다.', true, [steps[2]])
    return answer('', false, [])
  },
}

const askSources = (talk) => {
  const list = talk.sources.map((one) => `
    <li><details>
      <summary>${esc(askPlace(one))} <span class="muted">${esc(one.title)}</span></summary>
      <blockquote>${esc(one.quote || one.detail)}</blockquote>
      ${LIVE && one.page && isAdmin() ? `<a href="${Api.pageImage(talk.manual, one.page)}" target="_blank" rel="noopener">원문 ${one.page}쪽 보기 (새 창)</a>` : ''}
    </details></li>`).join('')
  const pages = [...new Set(talk.sources.map((one) => one.page).filter(Boolean))].sort((a, b) => a - b)
  return `<div class="ask-sources"><p class="small"><strong>출처</strong> ${esc(talk.name)}${pages.length ? ` ${pages.join(', ')}쪽` : ''}</p>
    ${talk.sources.length > 3 ? `<details class="ask-all"><summary>출처 ${talk.sources.length}곳 보기</summary><ul>${list}</ul></details>` : `<ul>${list}</ul>`}</div>`
}

// 주의사항은 AI가 고쳐 쓰지 않는다. 매뉴얼에 적힌 글을 그대로 답 옆에 보여 준다
const askCaution = (text) => `<p class="notice orange small"><strong>주의사항</strong>\n${esc(text)}</p>`
// 매뉴얼에 정리된 글을 그대로 보여 줄 때: 단계마다 제목, 내용, 주의사항을 나눠 적는다. 주의사항만 물었으면 내용은 뺀다
const askStep = (one, cautionsOnly) => {
  const plain = (text) => text.replace(/\s+/g, '')
  const detail = cautionsOnly ? '' : one.detail
  return `<li><span class="muted small">${one.step}단계</span><div>${
    detail && one.title && !plain(detail).includes(plain(one.title)) ? `<p><strong>${esc(one.title)}</strong></p>` : ''}${
    detail ? `<p>${esc(detail)}</p>` : ''}${one.caution ? askCaution(one.caution) : ''}</div></li>`
}

const askAnswer = (talk, index) => {
  if (talk.wait) return `<p class="ask-wait"><span class="spin" aria-hidden="true"></span><span>답을 찾고 있어요 <span id="askSeconds" aria-hidden="true"></span></span></p>
    <p class="muted small" id="askSlow" hidden>AI를 켠 뒤 첫 답은 1분 넘게 걸릴 수 있어요. 다른 화면에 다녀와도 돼요.</p>`
  if (talk.error) return `<p class="ask-error">${esc(talk.error)}</p><button class="btn" type="button" data-again="${index}">다시 물어보기</button>`
  const cautions = [...new Set(talk.sources.map((one) => one.caution).filter(Boolean))]
  // 아직 확인하지 않은 항목, 원문과 다른 값 (서버의 checks)
  const checks = talk.sources.flatMap((one) => (one.checks || []).map((text) => [one, text]))
  const leftOut = talk.omitted.length ? `<div class="notice orange small"><strong>질문과 관련 있지만 답에 넣지 않은 단계가 있어요.</strong> 원문을 확인해 주세요.
    <ul>${talk.omitted.slice(0, 10).map((one) => `<li>${esc(askPlace(one))} ${esc(one.title)} <span class="muted">(${esc(ASK_LEFT_OUT[one.reason] || '확인이 필요한 단계')})</span></li>`).join('')}</ul>
    ${talk.omitted.length > 10 ? `<p>그 밖에 ${talk.omitted.length - 10}개가 더 있어요.</p>` : ''}</div>` : ''
  if (talk.status === 'unclear') return `<p>무엇의 순서를 묻는지 찾지 못했어요. "작업 순서 알려줘"처럼 묻거나, 매뉴얼에 적힌 작업 이름을 넣어 주세요.</p>${leftOut}`
  if (talk.status !== 'answered') return `<p>이 매뉴얼에서 답을 찾지 못했어요. 부품이나 작업 이름을 매뉴얼에 적힌 대로 넣어 다시 물어봐 주세요.</p>${leftOut}`
  return `
    ${talk.generated ? `<p class="ask-text">${esc(talk.answer)}</p>${cautions.length ? askCaution(cautions.join('\n')) : ''}`
      : `<ol class="ask-steps">${talk.sources.map((one) => askStep(one, talk.cautions_only)).join('')}</ol>`}
    ${checks.length ? `<div class="notice orange small ask-checks"><strong>답을 쓰기 전에 원문과 비교해 주세요.</strong><ul>${checks.slice(0, 10).map(([one, text]) => `<li>${one.step}단계: ${esc(text)}</li>`).join('')}</ul>${checks.length > 10 ? `<p>그 밖에 ${checks.length - 10}개가 더 있어요.</p>` : ''}</div>` : ''}
    ${talk.generated ? '' : '<p class="muted small">매뉴얼에 정리된 글을 그대로 보여 드려요.</p>'}
    ${askSources(talk)}
    ${talk.approved ? '' : '<p class="small"><span class="badge yellow">확인 필요</span> 내용 확인을 마치지 않은 매뉴얼이에요. 값은 원문과 비교해 주세요.</p>'}
    ${leftOut}`
}

const askLog = () => {
  const talks = askState.talks[askState.manual] || []
  if (!askState.manual) return '<p class="muted ask-empty">먼저 위에서 매뉴얼을 골라 주세요.</p>'
  if (!talks.length) return `<div class="ask-empty"><p>이 매뉴얼에 대해 궁금한 것을 물어보세요.</p>
    <div class="ask-tries">${['작업 순서 알려줘', '체결 토크는 얼마야?'].map((one) => `<button class="btn" type="button" data-try="${one}">${one}</button>`).join('')}</div>
    <p class="muted small">질문마다 따로 답해요. "그건 왜?"처럼 앞 질문에 이어 묻지 말고, 무엇에 대한 질문인지 적어 주세요.</p></div>`
  return talks.map((talk, index) => `
    <div class="ask-me"><span class="sr-only">내 질문</span><p>${esc(talk.question)}</p></div>
    <div class="ask-ai"><strong class="small">AI</strong>${askAnswer(talk, index)}</div>`).join('')
}

Pages['/ask'] = {
  title: 'AI 매뉴얼 도우미',
  render() {
    // 다른 계정으로 로그인했으면 앞 사람의 대화를 보여 주지 않는다
    const who = `${Store.company.number || ''}/${Store.company.manager || ''}`
    if (askState.who !== who) askState = { ...freshAsk(), who }
    return `
      ${header()}
      <main class="page ask">
        <h1>AI 매뉴얼 도우미</h1>
        <p class="sub">${isAdmin() ? '내가 올린 매뉴얼에 대해' : '교육 자료로 게시된 매뉴얼에 대해'} 물어보면 매뉴얼에서 찾아 답해요. 답은 출처와 함께 확인해 주세요.</p>
        <div id="askTop"></div>
        <section class="ask-log" id="askLog" role="log" aria-label="질문과 답" tabindex="0"></section>
        <form id="askForm" class="ask-form">
          <label class="sr-only" for="askInput">질문</label>
          <textarea id="askInput" rows="2" maxlength="${ASK_MAX}" placeholder="질문을 입력하세요. 예: 필터 청소 주기가 어떻게 돼?">${esc(askState.draft)}</textarea>
          <button class="btn primary" id="askSend">전송</button>
          <p class="hint" id="askCount"></p>
        </form>
      </main>`
  },
  async mount() {
    bindLogout()
    const state = askState
    const $ = (id) => document.getElementById(id)
    const page = $('askLog')
    const here = () => document.body.contains(page) && askState === state
    const chosen = () => (state.list || []).find((one) => one.id === state.manual)

    const sync = () => {
      $('askCount').textContent = `${$('askInput').value.length}/${ASK_MAX}자 · ${state.waiting ? '앞 질문에 답하고 있어요. 끝나면 보낼 수 있어요' : 'Enter로 전송, Shift+Enter로 줄 바꿈'}`
      $('askSend').disabled = !state.manual || !!state.waiting || !$('askInput').value.trim()
    }
    const drawLog = (move) => {
      page.innerHTML = askLog()
      page.querySelectorAll('[data-try]').forEach((b) => { b.disabled = !!state.waiting; b.onclick = () => send(b.dataset.try) })
      page.querySelectorAll('[data-again]').forEach((b) => {
        b.disabled = !!state.waiting
        b.onclick = () => send(state.talks[state.manual].splice(Number(b.dataset.again), 1)[0].question)
      })
      if (move) page.scrollTop = (page.querySelector('.ask-me:nth-last-child(2)')?.offsetTop || 0) - 16
      sync(); tick()
    }
    const tick = () => {
      clearTimeout(askTimer)
      if (!here() || !$('askSeconds') || !state.waiting) return
      const seconds = Math.floor((Date.now() - state.waiting) / 1000)
      $('askSeconds').textContent = seconds ? `${seconds}초` : ''
      $('askSlow').hidden = seconds < 5
      askTimer = setTimeout(tick, 1000)
    }
    const drawTop = () => {
      const top = $('askTop')
      if (state.error) {
        top.innerHTML = `<div class="notice red small" role="alert">${esc(state.error)} <button class="link" type="button" id="askReload">다시 불러오기</button></div>`
        $('askReload').onclick = load
        return
      }
      if (!state.list) { top.innerHTML = '<p class="muted">매뉴얼을 불러오는 중…</p>'; return }
      const usable = state.list.filter((one) => !one.blocked), now = chosen()
      // 이름과 판이 같은 매뉴얼이 또 있으면 올린 때로 구별한다
      const when = (one) => (one.created && usable.some((other) => other !== one && other.process === one.process && other.version === one.version) ? ` · ${nowLabel(one.created)} 올림` : '')
      top.innerHTML = `
        ${state.problem ? `<div class="notice orange small" role="status"><strong>${esc(state.problem)}</strong> 작업 순서를 묻는 질문은 지금도 답할 수 있어요. <button class="link" type="button" id="askReload">다시 확인</button></div>` : ''}
        ${usable.length ? `<label class="ask-pick">물어볼 매뉴얼
          <select id="askManual"><option value="">매뉴얼을 골라 주세요</option>
            ${usable.map((one) => `<option value="${esc(one.id)}"${one.id === state.manual ? ' selected' : ''}>${esc(one.process)} (${esc(one.version)})${when(one)}${one.approved ? '' : ' · 확인 필요'}</option>`).join('')}
            ${state.list.length > usable.length ? `<optgroup label="물어볼 수 없는 매뉴얼">${state.list.filter((one) => one.blocked).map((one) => `<option disabled>${esc(one.process)} (${esc(one.version)}) · ${esc(one.blocked)}</option>`).join('')}</optgroup>` : ''}
          </select></label>`
          : state.list.length ? `<div class="notice blue small"><strong>지금 물어볼 수 있는 매뉴얼이 없어요.</strong><ul>${state.list.slice(0, 10).map((one) => `<li>${esc(one.process)} (${esc(one.version)}): ${esc(one.blocked)}</li>`).join('')}</ul></div>`
          : isAdmin() ? '<div class="notice blue small"><strong>아직 올린 매뉴얼이 없어요.</strong> <a href="#/home">매뉴얼 변환</a>에서 매뉴얼을 먼저 올려 주세요.</div>'
          : '<div class="notice blue small"><strong>아직 게시된 교육 자료가 없어요.</strong> 관리자가 교육 자료를 게시하면 그 매뉴얼에 대해 물어볼 수 있어요.</div>'}
        ${now?.newer ? `<div class="notice orange small">이 매뉴얼은 더 새로운 판(${esc(now.newer)})이 있어요. 옛 판의 값으로 답할 수 있어요.</div>` : ''}`
      if ($('askReload')) $('askReload').onclick = load
      if ($('askManual')) $('askManual').onchange = (e) => { state.manual = e.target.value; drawTop(); drawLog(true); $('askManual').focus() }
    }
    const load = async () => {
      try {
        const got = LIVE ? await Api.questions() : askSample.list()
        Object.assign(state, { list: got.manuals, problem: got.problem, error: '' })
        const usable = got.manuals.filter((one) => !one.blocked)
        if (!usable.some((one) => one.id === state.manual)) state.manual = usable.length === 1 ? usable[0].id : ''
      } catch (err) { state.error = err.message }
      if (!here()) return
      drawTop(); drawLog(true)
    }
    const send = async (question) => {
      question = question.trim()
      if (!question || !state.manual || state.waiting) return
      const now = chosen(), talk = { question, manual: state.manual, name: `${now.process} (${now.version})`, wait: true }
      ;(state.talks[state.manual] ||= []).push(talk)
      state.waiting = Date.now()
      drawLog(true)
      try {
        Object.assign(talk, LIVE ? await Api.ask(talk.manual, question) : await new Promise((done) => setTimeout(() => done(askSample.ask(talk.manual, question)), 600)))
      } catch (err) {
        // 서버가 꺼졌으면 브라우저의 영어 오류 대신 우리말로 알린다
        talk.error = err.status ? err.message : '서버에 연결하지 못했어요. 서버가 켜져 있는지 확인해 주세요.'
      }
      talk.wait = false; state.waiting = null
      // 기다리는 동안 다른 화면에 다녀왔으면 지금 보이는 화면에 그린다
      if (askState === state && location.hash === '#/ask') Pages['/ask'].redraw()
    }
    Pages['/ask'].redraw = () => drawLog(true)
    $('askInput').oninput = () => { state.draft = $('askInput').value; sync() }
    $('askInput').onkeydown = (e) => {
      if (e.key !== 'Enter' || e.shiftKey || e.isComposing || e.keyCode === 229) return // 한글을 조합하는 중의 Enter는 보내지 않는다
      e.preventDefault(); $('askForm').requestSubmit()
    }
    $('askForm').onsubmit = (e) => {
      e.preventDefault()
      if ($('askSend').disabled) return
      const text = $('askInput').value
      $('askInput').value = ''; state.draft = ''
      send(text)
    }
    drawTop(); drawLog(true)
    await load()
  },
}
