"""요청서 작성 AI(UX/UI 담당)의 입력과 출력.

- 입력의 citations는 검증을 통과한 인용만. writer는 citation_ids로 고르기만 하고 새로 만들지 않는다
- 출력은 경로마다 하나. draft_id·snapshot·status는 서버가 채운다
"""

from .case import Case, EvidenceItem, ExcludedRoute
from .common import Citation, Route, Schema
from .pass_ import Pass


class RequestWriterInput(Schema):
    case: Case  # 판정·이유·돈 두 가지
    pass_record: Pass  # 계약·결제·이용 (확인된 사실)
    routes: list[Route]  # 요청서를 쓸 경로
    excluded_routes: list[ExcludedRoute] = []  # 뺀 경로와 이유 (요청서에 쓰지 않음)
    citations: list[Citation] = []  # 쓸 수 있는 인용 전체
    checklist: list[str] = []  # 사용자가 확인할 것 (요청서에 "확인 필요"로 반영 가능)
    # 공지에 확정으로 적힌 변경 (예: "예약 취소"). 요청서에는 이 목록에 있는 것만 사실로 쓴다
    facts: list[str] = []


class WriterDraft(Schema):
    route: Route
    title: str
    body: str
    citation_ids: list[str] = []  # 입력 citations 중에서만
    evidence: list[EvidenceItem] = []
    missing_info: list[str] = []


class RequestWriterOutput(Schema):
    drafts: list[WriterDraft]

    def unknown_citation_ids(self, given: RequestWriterInput) -> set[str]:
        """입력에 없는 인용 ID. 비어 있지 않으면 그 출력은 쓰지 않는다."""
        allowed = {c.citation_id for c in given.citations}
        return {cid for d in self.drafts for cid in d.citation_ids} - allowed

    def unexpected_routes(self, given: RequestWriterInput) -> set[Route]:
        return {d.route for d in self.drafts} - set(given.routes)
