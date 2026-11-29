# 누룽지 다이어리 · Windows PC 판

폰 앱(안드로이드)과 **같은 화면·같은 데이터**를 Windows 노트북에서 쓰고,
구글 드라이브로 폰과 PC 기록을 서로 맞추는 판입니다.

```
desktop/
  server.py                 PC 실행기 (파이썬 표준 라이브러리만 · 127.0.0.1 로만 열림)
  누룽지 다이어리 실행.bat    실행 파일 (파이썬이 없으면 자동 설치 시도)
  sync.js                   폰 ↔ PC 동기화 (앱 화면에 덧붙는 스크립트)
  pc.css                    넓은 화면 레이아웃 (폰 화면은 그대로)
  build_pc.py               패키지 묶기 → dist/Nurungji-Diary-PC-v*.zip
  apply_android.py          폰 앱(assets/www)에 동기화 넣기
  shift_patch.py            근무현황 6종(오전·오후·휴일근무·휴가·오후반차·휴무) 패치
```

## 만드는 법

```bash
python3 build_pc.py --client-id "…apps.googleusercontent.com" [--client-secret "GOCSPX-…"]
# → build/누룽지 다이어리 PC/  +  build/Nurungji-Diary-PC-v1.3.0.zip
```

`build_pc.py` 는 `app/src/main/assets/www`(저장소의 앱 화면)를 그대로 복사한 뒤
`pc.css`(넓은 화면)와 `sync.js`(동기화)만 덧붙입니다. **앱 화면 소스는 하나**이고,
폰 앱과 PC 판이 같은 `assets/www` 를 씁니다.

폰 앱에도 동기화를 넣으려면:

```bash
python3 apply_android.py --app <앱 폴더> --client-id "…" --version 1.3.0 --code 17
```

## PC 판이 하는 일

- `www/` 를 `http://127.0.0.1:8791` 로 서비스 (이 PC 안에서만 접근)
- 구글 OAuth(데스크톱 앱 · PKCE 루프백)로 드라이브 토큰을 `데이터/구글토큰.json` 에만 저장
- 화면의 드라이브 요청을 대신 보냄 (`/api/google`, `/api/upload`)
- 화면이 만든 JSON 사본을 `데이터/누룽지_다이어리_로컬백업.json` 에 1분마다 남김
  (브라우저 저장소를 지워도 처음 열 때 되살림)

## 동기화 방식

구글 드라이브의 **누룽지 다이어리 동기화** 폴더에:

| 파일 | 내용 |
|---|---|
| `nurungji_diary_sync.json` | 하루·달·월별 메모 기록 (사진은 이름만) |
| `nurungji_photo_<id>.jpg` | 사진 한 장씩 — **새 사진만 올리고, 없는 사진만 받는다** |

- **자동**: 앱을 열 때 · 고친 뒤 4초 · 창으로 돌아올 때 · 20초마다 조용히 확인
- **수동**: 백업 화면 → `지금 동기화`
- **규칙**: 같은 날짜·달 기록은 `updatedAt` 이 더 새로운 쪽(마지막에 고친 쪽)이 남는다.
  지운 날짜는 '지움 표시'로 양쪽에서 함께 지우고, 한 번에 많이 사라지면(전체의 20% 초과) 실수로 보고 지우지 않는다.
  진 쪽에 있지만 이긴 쪽 기록보다 **나중에 찍힌 사진**은 합쳐서 잃지 않는다.

## 꼭 알아 둘 것 — 클라이언트 ID는 폰과 PC가 같아야 함

구글 드라이브의 `drive.file` 권한은 **파일을 만든 OAuth 클라이언트 ID 에 묶입니다**(같은 프로젝트라도 클라이언트가 다르면 서로의 파일이 안 보임).
그래서 폰과 PC 가 **같은 '데스크톱 앱' 클라이언트 ID** 를 써야 합니다.
Google Cloud Console → `Nurungji Diary` 프로젝트 → 사용자 인증 정보 → OAuth 클라이언트 ID → **데스크톱 앱** 으로 하나 만들고,
그 값을 PC `config.json` 과 폰 `sync.js`(빌드 시 `--client-id`)에 같이 넣습니다. 리디렉션 URI 등록은 필요 없습니다.

> 동의 화면이 '테스트' 상태면 구글 정책상 리프레시 토큰이 **7일**마다 만료됩니다.
> '프로덕션'으로 올리면 해결되고, 그대로 두면 [연결]을 다시 눌러 복구합니다.

## 점검

```bash
python3 build_pc.py
python3 test_pc.py            # 화면·기본 동작 + 스크린샷(shots/)
python3 test_pc.py --sync     # 가짜 드라이브로 폰↔PC 양방향 동기화까지
python3 tools/shot_seed.py    # 시연용 기록을 넣고 화면 크기별 스크린샷
```

`test_pc.py --sync` 는 서버를 `--mock`(가짜 드라이브)으로 띄우고, 저장소가 분리된 브라우저 두 개를
'PC' 와 '폰' 으로 써서 ① PC 기록 → 드라이브 → 폰 ② 폰 수정 → 드라이브 → PC ③ 수정 후 자동 업로드 를 확인합니다.
