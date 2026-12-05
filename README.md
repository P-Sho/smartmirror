# 스마트 뷰티 미러 (AI 뷰티 파인더)

거울 앞에서 얼굴을 촬영하면 **퍼스널컬러·피부 호수·피부타입**을 분석해 맞는 화장품을 추천하고,
들고 있는 화장품 라벨을 비추면 **OCR로 제품을 찾아** 정보를 보여주는 Jetson 기반 키오스크 앱입니다.

[![소개 영상 (2025 대만 이노테크 엑스포)](https://img.youtube.com/vi/yZlCFaUr7ds/hqdefault.jpg)](https://youtu.be/yZlCFaUr7ds)

▶ 이미지를 누르면 소개 영상(YouTube)이 열립니다.

## 수상
- 2026 말레이시아 국제 발명·혁신·기술 경진대회 (MINDS) **은상**
- 2025 대만 이노테크 엑스포 **동상**
- 2025 디지텍 캡스톤디자인 경진대회 **은상**
- 2025 영남이공대학교 RISE UP! 창업 아이디어 경진대회 **혁신상**
- 2025 AI 활용 콘텐츠 공모전 **금상** (퍼스널컬러 진단·피부타입 분석·화장품 추천 기능)

## 개요
| 항목 | 내용 |
|---|---|
| 기간 | 2025.06 ~ 2025.12 (캡스톤디자인) |
| 인원 | 8명 (개발 3명) |
| 하드웨어 | NVIDIA Jetson Nano + 웹캠 + 디스플레이 |
| 상태 | 2025.12 이후 후배 팀에 인계. 이 저장소는 제가 참여한 기간(2025.06~12)의 코드입니다 |
| 언어·도구 | Python · PyQt5 · OpenCV · dlib · scikit-learn · EasyOCR · SQLite |

## 내 역할
- **주 담당 — OCR 결과로 제품 찾기·유사 제품 추천** (`product_analysis_worker.py`)
  - OCR로 읽은 글자를 DB 제품명과 먼저 정확히 비교하고, 없으면 rapidfuzz 유사도 상위 5개로 후보를 찾음
  - 찾은 제품의 퍼스널컬러·피부타입으로 비슷한 제품 최대 9개를 추천
- **공동 — Jetson 개발 환경 구축(라이브러리 설치)**: apt 로 OpenCV·PyQt5 설치, 시스템 패키지를 쓰는 가상환경 구성,
  EasyOCR 를 위한 PyTorch(L4T) 설치 순서 정리 → [`install_jetson.sh`](install_jetson.sh)
- **오픈소스 퍼스널컬러 진단 모듈 통합** (아래 "사용한 오픈소스" 참고)
- 개발자 3명이 같은 기능을 각자 시도해 보고 동작하는 안을 채택하는 방식으로 진행

## 주요 기능
### 1. 얼굴 분석 → 맞춤 추천
```
홈 → 얼굴 촬영 → 분석 → 피부타입 설문 → 결과·추천
```
- 얼굴 검출: dlib 68점 랜드마크 (`res/shape_predictor_68_face_landmarks.dat`)
- 퍼스널컬러: 볼·눈썹·눈 영역 대표색을 K-Means 로 추출 → Lab/HSV 기준으로 웜/쿨 → 봄·여름·가을·겨울 **4종**
- 피부 호수: 피부톤을 추정해 파운데이션 호수 **20 ~ 23호**로 변환
- 피부타입: 설문으로 **건성·지성·민감성 3종** 판정
- 추천: 쿠션·파운데이션은 *피부타입 + 호수(±1)*, 립·아이는 *퍼스널컬러*로 필터 → 분류별 최대 6개

### 2. 제품 라벨 OCR → 제품 찾기
- EasyOCR(한/영)로 라벨 인식. 제품을 어떤 방향으로 들어도 읽도록
  **원본 · 90° · 180° · 270° · 좌우반전 5가지**를 모두 시도해 가장 좋은 결과 사용
- 인식된 글자를 rapidfuzz 퍼지 매칭으로 DB 제품명·브랜드와 비교해 제품을 찾음

| 원본 | 90° | 180° | 270° | 좌우반전 |
|---|---|---|---|---|
| ![](docs/ocr_sample/orig_overlay.jpg) | ![](docs/ocr_sample/rot90_overlay.jpg) | ![](docs/ocr_sample/rot180_overlay.jpg) | ![](docs/ocr_sample/rot270_overlay.jpg) | ![](docs/ocr_sample/flip_overlay.jpg) |

### 3. 제품 데이터
- SQLite `data/cosmetics.db` — 제품 **280개** (베이스 120 · 색조 160), 제품 이미지 `image/`

## 구조
```
main.py (PyQt5 화면 전환)
 ├─ webcam_thread/        웹캠 프레임을 화면에 전달하는 스레드
 ├─ ui_pages/             홈 · 촬영 · 로딩 · 설문 · 결과 화면
 ├─ analysis_worker.py    얼굴 분석 작업 (퍼스널컬러 · 호수)
 ├─ product_analysis_worker.py  라벨 OCR → 제품 매칭
 ├─ personal_color_analysis/    퍼스널컬러 진단 (오픈소스 기반)
 ├─ ocr/product_ocr.py    5방향 OCR
 └─ db_manager/database.py      SQLite 조회 · 추천 쿼리
```
분석은 화면과 분리된 작업(worker)에서 실행되고, 끝나면 결과를 화면으로 전달합니다 (성공/실패 신호 분리).

## 실행
```bash
# Jetson
bash install_jetson.sh
source .venv/bin/activate && python3 main.py

# PC (참고)
pip install -r requirements.txt
python main.py
```

## 문제와 해결
### 1. Jetson 라이브러리 버전 충돌
- **문제**: Jetson(ARM)에 OpenCV·PyQt5·PyTorch·EasyOCR 를 함께 설치하는 과정에서 라이브러리끼리 버전이 맞지 않아 설치·실행 오류가 반복됨
- **해결**: 함께 동작하는 버전 조합을 찾아 여러 차례 재설치하며 맞춤
  → OpenCV·PyQt5 는 apt 패키지 사용, 가상환경은 시스템 패키지를 공유, numpy 는 `1.24.4` 로 고정,
  PyTorch(L4T)를 먼저 설치한 뒤 EasyOCR 설치. 이 순서를 [`install_jetson.sh`](install_jetson.sh) 로 정리

### 2. 제품 라벨 OCR 인식률이 낮음
- **문제**: 라벨을 비춰도 제품명이 제대로 인식되지 않음
- **시도**: 5방향 회전·반전, 기울기 보정·이진화 전처리, 퍼지 매칭으로 보완
- **해결**: 웹캠을 **오토포커스 기능이 있는 캠으로 교체** → 가까이 비춘 라벨 글자가 선명하게 촬영되어 인식 개선

> **추가 개선점 (인계 후 코드 재점검에서 발견, 2026-12)**: 이 저장소 버전의 `ocr/product_ocr.py` 는 EasyOCR `allowlist` 에
> `"가-힣A-Za-z0-9+&- "` 를 넘기는데, 이 옵션은 범위가 아니라 글자 목록으로 해석되어 12개 글자(`가 힣 A Z a z 0 9 + & -` 공백)만 인식합니다.
> 디버그 로그(`ZZA- 9`, `a9a9 가`)도 이 글자들로만 나옵니다. `allowlist` 를 빼거나 실제 글자 목록(한글 음절·영문·숫자)을 넘기면 해결됩니다.

## 사용한 오픈소스
| 용도 | 프로젝트 | 라이선스 |
|---|---|---|
| 퍼스널컬러 진단 (`personal_color_analysis/` 의 color_extract · detect_face · personal_color · tone_analysis) | [starbucksdolcelatte/ShowMeTheColor](https://github.com/starbucksdolcelatte/ShowMeTheColor) | 명시 없음 |
| 피부톤 추정 | [ChenglongMa/SkinToneClassifier](https://github.com/ChenglongMa/SkinToneClassifier) (`skin-tone-classifier`) | GPL-3.0 |
| 얼굴 랜드마크 모델 | dlib `shape_predictor_68_face_landmarks` | iBUG 300-W 데이터 기반 (상업적 사용 제한) |
| OCR | [EasyOCR](https://github.com/JaidedAI/EasyOCR) | Apache-2.0 |

## 후속 작업
추천 데이터를 Java 웹 서비스로 옮기는 중 → [beauty-recommend-web](https://github.com/P-Sho/beauty-recommend-web) (Spring Boot · MyBatis · MySQL)
