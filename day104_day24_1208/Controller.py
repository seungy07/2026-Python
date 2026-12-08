from fastapi import APIRouter
router = APIRouter() # 라우터 객체
from Service import ingest_doc # 서비스 메소드 호출

# 1) 원문 -> 벡터 저장 RESt
@router.post("/ingest")
async def ingest(body:dict):
    return ingest_doc(body['contents'])