from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session
from sse_starlette.sse import EventSourceResponse

from sift.api.schemas import ParsedEvent, SearchCreated, SearchRequest, StreamEvents
from sift.db.models import Search
from sift.db.session import get_session, new_session
from sift.pipeline.orchestrator import replay_events, search_events
from sift.query.parse import parse_query
from sift.query.schema import StructuredQuery

router = APIRouter(prefix="/api/search", tags=["search"])


@router.post("", response_model=SearchCreated)
async def create_search(req: SearchRequest, s: Session = Depends(get_session)) -> SearchCreated:
    query, parser = (req.query, "edited") if req.query else await parse_query(req.text)
    search = Search(text=req.text, query=query.model_dump(), summary={"parser": parser})
    s.add(search)
    s.commit()
    return SearchCreated(search_id=search.id, parsed_query=query)


@router.get("/{search_id}/stream", responses={200: {"model": StreamEvents}})
async def stream_search(search_id: str) -> EventSourceResponse:
    with new_session() as s:
        search = s.get(Search, search_id)
        if not search:
            raise HTTPException(404, "search not found")
        query = StructuredQuery.model_validate(search.query)
        parsed = ParsedEvent(search_id=search.id, text=search.text, query=query,
                             parser=search.summary.get("parser", "regex"))
        finished = search.status == "done"

    async def events() -> AsyncIterator[dict[str, str]]:
        yield {"event": "parsed", "data": parsed.model_dump_json()}
        # ponytail: two tabs opening the same unfinished search would both run it;
        # add a per-search lock if that ever matters.
        source = replay_events(search_id) if finished else search_events(query, search_id)
        async for name, payload in source:
            yield {"event": name, "data": payload.model_dump_json()}

    return EventSourceResponse(events())
