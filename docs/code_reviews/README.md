# 파일별 코드 리뷰·데이터 흐름 명세

`src/` 의 핵심 파일마다 문서 하나를 둔다. 경로는 원본 경로에 `.md` 를 붙인 것이다.
모두 커밋 `745e543`(감사 High 수정 직후) 기준이며, 줄 번호도 그 커밋의 것이다. 이후 docstring 추가(#34)로
줄 번호는 바뀌었으므로 함수 이름으로 찾는다. 코드를 실행하지 않고 읽기만으로 썼고, 확인하지 못한 주장은 "추정"으로 표시했다.

| 원본 | 문서 | 다루는 것 |
|---|---|---|
| `scrapers/base.py` | [base.py.md](src/krx_fundamentals_client/scrapers/base.py.md) | 공통 HTTP 계층, 쓰로틀·재시도 수명주기, 숫자 파서 |
| `scrapers/dart.py` | [dart.py.md](src/krx_fundamentals_client/scrapers/dart.py.md) | DART 엔드포인트별 흐름, corpCode 캐시 상태 기계, 필드 출처, 오류 매트릭스 |
| `scrapers/naver.py` | [naver.py.md](src/krx_fundamentals_client/scrapers/naver.py.md) | 네이버 투자지표·검색·컨센서스 파싱 |
| `scrapers/krx.py` | [krx.py.md](src/krx_fundamentals_client/scrapers/krx.py.md) | KRX OTP·CSV 경로와 차단 감지 |
| `easy.py` | [easy.py.md](src/krx_fundamentals_client/easy.py.md) | 동기 헬퍼, 이벤트 루프 분기, 종목명 해석 |
| `cli.py` | [cli.py.md](src/krx_fundamentals_client/cli.py.md) | argv → 렌더링 → 종료 코드 |
| `models/schemas.py` | [schemas.py.md](src/krx_fundamentals_client/models/schemas.py.md) | 모델·필드별 단위와 채우는 스크레이퍼 |
| `screening.py` | [screening.py.md](src/krx_fundamentals_client/screening.py.md) | 필터·정렬 규칙 |
| `frame.py` | [frame.py.md](src/krx_fundamentals_client/frame.py.md) | DataFrame 변환 |
| `__init__.py` | [__init__.py.md](src/krx_fundamentals_client/__init__.py.md) | 공개 API 목록 |

발견 사항 가운데 남은 것은 [ROADMAP](../../ROADMAP.md)과 GitHub 이슈로 옮겼다. 감사 등급은 [AUDIT_MASTER.md](../../AUDIT_MASTER.md)를 따른다.
