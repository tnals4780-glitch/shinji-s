// 서버 화면에서는 API 응답과 현재 탭의 세션 상태만 사용한다.

// 화면 객체를 모아 두는 곳 (각 화면 파일이 여기에 자기 화면을 등록한다)
const Pages = {}

// 로그인 상태·작업 상태 (브라우저 탭을 닫으면 지워진다)
const Store = {
  get company() { return JSON.parse(sessionStorage.getItem('company') || 'null') },
  set company(v) { sessionStorage.setItem('company', JSON.stringify(v)) },
  get job() { return JSON.parse(sessionStorage.getItem('job') || 'null') },
  set job(v) { sessionStorage.setItem('job', JSON.stringify(v)) },
}

// 내용 확인(검수) 분류 4가지
const REVIEW_GROUPS = [
  { type: '값이 다름', tone: 'orange', hint: '원문과 다르거나 원문끼리 다름' },
  { type: '값이 없음', tone: 'red', hint: '값·단위가 빠짐' },
  { type: '뜻이 애매함', tone: 'yellow', hint: '조건·근거가 분명하지 않음' },
  { type: '이름이 다름', tone: 'purple', hint: '같은 부품·공구를 다르게 부름' },
]
// 내용 확인 항목. diff = 어디가 어떻게 다른지 한 줄
// 발표용 정적 파일에서만 예시 데이터를 초기화합니다.
if (location.protocol === 'file:') {
  // 변환 작업 목록 (우리 서버에는 처리하는 동안만 남는다)
  window.SAMPLE_JOBS = [
    { id: 'j0', name: '분전함 점검 작업지침서', rev: 'Rev.1', date: '2026.12.21', left: 7, status: 'waiting', label: '대기 중 · 앞 순서 2개', note: '서버에서 차례로 처리해요 · 창을 닫아도 순서는 유지돼요' },
    { id: 'j1', name: '배전반 결선 작업지침서', rev: 'Rev.4', date: '2026.12.21', left: 7, status: 'converting', label: '변환 중 · 45%', note: '작업 단계별로 나누는 중 · 창을 닫아도 계속돼요' },
    { id: 'j2', name: '모터 정렬 작업지침서', rev: 'Rev.2', date: '2026.12.20', left: 6, status: 'failed', label: '변환 실패', note: '글자를 읽을 수 없는 스캔본이에요. 텍스트형 PDF로 다시 올려 주세요.' },
    { id: 'j3', name: '판넬 조립 작업지침서', rev: 'Rev.3', date: '2026.12.15', left: 1, status: 'review', label: '확인할 항목 5개', note: '내일 자동 삭제돼요 · 확인을 더 해야 하면 7일 연장(한 번)' },
    { id: 'j3b', name: '스위치 교체 작업지침서', rev: 'Rev.2', date: '2026.12.19', left: 5, status: 'making', label: '생성 중 · 영상·음성 60%', note: '확인한 값으로 영상·퀴즈를 만드는 중이에요' },
    { id: 'j3c', name: '절연 커버 장착 작업지침서', rev: 'Rev.1', date: '2026.12.18', left: 4, status: 'makefail', label: '생성 실패', note: '3단계 음성을 만들지 못했어요 · 확인한 값은 그대로 두고 다시 만들어요' },
    { id: 'j4', name: '차단기 교체 작업지침서', rev: 'Rev.1', date: '2026.12.17', left: 3, status: 'preview', label: '미리보기 중' },
    { id: 'j5', name: '케이블 결선 작업지침서', rev: 'Rev.2', date: '2026.12.16', left: 2, status: 'ready', label: '다운로드 대기' },
    { id: 'j6', name: '접지선 연결 작업지침서', rev: 'Rev.1', date: '2026.12.12', got: '2026.12.17', left: 3, status: 'downloaded', label: '다운로드함 · 12.17 받음' },
  ]

  window.REVIEW_ITEMS = [
    { type: '값이 다름', title: '접지선 연결 · 2단계 볼트 규격', page: 5, diff: '정리 M8 ↔ 원문 5쪽 M10',
      problem: '정리한 값(M8)이 원문 5쪽(M10)과 달라요.',
      source: '접지 단자는 M10 볼트로 고정한다.',
      candidates: [['M10', '5쪽 본문'], ['M8', '부품표']] },
    { type: '값이 다름', title: '부스바 체결 · 3단계 토크', page: 12, diff: '3쪽 40 N·m ↔ 12쪽 45 N·m',
      problem: '원문 두 곳에 값이 다르게 적혀 있어요.',
      source: 'M10 볼트는 45 N·m로 조인다.',
      candidates: [['40 N·m', '3쪽 표'], ['45 N·m', '12쪽 본문']] },
    { type: '값이 다름', title: '케이블 결선 · 3단계 피복 길이', page: 10, diff: '9쪽 12 mm ↔ 10쪽 15 mm',
      problem: '원문 두 곳에 값이 다르게 적혀 있어요.',
      source: '피복은 15 mm 벗긴다.',
      candidates: [['12 mm', '9쪽 그림'], ['15 mm', '10쪽 본문']] },
    { type: '값이 없음', title: '접지선 연결 · 3단계 토크 단위', page: 7, diff: '원문 7쪽 "25로 조인다" (단위 없음)',
      problem: '토크 값에 단위가 빠져 있어요.',
      source: '접지 단자는 25로 조인다.',
      candidates: [['25 N·m', '다른 단계 기준'], ['25 kgf·cm', '구판 표기']] },
    { type: '값이 없음', title: '케이블 결선 · 4단계 부품 번호', page: 9, diff: '원문 9쪽 부품 번호 없음',
      problem: '부품 번호가 적혀 있지 않아요.',
      source: '단자대에 케이블을 끼운다.',
      candidates: [['TB-20A', '9쪽 그림 표기'], ['TB-30A', '부품표']] },
    { type: '뜻이 애매함', title: '부스바 체결 · 5단계 작업 내용', page: 14, diff: '원문 14쪽 "적당히 조인다" (기준 없음)',
      problem: '"적당히 조인다"는 기준이 없어요.',
      source: '커버 나사를 적당히 조인다.',
      candidates: [['손으로 끝까지 조인 뒤 1/4바퀴', '14쪽 주석']] },
    { type: '뜻이 애매함', title: '케이블 결선 · 1단계 공구', page: 8, diff: '원문 8쪽 "전용 공구" (이름 없음)',
      problem: '"전용 공구"가 무엇인지 적혀 있지 않아요.',
      source: '전용 공구로 피복을 벗긴다.',
      candidates: [['와이어 스트리퍼', '공구표'], ['압착 공구', '공구표']] },
    { type: '이름이 다름', title: '부스바 체결 · 부품 이름', page: 11, diff: '3쪽 "부스바" ↔ 11쪽 "버스바"',
      problem: '같은 부품을 두 이름으로 불러요.',
      source: '버스바를 판넬 안쪽에 맞춘다.',
      candidates: [['부스바', '3쪽·부품표'], ['버스바', '11쪽']] },
  ]

  // 미리보기용 교육 콘텐츠
  window.VIDEO_STEPS = [
    { name: '1단계 부스바 위치 확인', caption: '판넬 안쪽 ①번 위치에 부스바를 맞춥니다.' },
    { name: '2단계 볼트 가체결', caption: '볼트 4개를 손으로 먼저 끼워 둡니다.' },
    { name: '3단계 토크 체결', caption: '토크 렌치를 40 N·m로 맞추고, ①번 볼트부터 조입니다.' },
    { name: '4단계 체결 마킹', caption: '조인 볼트에 마킹 펜으로 표시합니다.' },
    { name: '5단계 절연 커버 장착', caption: '절연 커버를 ②번 위치에 끼웁니다.' },
  ]
  window.GAME_STEPS = ['부스바 위치 확인', '볼트 가체결', '토크 체결', '체결 마킹', '절연 커버 장착']
  window.QUIZ = [
    { q: 'M10 볼트의 체결 토크는?', a: '40 N·m', step: '3단계', opts: ['25 N·m', '40 N·m', '45 N·m', '60 N·m'], why: '원문 3쪽 표 기준 40 N·m (내용 확인에서 고른 값)' },
    { q: '볼트를 조일 때 쓰는 공구는?', a: '토크 렌치', step: '3단계', opts: ['몽키 스패너', '토크 렌치', '전동 드릴', '압착 공구'], why: '정해진 힘으로 조이려면 토크 렌치를 쓴다.' },
    { q: '체결 마킹은 언제 하나요?', a: '토크 체결 후', step: '4단계', opts: ['가체결 전', '가체결 후', '토크 체결 후', '커버 장착 후'], why: '토크 체결을 마친 볼트에만 표시한다.' },
    { q: '토크 체결 시 주의사항은?', a: '재체결 금지', step: '3단계', opts: ['재체결 금지', '두 번 조이기', '손으로만 조이기', '순서 상관없음'], why: '이미 조인 볼트를 다시 조이면 토크가 달라진다.' },
    { q: '맨 마지막 작업은?', a: '절연 커버 장착', step: '5단계', opts: ['부스바 위치 확인', '토크 체결', '체결 마킹', '절연 커버 장착'], why: '5단계에서 절연 커버를 끼우면 끝난다.' },
  ]

  // ---- 결과물(오프라인 HTML 묶음) 안의 작업자 화면용 데이터 ----
  window.COURSES = [
    { name: '판넬 이동·고정', state: 'done', label: '완료 · 퀴즈 5/5' },
    { name: '부스바 체결', state: 'doing', label: '학습 중 · 퀴즈' },
    { name: '접지선 연결', state: 'lock', label: '앞 교육영상을 마치면 열려요' },
    { name: '케이블 결선', state: 'lock', label: '앞 교육영상을 마치면 열려요' },
    { name: '절연 커버 장착', state: 'lock', label: '앞 교육영상을 마치면 열려요' },
  ]
  // 미니게임: 여러 게임, 게임마다 바를 맞는 순서로 누른다
  window.GAMES = [
    { title: '부스바 체결 전체 순서', bars: GAME_STEPS },
    { title: '토크 체결 세부 순서', bars: ['토크 렌치 40 N·m 맞추기', '①번 볼트 조이기', '대각선 ③번 볼트 조이기', '나머지 볼트 조이기'] },
    { title: '절연 커버 장착', bars: ['체결 마킹 확인', '커버 위치 맞추기', '커버 끼우기'] },
  ]
  window.INFO_CARDS = [
    ['토크', '40 N·m'], ['공구', '토크 렌치'], ['부품', 'M10 볼트 4개'],
  ]
  window.RETRY_QUIZ = [
    { q: '토크 렌치를 몇 N·m에 맞춰 M10 볼트를 조이나요?', a: '40 N·m', step: '3단계', opts: ['30 N·m', '40 N·m', '45 N·m', '50 N·m'] },
    { q: '정해진 힘으로 볼트를 조이려면 무엇을 쓰나요?', a: '토크 렌치', step: '3단계', opts: ['토크 렌치', '육각 렌치', '니퍼', '드라이버'] },
    { q: '마킹 펜 표시는 어떤 볼트에 하나요?', a: '토크 체결을 마친 볼트', step: '4단계', opts: ['가체결한 볼트', '토크 체결을 마친 볼트', '모든 볼트', '느슨한 볼트'] },
    { q: '이미 조인 볼트는 어떻게 하나요?', a: '다시 조이지 않는다', step: '3단계', opts: ['한 번 더 조인다', '풀었다가 조인다', '다시 조이지 않는다', '손으로 확인 후 조인다'] },
    { q: '절연 커버를 끼우는 것은 몇 단계인가요?', a: '5단계', step: '5단계', opts: ['2단계', '3단계', '4단계', '5단계'] },
  ]
}
