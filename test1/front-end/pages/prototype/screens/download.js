// CVT_DOWNLOAD_01 다운로드: 결과물을 받아 간다.
// 받은 뒤에도 7일(일주일) 동안은 서버에 두어 다시 받을 수 있게 하고, 7일이 지나면 원본·결과물을 자동으로 지운다.
// (받지 않아도 완성 후 7일이 지나면 지운다. "지금 바로 삭제"로 미리 지울 수도 있다.)
let downloadState = { step: 'ready' } // ready: 받기 전 · done: 받음(7일 보관 중) · deleted: 삭제됨

function sampleDownload() {
  // 예시 오프라인 HTML 파일을 만들어 내려받기 (실제로는 zip 묶음)
  const job = Store.job || { name: '판넬 조립 작업지침서' }
  const html = `<!doctype html><html lang="ko"><meta charset="utf-8"><title>${job.name} 교육</title>
<body style="font-family:sans-serif;max-width:720px;margin:40px auto">
<h1>${job.name} · 교육 콘텐츠 (예시)</h1><p>WI-Sync 시제품이 만든 예시 파일입니다. 실제로는 ${MADE_ITEMS}가 든 zip 묶음입니다.</p>
<ol>${VIDEO_STEPS.map((v) => `<li>${v.caption}</li>`).join('')}</ol></body></html>`
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([html], { type: 'text/html' }))
  a.download = 'wisync_course_sample.html' // 한글 파일명은 일부 브라우저에서 깨져서 영문으로
  document.body.appendChild(a)
  a.click()
  a.remove()
}

// 남은 시간 표시 (화면을 떠나면 멈춘다)
function startCountdown() {
  let left = (downloadState.step === 'done' ? 7 : 2) * 24 * 3600 - 1
  const el = document.getElementById('countdown')
  if (!el) return
  const timer = setInterval(() => {
    if (!document.body.contains(el)) return clearInterval(timer)
    left -= 1
    const d = Math.floor(left / 86400)
    const h = String(Math.floor((left % 86400) / 3600)).padStart(2, '0')
    const m = String(Math.floor((left % 3600) / 60)).padStart(2, '0')
    const s = String(left % 60).padStart(2, '0')
    el.textContent = `${d}일 ${h}:${m}:${s}`
  }, 1000)
}

// 서버 연결(LIVE): GET /api/manuals/{id}의 expires·downloaded로 보관 기간을 보여 준다.
// 받기는 GET /api/courses/{id}/package. 서버가 처음 받은 때를 기록하고 그때부터 7일 뒤 지운다.
const downloadLive = { manual: null, error: '', busy: false, deleted: false }

function liveCountdown() {
  const el = document.getElementById('countdown')
  if (!el || !el.dataset.end) return
  const tick = () => {
    if (!document.body.contains(el)) return clearInterval(timer)
    const left = Math.max(0, Math.floor(Number(el.dataset.end) - Date.now() / 1000))
    const d = Math.floor(left / 86400)
    const h = String(Math.floor((left % 86400) / 3600)).padStart(2, '0')
    const mi = String(Math.floor((left % 3600) / 60)).padStart(2, '0')
    const s = String(left % 60).padStart(2, '0')
    el.textContent = `${d}일 ${h}:${mi}:${s}`
  }
  const timer = setInterval(tick, 1000)
  tick()
}

async function mountLiveDownload() {
  const L = downloadLive
  const home = document.getElementById('home')
  const c = previewState.course
  if (L.deleted && L.deleted === c?.manual) { if (home) home.onclick = () => { L.deleted = false }; return }
  if (!c || c.manual !== Store.job?.id) return
  if (!L.manual || L.manual.id !== c.manual) {
    try { L.manual = await Api.manual(c.manual); L.error = '' } catch (err) { L.error = err.message }
    return render()
  }
  liveCountdown()
  // 받기를 누르면 서버가 받은 날을 기록하니, 잠시 뒤 다시 불러와 "다운로드했어요"로 바꾼다.
  const refresh = () => setTimeout(async () => {
    try { L.manual = await Api.manual(c.manual) } catch (err) { L.error = err.message }
    if (location.hash.startsWith('#/download')) render()
  }, 2500)
  for (const id of ['download', 'again']) { const a = document.getElementById(id); if (a) a.addEventListener('click', refresh) }
  const del = document.getElementById('delNow')
  if (del) del.onclick = async () => {
    if (!confirm('올린 지침서와 만든 결과물을 서버에서 지금 지울까요? 지운 뒤에는 되돌릴 수 없어요.')) return
    L.busy = true; render()
    try {
      await Api.removeManual(c.manual)
      L.deleted = c.manual; L.manual = null; L.error = ''; Store.job = null
    } catch (err) { L.error = err.message }
    L.busy = false; render()
  }
}

Pages['/download'] = {
  title: '다운로드',
  render() {
    if (LIVE) {
      const c = previewState.course
      const L = downloadLive
      if (L.deleted && L.deleted === c?.manual) {
        return `${header()}<main class="page narrow">${steps(4)}<div class="done-box"><div class="big-icon">✓</div>
          <h1>서버에서 삭제했어요</h1><p class="sub">올린 지침서와 만든 결과물을 WI-Sync 서버에서 모두 지웠어요. 받은 파일은 회사에서 보관해 주세요.</p>
          <a href="#/home" class="btn primary big" id="home">변환 작업으로</a></div></main>`
      }
      if (!c || c.manual !== Store.job?.id || c.status !== 'published') return header() + '<a class="btn" href="#/preview">미리보기에서 게시 상태 확인</a>'
      const m = L.manual && L.manual.id === c.manual ? L.manual : null
      const err = L.error ? `<div class="notice red small" role="alert">${esc(L.error)}</div>` : ''
      const file = `<div class="card file-card"><span class="doc-icon">🗂️</span><div class="grow"><strong>${esc(c.process)} · ${esc(c.version)}</strong>
        <div class="muted small">오프라인 HTML 묶음(ZIP) · 교육영상 · ${SHOW_GAME ? '미니게임 · ' : ''}퀴즈 · 검수기록.csv</div></div></div>`
      if (!m) return `${header()}<main class="page narrow">${steps(3)}<h1>다운로드</h1>${err}${file}<p class="muted">보관 기간을 불러오는 중…</p></main>`
      const left = `<b id="countdown" data-end="${m.expires}">${leftLabel(m)}</b>`
      if (m.downloaded) {
        return `${header()}<main class="page narrow">${steps(4)}${err}<div class="done-box"><div class="big-icon">✓</div>
          <h1>다운로드했어요</h1><p class="sub">파일이 잘 열리는지 확인해 주세요. 처음 받은 날(${ymd(m.downloaded)})부터 7일 동안 여기서 다시 받을 수 있어요.</p>
          <div class="card left">${file}
            <div class="row-between"><span>원본 · 추출 데이터 · 결과물</span><span class="badge yellow">7일 뒤 자동 삭제</span></div>
            <div class="notice orange small">⏱ ${left} 뒤 서버에서 자동으로 삭제돼요. 다시 받아도 기간은 늘지 않아요.</div>
            <div class="bottom-btns"><a class="btn big" id="again" href="${Api.packageUrl(c.id)}" download>다시 받기</a>
              <a href="#/home" class="btn primary big" id="home">변환 작업으로</a></div>
            <button class="link" id="delNow"${L.busy ? ' disabled' : ''}>${L.busy ? '삭제 중…' : '지금 바로 삭제하기 (홈의 "삭제"와 같아요)'}</button>
          </div></div></main>`
      }
      return `${header()}<main class="page narrow">${steps(3)}<h1>다운로드</h1>${err}
        <p class="sub">완성된 교육 콘텐츠를 받아 가세요. 받으면 받은 날부터 7일 동안 다시 받을 수 있고(다시 받아도 기간은 늘지 않아요), 그다음 서버에서 자동으로 지워져요.</p>
        ${file}
        <div class="card"><strong>받은 다음에는</strong><ol class="small">
          <li>ZIP 압축을 풀고 <b>index.html</b>을 열면 인터넷 없이 ${MADE_ITEMS}를 사용할 수 있어요.</li>
          <li>같은 매뉴얼의 <b>구판 묶음은 지워</b> 주세요.</li>
          <li>작업자가 <b>"학습 결과 내보내기"</b>로 저장한 CSV를 모아 <b>학습 결과</b> 메뉴에 올리면 표로 모아 봐요.</li></ol></div>
        <div class="notice orange small">⏱ 다운로드하지 않으면 올린 날부터 7일, ${left} 뒤 자동으로 삭제돼요.</div>
        <div class="bottom-btns"><a href="#/preview" class="btn big" id="back">‹ 뒤로 가기</a><a class="btn big" href="#/home" id="later">나중에 받기</a>
          <a class="btn primary big" id="download" href="${Api.packageUrl(c.id)}" download>다운로드</a></div></main>`
    }
    const job = Store.job || { name: '판넬 조립 작업지침서', rev: 'Rev.3', date: '2026-11-20' }
    const fileName = `${job.name}_${job.rev}_${(job.date || '2026-11-20').replace(/-/g, '')}개정_교육콘텐츠.zip`
    const st = downloadState.step
    if (st === 'deleted') {
      return `
        ${header()}
        <main class="page narrow">
          ${steps(4)}
          <div class="done-box">
            <div class="big-icon">✓</div>
            <h1>서버에서 삭제했어요</h1>
            <p class="sub">올린 매뉴얼과 만든 결과물은 WI-Sync 서버에서 모두 지웠어요. 받은 파일은 회사에서 보관해 주세요.</p>
            <div class="card left">
              <div class="row-between"><span>원본 PDF</span><span class="badge gray">삭제됨</span></div>
              <div class="row-between"><span>추출 데이터·검수 내용</span><span class="badge gray">삭제됨</span></div>
              <div class="row-between"><span>교육 콘텐츠 묶음</span><span class="badge gray">삭제됨</span></div>
            </div>
            <a href="#/home" class="btn primary big" id="home">변환 작업으로</a>
          </div>
        </main>`
    }
    if (st === 'done') {
      return `
        ${header()}
        <main class="page narrow">
          ${steps(4)}
          <div class="done-box">
            <div class="big-icon">✓</div>
            <h1>다운로드했어요</h1>
            <p class="sub">파일이 잘 열리는지 확인해 주세요. 7일 동안은 여기서 다시 받을 수 있어요.</p>
            <div class="card left">
              <div class="row-between"><strong>${fileName}</strong></div>
              <div class="row-between"><span>원본 PDF · 추출 데이터 · 결과물</span><span class="badge yellow">7일 뒤 자동 삭제</span></div>
              <div class="notice orange small">⏱ <b id="countdown">6일 23:59:59</b> 뒤 서버에서 자동으로 삭제돼요.</div>
              <div class="bottom-btns">
                <button class="btn big" id="again">다시 받기</button>
                <a href="#/home" class="btn primary big" id="home">변환 작업으로</a>
              </div>
              <button class="link" id="delNow">지금 바로 삭제하기 (홈의 "삭제"와 같아요)</button>
            </div>
          </div>
        </main>`
    }
    return `
      ${header()}
      <main class="page narrow">
        ${steps(3)}
        <h1>다운로드</h1>
        <p class="sub">완성된 교육 콘텐츠를 받아 가세요. 받으면 받은 날부터 7일 동안 다시 받을 수 있고(다시 받아도 기간은 늘지 않아요), 그다음 서버에서 자동으로 지워져요. 받지 않으면 올린 날부터 7일 뒤 지워져요.</p>
        <div class="card file-card">
          <span class="doc-icon">🗂️</span>
          <div class="grow">
            <strong>${fileName}</strong>
            <div class="muted small">판 ${job.rev} · 개정일 ${job.date || '2026-11-20'} · 오프라인 HTML 묶음 · 교육영상 5장면 · ${SHOW_GAME ? '미니게임 · ' : ''}퀴즈 15문항(사후·사전·다시 풀기) · 검수기록.csv · 약 18MB</div>
          </div>
        </div>
        <div class="card">
          <strong>받은 다음에는</strong>
          <ol class="small">
            <li>사내 공유 폴더나 USB로 현장 PC·태블릿에 복사하고, 압축을 풀어 <b>index.html</b>을 열어요. 인터넷이 없어도 돼요.</li>
            <li>태블릿에서 zip이 열리지 않으면 사내 웹 서버(공유 폴더의 웹 주소)에 풀어 두고 그 주소로 열어요.</li>
            <li>같은 매뉴얼의 <b>구판 묶음은 지워</b> 주세요. 작업자 화면 첫머리에 판·개정일이 보여요.</li>
            <li>작업자 학습 결과는 우리에게 오지 않아요. 작업자가 <b>"학습 결과 내보내기"</b>로 저장한 CSV를 모아 <b>학습 결과</b> 메뉴에 올리면 표로 모아 봐요.</li>
          </ol>
        </div>
        <div class="notice orange small">⏱ 다운로드하지 않으면 올린 날부터 7일, <b id="countdown">1일 23:59:59</b> 뒤 자동으로 삭제돼요.</div>
        <div class="bottom-btns">
          <a href="#/preview" class="btn big" id="back">‹ 뒤로 가기</a>
          <button class="btn big" id="later">나중에 받기</button>
          <button class="btn primary big" id="download">다운로드</button>
        </div>
        <p class="hint">시제품: 진짜 zip 대신 예시 HTML 파일 하나를 내려받아요.</p>
      </main>`
  },
  async mount() {
    bindLogout()
    if (LIVE) return mountLiveDownload()
    const st = downloadState.step
    if (st === 'deleted') {
      document.getElementById('home').onclick = () => { downloadState.step = 'ready' }
      return
    }
    startCountdown()
    if (st === 'done') {
      document.getElementById('again').onclick = sampleDownload
      document.getElementById('home').onclick = () => { downloadState.step = 'ready' }
      document.getElementById('delNow').onclick = () => { downloadState.step = 'deleted'; render() }
      return
    }
    document.getElementById('later').onclick = () => go('/home')
    document.getElementById('download').onclick = () => {
      sampleDownload()
      downloadState.step = 'done'
      render()
    }
  },
}
