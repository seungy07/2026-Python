import io
from PIL import Image
import numpy as np
import uvicorn
from fastapi import FastAPI,UploadFile
import onnxruntime as ort

app = FastAPI()

best_onnx = ort.InferenceSession("./day100_DL06_1201/best.onnx")
model_name = best_onnx.get_inputs()[0].name
print(model_name)

@app.post("/onnx")
async def onnx(file:UploadFile):
    image_bytes = await file.read()
    img = Image.open( io.BytesIO(image_bytes) ).convert('RGB').resize((640,640))

    img = np.array(img, dtype=np.float32)/255
    img = np.transpose(img, (2,0,1))
    tensor = np.expand_dims(img, axis=0)

    preds = best_onnx.run(None, {model_name:tensor})[0][0]  
    # [0] 첫 번째 출력 배열
    # [0][0] 첫번째 이미지의 탐지 결과
    num_helmet = []
    for i in preds:
        score = float(i[4])
        class_id = int(i[5])
        if score >=0.5 and class_id == 0 :
            num_helmet.append( {'신뢰도' : round(score)} )
    return {'헬멧 개수': len(num_helmet)}


if __name__=="__main__":
    uvicorn.run('onnx:app', host='127.0.0.1', port=8000, reload=True)