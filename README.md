# 오늘의 진료실

[브리핑 열기](https://joshuajung0527.github.io/onul-clinic/) · [최근 업데이트 실행 기록](https://github.com/joshuajung0527/onul-clinic/actions/workflows/daily.yml) · [발행본 변경 기록](https://github.com/joshuajung0527/onul-clinic/commits/main/static/data/digest.json)

미용 시술과 레이저 치료에 관심 있는 의사를 위한 한국어 아침 읽을거리입니다. 논문은 PubMed, 영상은 해당 유튜브 채널, 건강관리 팁은 내용을 확인한 기관의 원문으로 연결됩니다.

## 매일 아침 확인하기

- **임상 문헌**에서는 시술군을 선택하거나 한글·영문 검색어로 관심 있는 연구를 찾습니다. 한국어로 연구 결과와 한계를 읽고, 영문 원제와 학술지 이름은 ‘영문 원제 보기’에서 확인합니다. 관심 있는 연구는 북마크로 같은 기기에 저장할 수 있습니다.
- **진료 참고자료**에는 기미 레이저 후 재발, 필러 효과의 지속 기간, 시술 뒤 이상사례처럼 진료 중 생기는 질문별로 국내 학회 자료와 원저, 체계적 문헌고찰, 안전성 공지를 모았습니다. 각 항목에 원문의 언어와 연도, 근거의 한계를 표시합니다.
- **건강관리**에는 질병관리청, 미국피부과학회, 미국 질병통제예방센터, 세계보건기구의 자료에서 고른 팁이 나옵니다. 첫 번째 팁은 한국 날짜를 기준으로 매일 바뀝니다. 질병관리청이 ‘이달의 건강정보’에 새로 올린 자료도 매일 확인해 최근 세 편을 연결합니다.
- **건강 유튜브**에서는 닥터조, 닥터쓰리, 닥터덕 영상의 주요 발언을 한국어로 읽을 수 있습니다. 시간 표시를 누르면 해당 발언부터 재생됩니다. ‘요약 출처’에서 자막과 제작자 설명을 구별할 수 있습니다. 영상의 주장과 진료지침을 대조한 항목에는 ‘근거 확인’ 링크가 붙습니다.

## 수집과 발행

GitHub Actions가 매일 **한국 시간 오전 6시 17분**에 실행되도록 설정되어 있습니다. GitHub의 실행 대기 시간에 따라 발행 시각은 달라질 수 있습니다. 사이트를 열어 두거나 개인 컴퓨터를 켜 둘 필요가 없습니다. 열린 화면도 15분마다 새 판을 확인합니다. 탭으로 돌아왔을 때 마지막 확인 후 15분이 지났으면 바로 확인합니다.

1. Python이 PubMed에서 최근 약 18개월간 발표된 임상 문헌을 검색합니다. 레이저·IPL, 필러·콜라겐 자극제, 보툴리눔 톡신, 고주파·집속초음파, 박피·마이크로니들링을 나눠 검색하고 비교 연구와 문헌고찰을 포함해 최대 50편을 고릅니다. 같은 논문은 한 번만 싣습니다. ‘초록 요약’은 원문 초록을 확인해 작성한 한국어 설명입니다. 새 문헌은 공개 번역 모델로 영문 제목과 초록의 주요 문장을 옮기고 자동번역임을 표시합니다. 번역을 아직 확인하기 어려운 항목에는 한국어 주제와 읽을 때 확인할 점을 표시합니다.
2. 세 채널의 공개 피드와 유튜브에 표시되는 한국어 자막을 확인합니다. 직접 검토한 요약을 우선하고, 새 영상에서는 발언 구간과 연결된 핵심 내용을 제공합니다. 유튜브에서 자막을 읽기 어려울 때는 FreeTranscriptAPI의 비로그인 무료 범위에서 같은 제목의 한국어 자막을 확인합니다. 자막을 확보하지 못하면 제작자가 작성한 구간 설명·영상 소개를 출처와 함께 표시합니다. 확인할 자료가 없는 영상은 그 상태를 표시합니다.
3. 일일 읽을거리를 `static/data/digest.json`에 기록하고 GitHub에 커밋한 뒤 `static/`을 GitHub Pages에 배포합니다. 수집에 실패한 출처는 이전 자료와 마지막 성공 시각을 유지하고 화면에 상태를 표시합니다.
4. 배포 후에는 공개 사이트가 방금 발행한 자료를 제공하는지 대조합니다. 별도 브라우저에서 메뉴·문헌 필터·보관함·건강관리 팁·영상 펼치기를 조작하고, 화면에 나오는 외부 링크를 점검합니다. 실행 기록의 **Verify the published site**에서 끊어진 링크와 외부 사이트의 접근 제한으로 확인을 보류한 링크를 볼 수 있습니다.

발행 기록은 이 저장소의 Actions 탭에서 확인할 수 있습니다. 저장소 관리자는 **Daily medical reading → Run workflow**로 즉시 다시 수집할 수 있습니다.

## 로컬 실행

Python 3.13과 Chrome을 사용합니다. 저장소 루트에서 실행합니다.

```sh
python -m pip install -r requirements-translation.txt playwright==1.55.0
python -m unittest discover -s tests
python -m scripts.clinical_translation --smoke-test
python -m scripts.video_summary_model --prepare
python -m scripts.refresh
python -m http.server 8000 --directory static
```

브라우저에서 `http://localhost:8000`을 엽니다. GitHub와 같이 새 문헌을 한국어로 번역하고 새 영상의 자막을 요약하려면 환경 변수 `ONUL_TRANSLATE=1`과 `ONUL_VIDEO_MODEL=1`을 설정합니다. 처음 실행할 때 공개 모델을 내려받아 캐시하며 로컬 CPU에서 처리합니다. 기존 발행본을 확인할 때는 서버만 실행해도 됩니다.

논문 번역에는 Tencent Hy-MT2를, 자막 요약에는 Qwen3를 사용합니다. 자막에서 뒷받침하는 문장과 시간을 찾은 요점만 표시합니다. [Hy-MT2 모델](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) · [Qwen3 모델](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)

검색 범위는 `scripts/clinical.py`, 채널 목록은 `scripts/videos.py`, 건강관리 팁은 `static/data/health.json`에서 관리합니다. 진료 질문별로 선정한 자료는 `static/data/practice-references.json`에서 편집합니다. 직접 확인한 요약은 논문 PMID별로 `scripts/clinical_notes.json`에, 유튜브 영상 ID별로 `scripts/video_notes.json`에 보관합니다.
