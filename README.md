# 와치메이트 MCP 서버

하원 시간표에서 아무도 아이를 맡지 않는 빈칸을 계산하는 MCP 도구 `find_pickup_gaps` 하나를 제공한다. 상태 분류(확정/대기/확정 후보/불가)는 에이전트가 하고, 시간 계산·검산·받는 사람 고르기·부탁 문장·표 그리기는 이 서버가 정해진 규칙대로 한다. 그래서 같은 입력에는 항상 같은 답이 나온다.

- 전송: MCP Streamable HTTP, 경로 `/mcp`, stateless, JSON 응답
- 상태 확인: `GET /health` → `ok`
- 저장하는 데이터 없음. 읽기 전용 도구

## 도구 입력

```json
{
  "period": "다음 주",
  "days": [
    {
      "day": "화",
      "pickup": "15:30",
      "parent_arrival": "16:30",
      "slots": [
        {"person": "가 보호자", "status": "확정", "start": "15:30", "end": "16:10"},
        {"person": "나 보호자", "status": "대기", "start": "16:10", "end": "16:30", "note": "아마 갈 수 있어"}
      ]
    }
  ]
}
```

- 본인 도착 시각을 모르면 `parent_arrival` 대신 `parent_free_at`(일정 끝·퇴근 시각)과 `travel_minutes`를 넣는다. 이동 시간이 없으면 계산하지 않고 물어보라고 돌려준다.
- 시각은 `15:30`, `4시 반`, `오후 4시`, `밤 12시`를 받는다. 오전·오후 없는 1시~9시는 오후로 읽고 "참고"에 적는다.
- 같은 사람의 답이 여러 번 오면 나중 답이 앞의 답을 덮는다. 시간 없는 `불가`는 그날 그 사람의 답을 모두 덮는다.
- 모르는 필드(`slot` 같은 오타)나 같은 요일 두 번은 오류로 돌려준다.

## 도구 출력

- 텍스트: 부모에게 그대로 보여 줄 마크다운. 제목과 하원·도착 시각 아래에 시간, 맡는 사람 순서의 표를 둔다. 빈칸도 같은 표의 한 줄이다. 대기·확정 후보·불가와 검산은 표 아래에 적는다.
- 구조화 데이터: 요일별 `need_minutes`, `confirmed_minutes`, `gap_minutes`, `check`(검산식), `gaps[]`(시각, 분, 받는 사람, 요청 종류, 문장).

받는 사람 규칙: ① 빈칸 바로 앞에 확정 담당이 끝나는 사람에게 "더 맡기" ② 빈칸 바로 뒤에 시작하는 사람에게 "일찍 오기" ③ 빈칸에 걸린 대기·확정 후보에게 "확인하기"(빈칸 전체에 걸렸을 때) 또는 "새로 맡기" ④ 아무도 없으면 부모가 고르게 한다. 그 시간에 불가인 사람은 고르지 않는다.

## 실행과 테스트

이 폴더(저장소 루트)에서:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt pytest httpx   # macOS·Linux는 .venv/bin/python
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m watchmate_mcp.server   # http://0.0.0.0:8000/mcp
```

Docker:

```bash
docker build -t watchmate-mcp .
docker run -p 8000:8000 watchmate-mcp
```

환경 변수

| 이름 | 기본값 | 설명 |
|---|---|---|
| `PORT` | 8000 | 서버 포트. Be My Agent MCP Server 배포에서는 8080을 쓸 수 없다 |
| `HOST` | 0.0.0.0 | |
| `MCP_ALLOWED_HOSTS` | 비움 | 쉼표 구분. 비우면 Host/Origin 검사를 끈다 |
| `MCP_ALLOWED_ORIGINS` | 비움 | `MCP_ALLOWED_HOSTS`를 쓸 때 허용할 Origin |

## Be My Agent에 붙이기

1. 빌더 콘솔의 **MCP Server 배포 → Git**으로 이 저장소를 올린다. 브랜치 `main`, Dockerfile 경로 `Dockerfile`, 컨테이너 포트 `8000`, MCP 경로 `/mcp`. 환경 변수는 넣지 않아도 된다. 릴리즈 → 검수 → 배포하기로 운영 중이 되면 Agent에서 고를 수 있다.
2. Agent 편집기에서 모델 카드 대신 **에이전트 카드**를 쓴다. 모델 카드는 도구를 부르지 못한다.
   - 모델 카드의 모델 출력 → 에이전트 카드 `모델`
   - 프롬프트 템플릿 → `지시문`, 채팅 입력 → `입력`, 세션 컨텍스트 → `세션 컨텍스트`
   - MCP 도구 카드(도구 모드 켜기, `find_pickup_gaps` 체크)의 도구 세트 → `도구`
   - 에이전트 카드 응답 → 채팅 출력
3. 지시문에 "find_pickup_gaps가 연결돼 있으면 상태만 분류해 이 도구로 계산하고, 결과 텍스트를 그대로 보여 준다"는 규칙을 넣는다.
