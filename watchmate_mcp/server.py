"""와치메이트 MCP 서버 (Streamable HTTP).

실행: python -m watchmate_mcp.server  (기본 0.0.0.0:8000, 경로 /mcp)
환경 변수: PORT, HOST, MCP_ALLOWED_HOSTS(쉼표 구분, 비우면 Host 검사 끔)
"""

from __future__ import annotations

import os
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, ToolAnnotations

from .render import render
from .timecalc import DayResult, compute_day, day_names, duration_text, hhmm

Status = Literal["확정", "대기", "확정 후보", "불가"]


class SlotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person: Annotated[str, Field(description="가족 별칭이나 관계. 예: '가 보호자', '할머니'. 실명·연락처는 넣지 않는다.")]
    status: Annotated[
        Status,
        Field(
            description=(
                "확정: 시작·끝 시각을 분명히 수락했고 부모가 직접 확인함. "
                "대기: 답이 없거나 모호함('아마', '될 것 같아')이거나 끝 시각이 없음. "
                "확정 후보: 가족 답장 원문만 있고 부모 확인이 없음. "
                "불가: 거절함."
            )
        ),
    ]
    start: Annotated[str | None, Field(description="맡기 시작하는 시각. 예: '15:30', '4시 반'")] = None
    end: Annotated[str | None, Field(description="맡기 끝나는 시각. 예: '16:10'")] = None
    note: Annotated[str | None, Field(description="가족 답 원문을 짧게. 예: '아마 갈 수 있어'")] = None


class DayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: Annotated[str, Field(description="요일. 예: '화' 또는 '화요일'")]
    pickup: Annotated[str | None, Field(description="하원 시각. 예: '15:30'")] = None
    parent_arrival: Annotated[
        str | None, Field(description="본인(부모)이 아이를 맡는 시각. 예: '16:30'")
    ] = None
    parent_free_at: Annotated[
        str | None,
        Field(description="본인 도착 시각을 모를 때: 퇴근·일정이 끝나는 시각. travel_minutes와 같이 쓴다."),
    ] = None
    travel_minutes: Annotated[
        int | None, Field(ge=0, le=600, description="parent_free_at에서 아이에게 오기까지 걸리는 분")
    ] = None
    slots: Annotated[list[SlotIn], Field(description="가족별 담당 시간과 상태")] = []


def _day_json(d: DayResult) -> dict:
    if d.skipped_reason:
        return {"day": d.full, "skipped_reason": d.skipped_reason, "notes": d.notes}
    return {
        "day": d.full,
        "pickup": hhmm(d.pickup),
        "parent_arrival": hhmm(d.arrival),
        "need_minutes": d.need_minutes,
        "confirmed_minutes": d.confirmed_minutes,
        "gap_minutes": d.gap_minutes,
        "check": d.check_text,
        "unavailable": list(dict.fromkeys(u.person for u in d.unavailable)),
        "check_ok": d.check_ok,
        "gaps": [
            {
                "start": hhmm(g.start),
                "end": hhmm(g.end),
                "minutes": g.minutes,
                "duration": duration_text(g.minutes),
                "recipient": g.recipient,
                "request_type": g.request_type,
                "message": g.message,
            }
            for g in d.gaps
        ],
        "notes": d.notes,
    }


def compute_pickup_gaps(days: list[DayIn], period: str | None = None) -> dict:
    results = [
        compute_day(
            day=d.day,
            pickup=d.pickup,
            parent_arrival=d.parent_arrival,
            parent_free_at=d.parent_free_at,
            travel_minutes=d.travel_minutes,
            slots=[s.model_dump() for s in d.slots],
        )
        for d in days
    ]
    done = [r for r in results if not r.skipped_reason]
    return {
        "markdown": render(results, period),
        "total_gap_minutes": sum(r.gap_minutes for r in done),
        "gap_count": sum(len(r.gaps) for r in done),
        "days": [_day_json(r) for r in results],
    }


def find_pickup_gaps(
    days: Annotated[list[DayIn], Field(min_length=1, max_length=14, description="요일별 시간표")],
    period: Annotated[
        str | None, Field(description="여러 요일일 때 표 제목에 붙일 기간. 예: '다음 주'")
    ] = None,
) -> CallToolResult:
    seen: dict[str, str] = {}
    for d in days:
        full = day_names(d.day)[1]
        if full in seen:
            return CallToolResult(
                content=[TextContent(
                    type="text",
                    text=f"같은 요일이 두 번 들어왔어요: '{seen[full]}', '{d.day}'. 한 요일은 한 번만 넣어 주세요.",
                )],
                is_error=True,
            )
        seen[full] = d.day
    data = compute_pickup_gaps(days, period)
    return CallToolResult(
        content=[TextContent(type="text", text=data["markdown"])],
        structured_content=data,
    )


TOOL_DESCRIPTION = """하원 시간표에서 아무도 아이를 맡지 않는 빈칸을 계산하고, 빈칸마다 한 사람에게 보낼 부탁 문장과 표로 된 답변(markdown)을 만든다.

쓰는 법
- 부모가 보낸 시간표를 요일별로 나눠 days에 넣는다. 여러 요일이면 한 번에 넣는다.
- 가족 답의 상태(확정/대기/확정 후보/불가)는 호출하는 쪽이 정한다. 모호한 답('아마', '될 것 같아')과 끝 시각 없는 수락은 대기, 가족 답장 원문만 있으면 확정 후보, 거절은 불가.
- 시각은 '15:30'처럼 넣는 것이 가장 좋다. '4시 반'도 받지만 오전·오후 표시가 없는 1시~9시는 오후로 읽는다.
- 실명, 기관 이름, 연락처는 넣지 않는다.

돌려주는 것
- 텍스트: 부모에게 그대로 보여 줄 마크다운 답변(제목, 표, 검산, 보낼 문장). 숫자와 문장을 고치지 말고 그대로 쓴다.
- 구조화 데이터: days[].gaps(빈칸 시각, 분, 받는 사람, 부탁 문장), days[].check(검산식).
"""


def build_server() -> MCPServer:
    server = MCPServer(
        name="watchmate",
        title="와치메이트 하원 빈칸 계산",
        instructions="하원 시간표의 빈칸을 계산하는 도구 하나(find_pickup_gaps)를 제공한다.",
        version="0.1.0",
    )
    server.tool(
        name="find_pickup_gaps",
        title="하원 빈칸 계산",
        description=TOOL_DESCRIPTION,
        annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False),
    )(find_pickup_gaps)
    return server


mcp_server = build_server()


def _security() -> TransportSecuritySettings:
    """Host/Origin 검사. 공개 프록시 뒤에서는 프록시가 넘기는 Host를 MCP_ALLOWED_HOSTS에 넣는다.

    읽기 전용 계산 도구이고 저장하는 데이터가 없어서 기본은 검사를 끈다.
    """
    def env_list(name: str) -> list[str]:
        return [v.strip() for v in os.environ.get(name, "").split(",") if v.strip()]

    hosts = env_list("MCP_ALLOWED_HOSTS")
    if not hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=env_list("MCP_ALLOWED_ORIGINS"),
    )


def create_app():
    """uvicorn 등에서 쓸 ASGI 앱. /health 는 상태 확인용."""
    from starlette.responses import PlainTextResponse

    @mcp_server.custom_route("/health", methods=["GET"])
    async def health(_request):
        return PlainTextResponse("ok")

    return mcp_server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=_security(),
        host=os.environ.get("HOST", "0.0.0.0"),
    )


def main() -> None:
    import uvicorn

    uvicorn.run(
        create_app(),
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
