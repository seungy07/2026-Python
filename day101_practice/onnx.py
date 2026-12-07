import io
import os
import tempfile
import cv2
import uvicorn
import time
import numpy as np
import onnxruntime as ort
from PIL import Image
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# 리액트 연동 CORS 허용 설정
app.add_middleware(
    CORSMiddleware,allow_origins=["*"],allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"]
)

# 1) onnx 파일 가져오기
convnext_session = ort.InferenceSession("./day101_practice/convnext_model.onnx")
convnext_input = convnext_session.get_inputs()[0].name

resnet_session = ort.InferenceSession("./day101_practice/resnet_model.onnx")
resnet_input = resnet_session.get_inputs()[0].name

classes = ['완전수면(full_sleep)', '미세수면(microsleep)', '정상주시(no_sleep)']

# 이미지 전처리 함수 (코랩학습 때와 같은 224*224 + 이미지 정규화)
def preprocess(t_img):
    img = t_img.convert('RGB').resize((224,224))
    img = np.array(img, dtype=np.float32) / 255

    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    img = (img - mean) /std

    img = np.transpose(img, (2,0,1))
    tensor = np.expand_dims(img, axis=0)
    return tensor

# 소프트맥스 함수
def softmax(x):
    e_x = np.exp(x-np.max(x))
    return e_x/e_x.sum()

# 단일 텐서로 특정 세션 추론 실행 함수
def run_inference(session, input_name, tensor):
    start = time.time()
    pred = session.run(None, {input_name: tensor})[0][0]
    elapsed_ms = round((time.time() - start) * 1000, 2) # 추론 소요 시간(ms)
    
    probs = softmax(pred)
    pred_class = int(np.argmax(probs))
    confidence = round(float(probs[pred_class]) * 100, 2)
    
    return {
        '코드': pred_class,
        '상태': classes[pred_class],
        '신뢰도': confidence,
        '추론시간_ms': elapsed_ms
    }
    

# 2) 업로드 파일 REST (이미지 및 영상)
@app.post("/onnx")
async def onnx(file: UploadFile):
    file_bytes = await file.read()
    content_type = file.content_type or ""

    # 이미지 파일 업로드시
    if content_type.startswith("image/"):
        pil_img = Image.open(io.BytesIO(file_bytes))
        tensor = preprocess(pil_img) # 이미지 전처리

        convnext_res = run_inference(convnext_session, convnext_input, tensor)
        resnet_res = run_inference(resnet_session, resnet_input, tensor)

        return {
            '파일유형': '이미지',
            'convnext': convnext_res,
            'resnet': resnet_res
        }

    # 동영상 업로드 시
    elif content_type.startswith("video/"):
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name

        cap = cv2.VideoCapture(tmp_path)
        fps = int(cap.get(cv2.CAP_PROP_FPS)) or 30
        convnext_sleep = []
        resnet_sleep = []
        frame_idx = 0

        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            # 0.5초 간격으로 프레임 추출 후 두 모델 동시 추론
            if frame_idx % max(1, fps // 2) == 0:
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb_frame)
                tensor = preprocess(pil_img)
                sec = round(frame_idx / fps, 1)

                c_res = run_inference(convnext_session, convnext_input, tensor)
                r_res = run_inference(resnet_session, resnet_input, tensor)

                if c_res['코드'] in [0, 1]:
                    convnext_sleep.append({'시간': sec, '상태': c_res['상태'], '신뢰도': c_res['신뢰도']})
                if r_res['코드'] in [0, 1]:
                    resnet_sleep.append({'시간': sec, '상태': r_res['상태'], '신뢰도': r_res['신뢰도']})

            frame_idx += 1
        cap.release()
        os.remove(tmp_path)

        return {
            '파일유형': '영상',
            'convnext': {
                '졸음_감지_횟수': len(convnext_sleep),
                '상세내역': convnext_sleep
            },
            'resnet': {
                '졸음_감지_횟수': len(resnet_sleep),
                '상세내역': resnet_sleep
            }
        }

    return {'오류': '이미지 또는 영상 파일만 업로드해주세요.'}

# 3) FAST API 서버 실행
if __name__ == "__main__":
    uvicorn.run('onnx:app', host="127.0.0.1", port=8000, reload=True)