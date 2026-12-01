# 코랩에서 학습한  ONNX 파일 추론하는 FAST API 서버
# 첨부파일 의존성 설치: pip install python-multipart
# 현재 파이썬 3.15 버전은 onnx가 지원 안함. 
# 오닉스 호환용 py.3.12 설치 :  winget install "Python 3.12"
# ONNX 런타임 의존성 설치:  pip install onnxruntime
import uvicorn
from fastapi import FastAPI,UploadFile
import onnxruntime as ort 
import io
from PIL import Image
import numpy as np

app = FastAPI()

# 3) ONNX 파일 가져오기 (서버실행시 한번 할려고 밖에 둠)
session = ort.InferenceSession("./day99_DL05_1130/convnext_custom.onnx") # 코랩에서 생성한 ONNX 파일명
model_name = session.get_inputs()[0].name  # 입력이름 확인  # ONNX 런타임 입력 텐서이름 추출

# 2) 업로드 파일 REST 
@app.post("/onnx") # 자바: 타입 변수명  , # 파이썬 변수명:타입명
async def onnx(file: UploadFile): # UploadFile 타입의 객체로 비동기 
    # 1) 업로드된 이미지 가져오기
    image_bytes = await file.read()
    # 2) RGB 변환 또는 리사이징
    img = Image.open(io.BytesIO(image_bytes)).convert('RGB').resize((32,32))

    # 3) 텐서 타입과 동일한 차원으로 정규화 = (1,3,32,32)
    # 코랩에서 TF.to_tensor 대신에 넘파이 이용하여 정규화  # 운영서버에 파이토치 설치 제약
    img = np.array(img, dtype=np.float32 )/255 # 이미지 (H,W,C)  # 0~1 사이로 정규ㅘ
    img = np.transpose(img, (2,0,1)) # 이미지 (C , H , W)  # 텐서 형식으로 변경
    tensor = np.expand_dims(img, axis=0) # 이미지 (배치, 채널, 높이, 가로)
    # (1, 3, 32, 32) --> (배치/한장, 컬러, 세로픽셀, 가로픽셀)

    # 4) onxx 추론모드, 파이토치 대신에 onnx 런타임 사용
    # with torch.no_grad() : 는 코랩에서
    # None : 모든 출력 값을 반환 하겠다는 설정 # [0] 추론 이미지가 1개 이라서 첫번째 결과물 반환
    pred = session.run( None, {model_name:tensor} )[0] # 첫번째 추론값
    pred_class =  int(np.argmax(pred) ) # softmax 통과한것들 중 가장 큰 값

    # 5) 반환
    return {'추론결과 ': pred_class }

# 1. FAST API 서버 실행
if  __name__ == "__main__":
    uvicorn.run('onnx:app', host="127.0.0.1",port=8000,reload=True)