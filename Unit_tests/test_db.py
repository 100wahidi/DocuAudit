from sqlalchemy import Select, select
from modules.core.LooseDB import Document
from modules.core.dependencies import (
                                            get_db
                                        )
from fastapi import HTTPException, Request, status
from uuid import UUID
from unittest.mock import AsyncMock, MagicMock
import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_getting_doc_ids():
    DB = await get_db(Request)
    user_id="54e8bdaa-33fa-4bd2-acfb-2eab1406e399"
    stmt = (
        select(Document.id)
        .where(Document.user_id == user_id)
        .distinct()
    )
    stmt = stmt.where(Document.user_id == user_id)
    result = await DB.execute(stmt)
    document_ids = [str(doc_id) for doc_id in result.all()]
    
    assert isinstance(document_ids, list[str])
    