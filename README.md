# 오늘의 진료실

[브리핑 열기](https://joshuajung0527.github.io/onul-clinic/) · [최근 업데이트 실행 기록](https://github.com/joshuajung0527/onul-clinic/actions/workflows/daily.yml) · [발행본 변경 기록](https://github.com/joshuajung0527/onul-clinic/commits/main/static/data/digest.json)

미용 시술과 레이저 치료에 관심 있는 의사를 위한 한국어 아침 읽을거리입니다. 논문은 PubMed, 영상은 해당 유튜브 채널, 건강관리 팁은 내용을 확인한 기관의 원문으로 연결됩니다.

## 매일 아침 확인하기

- **임상 문헌**에서 연구 주제와 출판일, 학술지, 연구 유형을 확인하고 제목을 눌러 원문 기록을 엽니다. 연구를 저장하면 같은 기기의 같은 브라우저에서 다시 읽을 수 있습니다.
- **건강관리**에는 질병관리청, 미국피부과학회, 미국 질병통제예방센터, 세계보건기구의 자료에서 고른 팁이 나옵니다. 첫 번째 팁은 한국 날짜를 기준으로 매일 바뀝니다. 질병관리청이 ‘이달의 건강정보’에 새로 올린 자료도 매일 확인해 최근 세 편을 연결합니다.
- **건강 유튜브**에는 닥터조의 건강이야기, 닥터쓰리, 닥터덕의 최신 공개 영상이 나옵니다. 제목은 각 채널이 게시한 표현입니다.

## 수집과 발행

GitHub Actions가 매일 **한국 시간 오전 6시 17분**에 실행되도록 설정되어 있습니다. GitHub의 실행 대기 시간에 따라 발행 시각은 달라질 수 있습니다. 사이트를 열어 두거나 개인 컴퓨터를 켜 둘 필요가 없습니다.

1. Python이 NCBI E-utilities에서 최근 약 6개월의 문헌을 검색합니다. 온라인 출판일을 우선하며 레이저 치료와 미용 시술 양쪽에서 최신 문헌을 고릅니다. ‘초록 요약’은 원문 초록을 확인해 작성한 한국어 설명입니다. 새 문헌은 연구 유형별 독해 안내를 먼저 표시하며, 초록 요약은 `scripts/clinical_notes.json`에서 PMID별로 추가할 수 있습니다.
2. 세 유튜브 채널의 공개 Atom 피드에서 영상 제목과 게시일, 링크를 가져옵니다.
3. 일일 읽을거리를 `static/data/digest.json`에 기록하고 GitHub에 커밋한 뒤 `static/`을 GitHub Pages에 배포합니다. 수집에 실패한 출처는 이전 자료와 마지막 성공 시각을 유지하고 화면에 상태를 표시합니다.

발행 기록은 이 저장소의 Actions 탭에서 확인할 수 있습니다. 저장소 관리자는 **Daily medical reading → Run workflow**로 즉시 다시 수집할 수 있습니다.

## 로컬 실행

Python 3.13 표준 라이브러리만 사용합니다. 저장소 루트에서 실행합니다.

```sh
python -m unittest discover -s tests
python -m scripts.refresh
python -m http.server 8000 --directory static
```

브라우저에서 `http://localhost:8000`을 엽니다. 기존 발행본을 확인할 때는 서버만 실행해도 됩니다.

검색 범위는 `scripts/clinical.py`, 채널 목록은 `scripts/videos.py`, 건강관리 팁과 출처는 `static/data/health.json`에서 관리합니다.
