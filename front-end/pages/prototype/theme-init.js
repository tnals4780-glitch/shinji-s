// 저장한 테마(밝게/어둡게)를 화면을 그리기 전에 먼저 적용한다.
// 서버 보안 정책(CSP)이 HTML 안의 script를 막아서 파일로 분리했다.
try { var t = localStorage.getItem('wisync-theme'); if (t !== 'light' && t !== 'dark') t = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; document.documentElement.dataset.theme = t } catch (e) {}
