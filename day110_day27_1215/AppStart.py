import uvicorn
from fastapi import FastAPI
from pathlib import Path
from Controller import router
from fastapi.responses import FileResponse

# 0) 컨트롤러 라우터 연결
app = FastAPI()
app.include_router(router)

# 프론트 연동 부분
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))

# 1) fast api 실행
if __name__=="__main__":
    uvicorn.run("AppStart:app", host="127.0.0.1",port=8000,reload=True)
