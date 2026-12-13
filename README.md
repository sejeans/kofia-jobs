# kofia-jobs

금융투자협회 채용게시판(`www.kofia.or.kr/brd/m_96`)에서 제목에 "신입" 또는 "인턴"이 들어간 공고를 매일 모아 `data/kofia_jobs.json`에 저장한다.

KOFIA는 해외 IP 접속을 막는다. 2026-12-13에 확인한 결과, GitHub Actions(미국 Azure)와 Claude 클라우드에서는 접속이 안 되고 국내 PC에서는 된다. 그래서 수집은 국내 IP에서 돌린다. 지금은 집 PC의 작업 스케줄러로 돌리고(Oracle 가입 화면에 한국 리전이 없었음), 나중에 국내 VM을 구하면 아래 "VM 설치 순서"로 옮긴다. 적합도 판단과 노션 입력은 Claude의 매일 아침 작업이 이 JSON을 읽어서 한다.

## 집 PC(Windows)에서 돌리기 (현재 방식)

- 위치: `C:\Users\kingm\kofia-jobs`, 실행 파일: `run_windows.ps1`
- 작업 스케줄러 작업 이름: `kofia-jobs` (매일 06:30·18:30, 로그온 2분 뒤. 놓친 실행은 PC를 켜면 바로 실행)
- 로그: `logs\YYYY-MM.log`
- 수동 실행: `Start-ScheduledTask kofia-jobs`
- VM으로 옮기면: `Unregister-ScheduledTask kofia-jobs`

```
[집 PC 또는 국내 VM] 06:30·18:30
  → crawl.py → data/kofia_jobs.json → git push
[Claude 아침 작업]
  → raw.githubusercontent.com/sejeans/kofia-jobs/main/data/kofia_jobs.json 읽기
  → job-posting-tracker 규칙으로 적합도 판단 → 노션 "채용공고 트래커"
```

## JSON 형식

| 키 | 내용 |
|---|---|
| `status` | `ok` / `partial`(일부 실패) / `error`(목록을 한 장도 못 읽음) |
| `updated_at` | 마지막 수집 시각 (KST) |
| `errors` | 실패 내역 |
| `items[]` | 공고. `seq`, `회원사`, `제목`, `등록일`, `등록일시`, `접수기간`, `링크`, `사이트`, `첨부`, `내용`, `검색어`, `처음수집` |

최근 45일 안에 등록된 글을 수집하고, 60일이 지난 글은 지운다. 이미 상세를 읽은 글은 다시 읽지 않는다.

## VM 설치 순서

### 1. Oracle Cloud 가입

- https://www.oracle.com/cloud/free/ 에서 가입한다. 카드 인증이 있지만 Always Free 자원만 쓰면 청구되지 않는다.
- **홈 리전을 `South Korea North (Chuncheon)` 또는 `South Korea Central (Seoul)`로 고른다.** Always Free VM은 홈 리전에만 만들 수 있고, 홈 리전은 가입 뒤에 바꿀 수 없다.

### 2. VM 만들기

- Compute > Instances > Create instance
- Image: Ubuntu 24.04
- Shape: `VM.Standard.E2.1.Micro`(Always Free). 자리가 없으면 `VM.Standard.A1.Flex`(1 OCPU, 6GB, Always Free)
- SSH 키: "Generate a key pair"로 만들고 개인키를 내려받아 둔다
- 만든 뒤 Public IP를 확인한다

접속:

```
ssh -i <내려받은 개인키> ubuntu@<Public IP>
```

### 3. 설치 스크립트 실행 (VM 안에서)

```
curl -fsSLO https://raw.githubusercontent.com/sejeans/kofia-jobs/main/setup_vm.sh
bash setup_vm.sh
```

1. 처음 실행하면 공개키가 출력된다. GitHub > sejeans/kofia-jobs > Settings > Deploy keys > Add deploy key에 붙여넣고 **Allow write access**를 체크한다. 이 키는 이 레포 하나에만 쓸 수 있다.
2. `bash setup_vm.sh`를 다시 실행하면 clone, KOFIA 접속 확인, cron 등록, 첫 수집까지 한다.

### 4. 확인

- GitHub 레포에 `data: ... 수집` 커밋이 올라오는지 본다.
- VM 로그: `tail -f ~/kofia-jobs/logs/$(date +%Y-%m).log`

## 주의

- Oracle은 Always Free VM의 CPU 사용률이 7일 동안 계속 매우 낮으면 회수할 수 있다고 안내한다. 회수되면 2~3단계를 다시 하면 된다. Claude 아침 작업이 `updated_at`이 하루 넘게 멈춘 것을 알려주도록 해둔다.
- 요청 사이에 1초 간격을 두고, 하루 두 번만 돈다.
