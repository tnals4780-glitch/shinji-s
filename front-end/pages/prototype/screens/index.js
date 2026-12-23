// 시제품 안내용 첫 화면: 화면 목록
Pages['/'] = {
  title: '화면 목록',
  render() {
    const rows = [
      ['COM_LOGIN_01', '로그인 (이메일)', '#/login'],
      ['COM_SIGNUP_01', '회원가입 (일반)', '#/signup'],
      ['COM_SIGNUP_01', '이메일 인증 (회원가입 다음 단계)', '#/verify'],
      ['COM_PWFIND_01', '비밀번호 찾기', '#/pwfind'],
      ['COM_PWRESET_01', '비밀번호 재설정 (메일 링크)', '#/pwreset'],
      ['COM_MYINFO_01', '내 정보 (비밀번호 변경·알림 메일·탈퇴)', '#/me'],
      ['CVT_HOME_01', '변환 작업 홈', '#/home'],
      ['CVT_UPLOAD_01', '매뉴얼 업로드', '#/upload'],
      ['CVT_REVIEW_01', '내용 확인(검수)', '#/review'],
      ['CVT_PREVIEW_01', '콘텐츠 미리보기', '#/preview'],
      ['CVT_EDIT_01', '직접 수정 (정리 내용·영상·퀴즈)', '#/edit'],
      ['CVT_DOWNLOAD_01', '다운로드 (7일 동안 다시 받기)', '#/download'],
      ['CVT_RESULT_01', '학습 결과 (작업자 CSV 모아 보기)', '#/results'],
      ['PKG_HOME_01', '결과물 · 교육영상 목록', '#/pkg'],
      ['PKG_VIDEO_01', '결과물 · 영상 보기', '#/pkg/video'],
      ...(SHOW_GAME ? [['PKG_GAME_01', '결과물 · 미니게임', '#/pkg/game']] : []),
      ['PKG_QUIZ_01', '결과물 · 퀴즈 (사전 평가 겸용)', '#/pkg/quiz'],
      ['PKG_DONE_01', '결과물 · 학습 완료', '#/pkg/done'],
      ['ADM_MEMBER_01', '서버 관리 · 회원 관리', '#/admin/members'],
      ['ADM_JOB_01', '서버 관리 · 변환 작업 현황', '#/admin/jobs'],
      ['ADM_SERVER_01', '서버 관리 · 서버 상태', '#/admin/server'],
    ]
    return `
      <main class="page narrow">
        ${BRAND_LOGO}
        <h1>WI-Sync 웹 시제품 (B2B)</h1>
        <p class="sub">기업이 매뉴얼을 올리면 교육 콘텐츠로 바꿔 돌려주고, 서버에는 잠시만 두고 자동 삭제하는 방식입니다(올린 날부터 7일 안에 받지 않으면 삭제, 받으면 받은 날부터 7일 뒤 삭제).
        기능 없이 모양과 화면 이동만 확인합니다. 데이터는 모두 가상값입니다.</p>
        <a href="#/login" class="btn primary big">로그인부터 시작하기</a>
        <table class="table">
          <thead><tr><th>화면 ID(임시)</th><th>화면</th><th>주소</th></tr></thead>
          <tbody>${rows.map(([id, name, href]) => `
            <tr><td class="mono">${id}</td><td><a href="${href}">${name}</a></td><td class="mono">${href}</td></tr>`).join('')}
          </tbody>
        </table>
        <p class="muted small">로그인이 필요한 화면은 로그인 전에 누르면 로그인 화면으로 갑니다. PKG_로 시작하는 화면은 기업이 받는 오프라인 묶음 안의 작업자 화면이라 로그인 없이 열립니다. ADM_으로 시작하는 화면은 서버 관리자(시제품: server-admin@example.com, 비밀번호는 아무거나)로 로그인해야 열립니다.</p>
      </main>`
  },
}
