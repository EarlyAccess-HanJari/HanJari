<div align="center">

<img src="banner.png" alt="한자리 - 지금 오는 마을버스, 탈 수 있을까?" width="720">

<br>

**성북02·종로03 등교 정류장의 첫 버스 탑승 가능성 안내 서비스**

정류장을 고르고 내 앞 대기 인원을 입력하면<br>
첫·둘째 버스 도착 정보와 AI가 예측한 첫 버스 탑승 확률을 보여 줍니다.

<br>

![Python](https://img.shields.io/badge/Python-3.11-1D4F91?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.142-1D4F91?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-1D4F91?logo=react&logoColor=white)
![XGBoost](https://img.shields.io/badge/XGBoost-3.2-1D4F91)
![Status](https://img.shields.io/badge/서비스-공개_운영_중-FFC23D)

**[🚌 서비스 바로가기](https://161.33.132.80/)**

한성대학교 오픈소스 AI·SW 융합 프로젝트 · **팀 얼리액세스**

[소개](#-프로젝트-소개) · [기능](#-주요-기능) · [결과](#-검증-결과) · [실행](#-내-pc에서-실행하기) · [기술](#-기술-및-구조) · [OSS](#-오픈소스와-라이선스) · [팀](#-팀-소개) · [일정](#-진행-계획)

</div>

---

## 📌 프로젝트 소개

버스 앱은 "5분 뒤 도착"은 알려 주지만, **그 버스에 내가 탈 수 있는지**는 알려 주지 않습니다. 등교 시간 마을버스는 앞 정류장에서 이미 차서, 줄을 서도 못 타는 일이 많습니다. 탑승 여부는 도착 시간뿐 아니라 차내 인원과 내 앞 대기 인원에 달려 있습니다.

한자리는 도착 정보에 **탑승 확률과 판정(여유 · 빠듯함 · 어려움)** 을 더해, 기다릴지 다른 방법을 찾을지 판단하도록 돕습니다.

| 제공하는 것 | 제공하지 않는 것 |
| --- | --- |
| 성북02·종로03 **등교 방향 정류장 6곳**, 월~토(공휴일 제외) | 그 밖의 노선·정류장, 하교 방향, 일요일·공휴일 예측 |
| 첫·둘째 버스 도착 정보, 첫 버스 탑승 예측 | 도보 시간을 포함한 개인별 예측 |
| 내 앞 대기 인원 직접 입력 (0~40명) | 대기열 촬영, 위치 추적, 개인정보 수집 |
| 로그인 없는 모바일·PC 반응형 웹 | 앱, 로그인, 결제, 좌석 예약, 사용자 직접 탑승 기록 |

> [!NOTE]
> 예측 결과는 판단을 돕는 **참고 정보이며 실제 탑승을 보장하지 않습니다.**

## ✨ 주요 기능

| 기능 | 내용 |
| --- | --- |
| 도착 정보 | 첫 버스의 남은 시간·차내 인원·남은 정류장·갱신 시각, 둘째 버스 도착 시간 |
| 대기 인원 입력 | 내 앞 대기 인원 0~40명, 빠른 선택(0·3·5·10·15·20명), 바꾸면 0.25초 뒤 다시 조회 |
| 탑승 확률 | 첫 버스 탑승 확률과 판정 색·안내 문구, 도착 때 예상 인원 |
| 앞·뒤 정류장 | 같은 노선 다른 정류장의 도착 정보와 탑승 확률 |
| 자동 갱신 | 평소 30초, 버스가 가까우면 5초, 오류 때 60초 뒤 재시도, 숨긴 탭은 멈춤 |
| 보류·상태 안내 | 자료가 180초를 넘었거나 일요일·공휴일·검증 부족이면 확률을 보류하고 이유를 안내 |
| 매일 재학습 | 매일 01:00 자료 점검 → 어제 운행 채점 → 재학습 → 지금 모델보다 나쁘지 않을 때만 교체 |

## 📊 검증 결과

| 항목 | 결과 | 기준 |
| --- | --- | --- |
| 도착 인원 평균 오차 | **2.69명** (지금 인원을 그대로 쓰면 4.26명) | 운영 서버 일일 채점, 9/29~11/24 57일 |
| '여유' 판정 때 탑승 가능 비율 | **99.1%** | 12/1 운행, 서울시 API 인원으로 계산 |
| '여유'인데 못 탄 버스 (녹십자약국) | **43 → 24대** | 10/26~11/09 전진 검증, 내 앞 10명 기준 |
| 자동 시험 | **376개 통과, 실패 0** (ML 181 · 백엔드 9 · 화면 186) | PR마다 GitHub Actions |

> 정확도는 서울시 API의 차내 인원으로 계산한 값이며, 눈으로 센 탑승 수가 아닙니다. 현장 확인은 조원 4명이 등교하며 직접 기록했습니다.

## 🚀 내 PC에서 실행하기

**Python 3.11**이 필요합니다. 저장소 최상위 폴더에서 실행하세요.

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-runtime.txt
.\.venv\Scripts\python.exe scripts/run_local.py
```

<details>
<summary><b>macOS · Linux</b></summary>

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-runtime.txt
.venv/bin/python scripts/run_local.py
```

</details>

브라우저에서 [http://127.0.0.1:8000](http://127.0.0.1:8000)을 열면 됩니다. 종료는 `Ctrl+C`입니다.

> [!TIP]
> 기본 실행은 **API 키가 필요 없는 샘플 모드**입니다. 저장해 둔 자료를 쓰므로 지금 버스 상황과는 다르고, 실시간 수집이나 자동 학습은 시작하지 않습니다.

> [!WARNING]
> `hanjari/src/collect.py`(수집기)와 `hanjari-ml/ops/install.sh`는 **운영 서버 전용**입니다. 다른 곳에서 실행하면 API 하루 한도를 넘기거나 시스템 설정이 바뀝니다.

화면 수정과 빌드는 [프론트엔드 안내](hanjari-web/frontend/README.md), 서버 구성은 [운영 안내](deployment/README.md)를 참고하세요.

## 🛠 기술 및 구조

사용자가 조회할 때마다 외부 API를 부르지 않고, **30초마다 미리 수집해 둔 자료**로 확률을 계산합니다. 수집·학습·예측·화면이 모두 메모리 1GB 서버 한 대에서 돌아갑니다.

```mermaid
flowchart LR
    A[서울시 버스 API] --> B[수집기<br>30초마다]
    B --> C[날짜별 파일 저장]
    C --> D[매일 01:00<br>채점·재학습]
    D --> E[XGBoost 모델]
    C --> F[FastAPI 예측]
    E --> F
    F --> G[React 화면]
    G -->|정류장 · 내 앞 대기 인원| F
```

**예측 방법:** 지금 인원에 남은 정류장의 평균 승하차를 더한 규칙 예측을 기준으로, XGBoost가 그 규칙이 틀리는 양을 분위수 11개(5~95%와 위 꼬리 98·99%)로 배워 **도착 때 차내 인원의 분포**를 냅니다. 내 앞 대기 인원까지 정원 안에 들어올 확률이 탑승 확률입니다. 바로 앞 버스 전용 보정, 큰 수업 직전 몰림, 실제로 꽉 차는 정원(성북02 일반 35·저상 50명, 종로03 52·54명)을 반영합니다.

| 구분 | 주요 기술 |
| --- | --- |
| Frontend | React · TypeScript · Vite |
| Backend | Python · FastAPI |
| AI / Data | XGBoost · pandas · NumPy · scikit-learn · DVC |
| Infra | Oracle Cloud Ubuntu · nginx(HTTPS) · systemd |

```text
HanJari/
├── hanjari/          # 버스 정보 수집기 (운영 서버 전용)
├── hanjari-ml/       # 자료 처리, 모델 학습·예측, 운영 스크립트
├── hanjari-web/
│   ├── backend/      # FastAPI 예측 API
│   └── frontend/     # React 화면 (dist/는 배포본)
├── deployment/       # 운영 서버 구성 기록과 검증 결과
├── docs/plan/        # PRD·WBS·마일스톤
└── scripts/          # 로컬 실행기 (run_local.py)
```

## 📦 오픈소스와 라이선스

| OSS | 활용 | License |
| --- | --- | --- |
| [XGBoost](https://github.com/dmlc/xgboost) | 도착 승객 수 분포 예측 (운영 모델) | Apache-2.0 |
| [scikit-learn](https://github.com/scikit-learn/scikit-learn) | 날짜별 검증, 오차·확률 평가 | BSD-3-Clause |
| [LightGBM](https://github.com/microsoft/LightGBM) · [CatBoost](https://github.com/catboost/catboost) | 같은 자료로 대안 모델 비교 | MIT · Apache-2.0 |
| [FastAPI](https://github.com/fastapi/fastapi) | 예측 API, 입력 검사 | MIT |
| [React](https://github.com/facebook/react) | 입력·결과·상태 안내 화면 | MIT |

정확한 버전은 [`requirements-runtime.txt`](requirements-runtime.txt)와 [`package-lock.json`](hanjari-web/frontend/package-lock.json)에 고정되어 있습니다. OSS 원본은 수정하지 않았고, 활용 예제와 실행 문서를 공개하는 방식으로 기여합니다.

**라이선스:** 코드는 [MIT](LICENSE)입니다. 서울특별시 공공데이터(공공누리 1유형)를 사용하며 출처는 [서울 열린데이터광장](https://data.seoul.go.kr)입니다.

## 👥 팀 소개

**얼리액세스 · EarlyAccess**

| 팀원 | 역할 | 주요 담당 |
| --- | --- | --- |
| 황정원 | PM / 팀장 | 일정·문서·통합, 프론트엔드 |
| 최지용 | AI / Data | 자료 수집, XGBoost 모델·자동 재학습, 현장 평가 |
| 유민준 | Backend / OSS | 백엔드·배포, OSS 점검 |
| 서재현 | Frontend / QA | 프론트엔드·UI, 모바일·PC 시험 |

## 🗓 진행 계획

| 주차 | 기간 | 주요 작업 | 상태 |
| :---: | :---: | --- | :---: |
| 1 | 8/31~9/6 | 팀 구성, 문제·범위 조사 | ✅ |
| 2 | 9/7~9/13 | 버스 API 응답·사용자 불편 조사 | ✅ |
| 3 | 9/14~9/20 | Charter·PRD·WBS 초안, OSS 검토, 수집 설계 | ✅ |
| 4 | 9/21~9/27 | 수집·전처리, 기준 모델, UI·API 설계 | ✅ |
| 5 | 9/28~10/4 | XGBoost 비교, 연결 시제품 검토 | ✅ |
| 6 | 10/5~10/11 | Git·DVC 정비, 자동 학습 구성 | ✅ |
| 7 | 10/12~10/18 | 화면·서버·모델 연결, 시험 항목 정리 | ✅ |
| 8 | 10/19~10/25 | **중간발표(10/21)** | ✅ |
| 9 | 10/26~11/1 | 문서 현행화, 최신 화면 재시험, MIT 라이선스 적용 | ✅ |
| 10 | 11/2~11/8 | 둘째 버스 표시, HTTPS 적용, 관측 기록표 공유 | ✅ |
| 11 | 11/9~11/15 | 조원 4명 현장 평가, 성능 시험, 불편 개선 | ✅ |
| 12 | 11/16~11/22 | 모델 비교, 학습 메모리 절감 | ✅ |
| 13 | 11/23~11/29 | 평가 결과 정리, PR마다 자동 시험, **개발 완료(11/25)** | ✅ |
| 14 | 11/30~12/6 | 최종 시험·보안 점검, 문서 마감(12/1), **산출물 제출(12/2)** | ✅ |
| 15 | 12/7~12/13 | 시연 준비, **최종발표(12/9)**, 회고 | ⏳ |

<sub>✅ 완료 · ⏳ 예정 (2026년)</sub>

---

<div align="center">
<sub>Project Charter v2.0 · PRD·WBS·마일스톤 v2.0(2026.12.02) 기준 · README 작성일 2026.12.02</sub>
</div>
