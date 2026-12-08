# 0) 
import onnxruntime as ort # ONNX Runtime
import numpy as np

### 2) ONNX 모델(임베딩) 로드 , 토큰나이즈 모델 로드 
session = ort.InferenceSession( "model.onnx")
# pip install  langchain_text_splitters, transformers 설치
from transformers import AutoTokenizer
from langchain_text_splitters import RecursiveCharacterTextSplitter
tokenizer =  AutoTokenizer.from_pretrained('jhgan/ko-sroberta-multitask') # 임베딩 모델과 동일
splitter = RecursiveCharacterTextSplitter(
    chunk_size=150 , chunk_overlap=25, separators=['\n\n','\n','.',' ','']
)

# 0) 토큰나이즈 / 임베딩
def get_embedding( chunks ):
    # 2) 토크나이즈 # 현재 환경에 토치 설치 안함. 넘파이 사용 
        encoded = tokenizer( chunks , padding=True ,  truncation=True , max_length=128, return_tensors='np' )
        # 3) 임베딩( onnx ) + 평균풀링 # import numpy as np
        onnx_inputs = {   'input_ids' : encoded['input_ids'].astype( np.int64 ) ,  'attention_mask': encoded['attention_mask'].astype( np.int64 ) }
        # 코랩 : model_output = model( **encoded ) # 순전파
        embedding = session.run( None , onnx_inputs )[0] # [0] 첫번쨰 결과인 토큰 단위 임베딩 추출 
        # 평균풀링  # np.expand_dims( ) 넘파이 차원 추가 함수 

        ## 차원 확장 
        mask_expanded = np.expand_dims( onnx_inputs['attention_mask'] , axis = -1 ).astype( np.float32 )
        ## 유효한 벡터만 계산 
        sum_embeded = np.sum( embedding * mask_expanded,axis=1)
        sum_mask = np.clip( np.sum( mask_expanded, axis=1 )  , a_min=1e-9 , a_max=None )
        chunk_vectors = sum_embeded / sum_mask
        return chunk_vectors # 벡터값 반환


# 0-2) 벡터 DB 연동, pip install psycopg2-binary pgvector 
import psycopg2


# 1) 원문 -> 벡터 저장 서비스
def ingest_doc(content):
    
    chunks = splitter.split_text( content )    # 1. 청킹
    # 3. 임베딩
    vectors = get_embedding(chunks) # 2.토큰나이즈/임베딩/평균풀링

    # 4. 평균풀링
