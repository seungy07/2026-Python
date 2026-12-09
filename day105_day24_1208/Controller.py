from fastapi import APIRouter
router = APIRouter() # 라우터 객체
from Service import (ingest_doc,search_chunks,rag_gemini) # 서비스 메소드 호출


# 2) 질문 -> 청크 유사도 조회 REST
@router.post("/search")
async def search(body:dict):
    contents = body['contents']
    results = search_chunks(contents)
    return {'질문':contents, '결과':results}


# 1) 원문 -> 벡터 저장 RESt
@router.post("/ingest")
async def ingest(body:dict):
    return ingest_doc(body['contents'])


# 3) 질문 -> 청크 유사도 -> LLM API REST
@router.post("/rag")
async def rag(body:dict):
    return rag_gemini(body['contents'])
