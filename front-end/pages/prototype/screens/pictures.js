// 원문 그림: 작업 단계에 넣을 그림을 원문 PDF의 쪽에서 고른다. 직접 수정(edit.js)과 내용 확인(review.js)에서 쓴다.
// 그림 파일은 따로 없고 몇 쪽 어느 자리인지만 서버에 적는다(back-end/pictures.py). 작업 사진(step.image)과는 다른 칸이다.
const MAX_PICTURES = 50 // 서버의 llm.py와 같다
const pictureName = (one) => (one ? `${one.label ? `${one.label} · ` : ''}${one.page}쪽` : '')
const pictureImage = (doc, id) => {
  const name = pictureName((doc.pictures || []).find((one) => one.id === id))
  return `<img class="picture" loading="lazy" src="${Api.picture(doc.id, id)}" alt="${esc(`원문 그림 ${name}`)}" title="${esc(name)}" />`
}

// 단계의 그림 목록 (직접 수정). emptied는 있던 그림을 모두 뺐는지
function pictureList(doc, step, emptied) {
  const ids = step.pictures || []
  return `<strong class="small" id="picturesTitle">원문 그림</strong>
    ${ids.length ? `<ul class="picture-list">${ids.map((id, i) => {
      const name = pictureName(doc.pictures.find((one) => one.id === id))
      return `<li>${pictureImage(doc, id)}<span class="small">${esc(name)}</span>
        <span class="step-tools"><button class="btn" type="button" data-picture-change="${i}" aria-label="${esc(name)} 그림 바꾸기">바꾸기</button>
        <button class="btn" type="button" data-picture-out="${i}" aria-label="${esc(name)} 그림 빼기">빼기</button></span></li>`
    }).join('')}</ul>` : `<p class="muted small">${emptied ? '그림을 모두 뺐어요. 이 단계는 그림 없이 둬요.' : '아직 그림이 없어요.'}</p>`}
    ${ids.length < MAX_PICTURES ? '<button class="btn" type="button" id="picture-add">그림 더하기</button>' : `<p class="muted small">그림은 한 단계에 ${MAX_PICTURES}개까지 넣을 수 있어요.</p>`}`
}
// onChange는 새 번호 목록을 받는다
function bindPictures(doc, step, onChange) {
  const ids = step.pictures || []
  const page = Number((step.locator?.match(/(\d+)쪽/) || [])[1]) || 1
  const find = (id) => doc.pictures.find((one) => one.id === id)
  document.querySelectorAll('[data-picture-change]').forEach((button) => (button.onclick = () => {
    const at = Number(button.dataset.pictureChange)
    pickPicture(doc, find(ids[at]), ids.filter((_, i) => i !== at),
      (id) => onChange([...new Set(ids.map((one, i) => (i === at ? id : one)))], `[data-picture-change="${at}"]`))
  }))
  document.querySelectorAll('[data-picture-out]').forEach((button) => (button.onclick = () => onChange(ids.filter((_, i) => i !== Number(button.dataset.pictureOut)), '#picture-add')))
  const add = document.getElementById('picture-add')
  if (add) add.onclick = () => pickPicture(doc, { page, box: null, label: '' }, ids, (id) => onChange([...new Set([...ids, id])], '#picture-add'))
}

// 원문 쪽에서 네모를 그려 그림을 고르는 창. now는 { page, box, label }, used는 이미 이 단계에 넣은 번호들, onPick은 그림 번호를 받는다
function pickPicture(doc, now, used, onPick) {
  document.getElementById('picker')?.remove()
  const before = document.activeElement
  let sizes = null // 쪽마다 [너비, 높이](pt)
  let page = now.page
  let box = now.box && [...now.box] // 쪽의 왼쪽 위에서 잰 [x0, y0, x1, y1](pt)
  document.querySelector('main').insertAdjacentHTML('beforeend', `<div class="modal-back" id="picker" role="dialog" aria-modal="true" aria-labelledby="pickTitle"><div class="modal picker">
    <h2 id="pickTitle">원문에서 그림 고르기</h2>
    <p class="muted small" id="pickHelp"></p>
    <div class="step-nav"><button class="btn" type="button" data-turn="-1" aria-label="이전 쪽">← 이전</button>
      <label class="small pick-page"><input type="number" id="pickPage" min="1" aria-label="쪽 번호" /> <span id="pickLast"></span></label>
      <button class="btn" type="button" data-turn="1" aria-label="다음 쪽">다음 →</button></div>
    <div class="pick-stage" tabindex="0" role="group" aria-label="원문 쪽. 화살표 키로 네모를 옮기고 Shift와 화살표 키로 크기를 바꿔요." aria-describedby="pickHelp">
      <img alt="" draggable="false" /><div id="pickKnown"></div><div class="pick-box" hidden></div></div>
    <label class="small">그림 이름 (선택)<input id="pickLabel" maxlength="200" value="${esc(now.label)}" placeholder="예: 볼트 위치" /></label>
    <div id="pickError" role="alert"></div>
    <div class="modal-btns"><button class="btn" type="button" id="pickNo" data-esc>취소</button><button class="btn primary" type="button" id="pickOk" disabled>이 그림 넣기</button></div>
  </div></div>`)
  const back = document.getElementById('picker'), $ = (selector) => back.querySelector(selector)
  const stage = $('.pick-stage'), image = $('.pick-stage img'), frame = $('.pick-box'), ok = $('#pickOk')
  const close = () => { back.remove(); if (before?.isConnected) before.focus({ preventScroll: true }) }
  const say = (text) => { $('#pickError').className = text ? 'error' : ''; $('#pickError').textContent = text }
  const size = () => sizes[page - 1]
  const place = (el, [x0, y0, x1, y1]) => {
    const [width, height] = size()
    Object.assign(el.style, { left: `${x0 / width * 100}%`, top: `${y0 / height * 100}%`, width: `${(x1 - x0) / width * 100}%`, height: `${(y1 - y0) / height * 100}%` })
  }
  const showBox = () => {
    frame.hidden = !box
    if (box) place(frame, box)
    ok.disabled = !box
  }
  const choose = (one) => { box = [...one.box]; $('#pickLabel').value = one.label; showBox() }
  const show = () => {
    const known = doc.pictures.filter((one) => one.page === page && !used.includes(one.id)) // 큰 것부터 놓아 작은 것을 누를 수 있게 한다
      .sort((a, b) => (b.box[2] - b.box[0]) * (b.box[3] - b.box[1]) - (a.box[2] - a.box[0]) * (a.box[3] - a.box[1]))
    image.src = Api.pageImage(doc.id, page)
    image.alt = `원문 ${page}쪽`
    $('#pickPage').value = page
    $('[data-turn="-1"]').disabled = page <= 1
    $('[data-turn="1"]').disabled = page >= sizes.length
    $('#pickHelp').textContent = `그림의 한쪽 구석에서 반대쪽 구석까지 끌어 네모를 그려 주세요.${known.length ? ' 점선 네모를 누르면 그 그림을 바로 골라요.' : ''}`
    $('#pickKnown').replaceChildren(...known.map((one) => {
      const button = Object.assign(document.createElement('button'), { type: 'button', className: 'pick-known', title: pictureName(one), onclick: () => choose(one) })
      button.setAttribute('aria-label', `${one.label || '이름 없는 그림'} 고르기`)
      place(button, one.box)
      return button
    }))
    showBox()
  }
  const turn = (to) => {
    if (!sizes) return
    to = Math.min(Math.max(Math.trunc(to) || page, 1), sizes.length)
    if (to !== page) { page = to; box = null }
    say('')
    show()
  }
  back.querySelectorAll('[data-turn]').forEach((button) => (button.onclick = () => turn(page + Number(button.dataset.turn))))
  $('#pickPage').onchange = (event) => turn(Number(event.target.value))
  image.onerror = () => say('원문 쪽을 불러오지 못했어요. 창을 닫고 다시 열어 주세요.')

  // 끌어서 네모 그리기. 조금 움직인 것은 누른 것으로 본다
  let from = null
  const spot = (event) => {
    const area = image.getBoundingClientRect()
    return [[event.clientX, area.left, area.width], [event.clientY, area.top, area.height]].map(([at, start, length], i) => Math.min(Math.max((at - start) / length, 0), 1) * size()[i])
  }
  stage.onpointerdown = (event) => { if (sizes && event.isPrimary && event.button === 0) from = { at: spot(event), x: event.clientX, y: event.clientY, old: box, moving: false } }
  stage.onpointermove = (event) => {
    if (!from || !event.isPrimary) return
    if (!from.moving && Math.hypot(event.clientX - from.x, event.clientY - from.y) < 5) return
    if (!from.moving) { from.moving = true; stage.setPointerCapture(event.pointerId) } // 처음부터 잡으면 점선 네모를 누를 수 없다
    const to = spot(event)
    box = [Math.min(from.at[0], to[0]), Math.min(from.at[1], to[1]), Math.max(from.at[0], to[0]), Math.max(from.at[1], to[1])]
    showBox()
  }
  const stop = () => {
    if (from?.moving && Math.min(box[2] - box[0], box[3] - box[1]) < 5) { box = from.old; showBox() } // 선처럼 가는 네모는 잘못 그린 것이다
    from = null
  }
  stage.onpointerup = stop
  stage.onpointercancel = () => { if (from?.moving) { box = from.old; showBox() } from = null }
  stage.onkeydown = (event) => {
    const [x, y] = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key] || []
    if (x === undefined || !sizes) return
    event.preventDefault()
    const [width, height] = size(), by = [x * width / 100, y * height / 100]
    if (!box) box = [width * 0.3, height * 0.35, width * 0.7, height * 0.65]
    else if (event.shiftKey) box = [box[0], box[1], Math.min(Math.max(box[2] + by[0], box[0] + 5), width), Math.min(Math.max(box[3] + by[1], box[1] + 5), height)]
    else {
      const [dx, dy] = [Math.min(Math.max(by[0], -box[0]), width - box[2]), Math.min(Math.max(by[1], -box[1]), height - box[3])]
      box = [box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy]
    }
    showBox()
  }

  $('#pickNo').onclick = close
  $('#pickLabel').onkeydown = (event) => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); ok.click() } }
  ok.onclick = async () => {
    ok.disabled = true
    say('')
    try {
      const saved = await Api.addPicture(doc.id, { page, box: box.map((value, i) => Math.min(value, Math.floor(size()[i % 2] * 100) / 100)), label: $('#pickLabel').value })
      if (!back.isConnected) return // 그사이 다른 화면으로 갔다
      if (!doc.pictures.some((one) => one.id === saved.id)) doc.pictures.push(saved)
      close()
      onPick(saved.id)
    } catch (err) {
      ok.disabled = false
      say(friendlyError(err.message))
    }
  }
  Api.pages(doc.id).then((list) => { sizes = list; $('#pickLast').textContent = `/ ${list.length}쪽`; turn(page) }).catch((err) => say(friendlyError(err.message)))
  stage.focus({ preventScroll: true })
}
