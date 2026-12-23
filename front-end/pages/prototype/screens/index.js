// 시제품 안내용 첫 화면: 화면 목록
Pages['/'] = {
  title: '화면 목록',
  render() {
    const rows = [
      ['COM_LOGIN_01', '로그인 (이메일)', '#/login'],
      ['COM_SIGNUP_01', '회원가입 (직원)', '#/signup'],
      ['COM_SIGNUP_01', '이메일 인증 (다음은 관리자 승인)', '#/verify'],
      ['COM_PWFIND_01', '비밀번호 찾기', '#/pwfind'],
      ['COM_PWRESET_01', '비밀번호 재설정 (메일 링크)', '#/pwreset'],
      ['COM_MYINFO_01', '내 정보 (비밀번호·알림 메일·탈퇴)', '#/me'],
      ['CVT_HOME_01', '변환 작업 홈', '#/home'],
      ['CVT_UPLOAD_01', '매뉴얼 업로드', '#/upload'],
      ['CVT_REVIEW_01', '내용 확인(검수)', '#/review'],
      ['CVT_PREVIEW_01', '콘텐츠 미리보기', '#/preview'],
      ['CVT_EDIT_01', '직접 수정 (정리 내용·영상·퀴즈)', '#/edit'],
      ['CVT_PUBLISH_01', '게시', '#/publish'],
      ['LRN_VIDEO_01', '학습 · 영상', '#/learn/video'],
      ['LRN_QUIZ_01', '학습 · 퀴즈', '#/learn/quiz'],
      ['CVT_RESULT_01', '학습 결과 (작업자 CSV 모아 보기)', '#/results'],
      ['PKG_HOME_01', '안 쓰는 화면 · 교육영상 목록', '#/pkg'],
      ['PKG_VIDEO_01', '안 쓰는 화면 · 영상 보기', '#/pkg/video'],
      ...(SHOW_GAME ? [['PKG_GAME_01', '안 쓰는 화면 · 미니게임', '#/pkg/game']] : []),
      ['PKG_QUIZ_01', '안 쓰는 화면 · 퀴즈 (사전 평가 겸용)', '#/pkg/quiz'],
      ['PKG_DONE_01', '안 쓰는 화면 · 학습 완료', '#/pkg/done'],
      ['CVT_DOWNLOAD_01', '안 쓰는 화면 · 다운로드', '#/download'],
      ['ADM_MEMBER_01', '관리 · 직원 관리 (가입 승인)', '#/admin/members'],
      ['ADM_SERVER_01', '관리 · 서버 상태', '#/admin/server'],
    ]
    return `
      <main class="page narrow">
        ${BRAND_LOGO}
        <h1>WI-Sync 웹 시제품 (B2B)</h1>
        <p class="sub">회사 관리자가 매뉴얼을 올려 교육 영상·퀴즈로 만들고 게시하면, 직원이 학습 메뉴에서 배우는 방식입니다. 프로그램은 회사 서버에 설치하고, 자료는 관리자가 지울 때까지 남습니다.
        기능 없이 모양과 화면 이동만 확인합니다. 데이터는 모두 가상값입니다.</p>
        <a href="#/login" class="btn primary big">로그인부터 시작하기</a>
        <div class="table-wrap"><table class="table">
          <thead><tr><th>화면 ID(임시)</th><th>화면</th><th>주소</th></tr></thead>
          <tbody>${rows.map(([id, name, href]) => `
            <tr><td class="mono">${id}</td><td><a href="${href}">${name}</a></td><td class="mono">${href}</td></tr>`).join('')}
          </tbody>
        </table></div>
        <p class="muted small">로그인이 필요한 화면은 로그인 전에 누르면 로그인 화면으로 갑니다. 관리자는 admin@example.com, 작업자는 worker@example.com으로 로그인하고 비밀번호는 아무거나 넣으면 됩니다. 작업자는 학습 화면과 내 정보만 열립니다.</p>
      </main>`
  },
}
