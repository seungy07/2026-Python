# 0) 공통 모델 
import os
import onnxruntime as ort 
import numpy as np
session = ort.InferenceSession(os.getenv("RAG_MODEL_PATH", r"C:\Users\ksyki\Desktop\2026 Python\day106~107_day25~26_1209~10\model.onnx"))
from transformers import AutoTokenizer
from langchain_text_splitters import RecursiveCharacterTextSplitter
tokenizer =  AutoTokenizer.from_pretrained('jhgan/ko-sroberta-multitask') 
splitter = RecursiveCharacterTextSplitter(chunk_size=150 , chunk_overlap=25, separators=['\n\n','\n','.',' ',''])

# 0-1) 토큰나이즈/임베딩/평균풀링
def get_embedding( chunks ) :
    encoded = tokenizer( chunks , padding=True , truncation=True , max_length=128, return_tensors='np' )
    onnx_inputs = {   'input_ids' : encoded['input_ids'].astype( np.int64 ), 'attention_mask': encoded['attention_mask'].astype( np.int64 ) }
    embedding = session.run( None , onnx_inputs )[0]  
    mask_expanded = np.expand_dims( onnx_inputs['attention_mask'] , axis = -1 ).astype( np.float32 )
    sum_embeded = np.sum( embedding * mask_expanded,axis=1)
    sum_mask = np.clip( np.sum( mask_expanded, axis=1 )  , a_min=1e-9 , a_max=None )
    chunk_vectors = sum_embeded / sum_mask 
    return chunk_vectors # 벡터값 반환한다. 

# 0-2) 벡터 DB 연동 , pip install psycopg2-binary pgvector
import psycopg2
from pgvector.psycopg2 import register_vector
DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 5432,
    "dbname": "mydb",
    "user": "root",
    "password": "1234",
}

# 3) LLM API 호출하여 RAG 
# 제미나이 모델 API 설치, pip install langchain_google_genai 
from langchain_google_genai import ChatGoogleGenerativeAI
# 3-1) 키 발급( 강의자료 참고 )
GEMINI_API_KEY = ""
# 3-2) 모델 설정
LLM = ChatGoogleGenerativeAI(
    model = "gemini-3.5-flash-lite",
    api_key=GEMINI_API_KEY,
)
# 3-3) RAG 서비스 
def rag_gemini( contents ) : 
    results = search_chunks( contents ) # 1. LLM 참고할 유사한 청크 찾기 
    # 2. 청크자료 정리 - 유사도,원문,출처 포함하면 좋다. 
    content_text = ""
    for r in results :
        content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'
    # 3. 프롬프트 작성
    prompt_text = f""" 아래 [참고 문서] 만을 근거로 사용자의 [질문] 에 정확하게 답변한다.
    참고 문서에 없는 내용은 추측하지 말고 '제공된 문서에서 관련 정보를 찾을 수 없습니다'라고 답변한다.
    [참고 문서] {content_text}
    [질문] { contents }"""
    # 4. LLM 실행 ,  
    response  = LLM.invoke( prompt_text )   # LLM 실행 , response = LLM.invoke( 프롬프트 )  
    answer = response.content[0]['text']               # LLM 답변 , response.content[0]['text']
    return {'질문' : contents , '답변':answer , '참고문서' : results }

# 2) 유사도 조회 
def search_chunks( contents ) :
    # 0) 질문은 하나라서 2차원리스트 전달하고 1개만 받는다.
    vector = get_embedding( [contents] )[0] 
    # 1. DB 연동 <--> conn
    conn = psycopg2.connect( **DB_CONFIG )
    register_vector(conn)
    # 2. SQL 조작 <--> Prepared 
    with conn.cursor() as cur :
        # cur.execute( SQL , (값) )
        # 기존임베딩 <=> 비교임베딩 , 유사도 기호 ,  1:높음. 0:낮음.
        cur.execute(
            """ select chunk_no, content, 1 - ( embedding <=> %s )
             from rag_chunks order by embedding <=> %s limit 3
            """, ( vector , vector )  )
    # 3. SQL 결과 <--> ResultSet 
        rows = cur.fetchall() 
    conn.close()
    # 4. 반환 # 조회된 레코드들을 리스트내포 로 딕서너리 리스트 
    # row[0] : 현재 반복중인 레코드들의 첫번째 열 , row[1] = 두번째 열 , :row[2] = 세번째 열 
    return [ {  '청크번호':row[0], '원문':row[1],
            '유사도':row[2]  } for row in rows  ]

# 1) 원문 -> 벡터 저장 서비스 
def ingest_doc( content ) :
    chunks = splitter.split_text( content ) # 1. 청킹 
    vectors = get_embedding( chunks ) # 2. 토큰나이즈/임베딩/평균풀링
    # 3. 벡터 DB 연동
    conn = psycopg2.connect( **DB_CONFIG )  
    register_vector( conn )
    # 4. SQL 작성 
    # # DAO: 연결Conn -> 조작Prepared -> 결과ResultSet 
    # # py: 연결Conn -> 조작cursor
    with conn.cursor() as cur : 
        # cur.executemany( SQL , [ (값,값),(값,값)] ) # execute( SQL, ( 값 ) )
        cur.executemany( "insert into rag_chunks(chunk_no,content,embedding)values( %s, %s, %s )",
                        [ (i+1, chunks[i] , vectors[i]) for i in range( len(chunks ))] )
    conn.commit() # SQL 실행 완료 
    # 5. 벡터 DB 연결 종료 
    conn.close()
    return { "저장건수" : len(chunks) }

#4) 파이프라인 만들기
# 프롬프트 -> LLM -> 파싱 
# 설치: pip install langchain_core
# 1) 프롬프트 : 시스템 과 질문 구분 하는 템플릿 지원 
from langchain_core.prompts import ChatPromptTemplate
# ChatPromptTemplate.from_messages([('system','AI해야할것'),('human','질문')])
rag_prompt =ChatPromptTemplate.from_messages([
    ("system","아래 [참고 문서] 만을 근거로 사용자의 [질문] 에 정확하게 답변한다.참고 문서에 없는 내용은 추측하지 말고 '제공된 문서에서 관련 정보를 찾을 수 없습니다'라고 답변한다.[참고 문서] {content_text}"),
    ("human","{contents}")
])
# 2) 체인 순서 정하기 , 프롬프트 -> LLM -> 파싱(StrOutputParser)
from langchain_core.output_parsers import StrOutputParser 
lang_chain = rag_prompt | LLM | StrOutputParser()
# 4) 
def rag_chain( contents ):
    results = search_chunks( contents ) # 1. 질문에 따른 유사도한 청크 찾기
    content_text = "" # 2.여러개 청크 들을 한문장(하나의 프롬프트) 으로 만들기
    for r in results :
        content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'
    # 3. 3-3) 4 와 다르게 체인 사용
    answer = lang_chain.invoke( { 'content_text' : content_text , 'contents': contents } )
    # 4. 결과
    return {'질문' : contents , '답변':answer , '참고문서' : results }


# 5) 랭그래프에서 사용할 도구 만들기
from langchain_core.tools import tool # 랭그래프(에이전트)에서 제공하는 기능/도구

# 5-1) 도구1  # 추후 다양한 LLM 사용 가능하도록 다앙한 함수/기능 제공 / MCP(다른 서버와 연결)
@tool
def search_rag(contents:str):
    """쇼핑몰 정책 문서에서 교환·반품 신청 기한, 신청 방법, 반송비 부담 주체를 검색할 때 사용합니다."""

    results = search_chunks(contents) # 청크 만들기
    content_text = ""
    for r in results:
        if r['유사도'] >= 0.35: # 유사도가 35%이면 사용
            content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'

    if content_text == "":
        return "제공된 문서에서 관련 정보를 찾을 수 없습니다"
    return content_text

@tool
def shipping_fee( order_amount:int, island: bool = False ):
    """신규 주문의 배송비를 계산합니다. order_amount는 주문 금액(원), island는 제주 또는 도서산간 배송 여부입니다."""
    base_fee = 0 if order_amount >= 50000 else 3000
    extra_fee = 3000 if island else 0
    return f'총 배송비 {base_fee + extra_fee}원 (추가비용: {extra_fee}원)'

# 여러가지 @tool(함수) 만들어서 LLM 해당 tool 사용해야 할 이유/근거 명시
tools = [search_rag, shipping_fee] # 리스트에 여러개 tool 함수 담아준다.
LLM_WITH_TOOLS = LLM.bind_tools(tools) # LLM 사용 가능 하도록 tools(리스트) 전달한다.

# 5-2) 램그래프 구성
# (1) 상태 준비 : 현재 대화 상태(state / 여러 툴 상태 공유)받아 LLM 다음 행동을 결정하는 노드
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
def agent_node(state):
    # 에이전트가 도구 활용 지침을 시스템 메시지 담기
    sys_msg = SystemMessage(content="""
    쇼핑몰의 교환·반품 정책과 신규 주문 배송비를 안내합니다.
    반품 기한, 신청 방법, 반송비 부담은 search_rag로 정책을 찾아 답하세요.
    신규 주문 배송비는 shipping_fee로 계산하세요. 주문 금액이나 배송 지역을
    확인할 수 없으면 사용자에게 필요한 정보를 물어보세요.
    두 내용이 함께 들어 있는 질문은 두 도구를 모두 호출하고 각각 답하세요.
    검색 결과에 정책이 없으면 등록된 문서에서 찾을 수 없다고 답하세요.
    """)
    response = LLM_WITH_TOOLS.invoke( [sys_msg]+state['messages'] ) # 시스템 메시지와 누적된 대화내역 함께 전달
    return {"messages": [response]} # LLM 응답 메시지를 messages 리스트에 추가

# (2) 상태 배치 pip install langgraph
from langgraph.graph import StateGraph, MessagesState
workflow = StateGraph(MessagesState) # 메시지 상태 구조를 사용하는 랭그래프 워크플로우 객체 생성
workflow.add_node('agent', agent_node) # 'agent' 라는 이름으로 LLM 판단 하고 상태 그래프 등록

# (3) 툴 흐름 연결
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.graph import START
workflow.add_node('tools', ToolNode(tools)) # ToolNode( 내가만든 툴리스트 )
workflow.add_edge( START, 'agent')  # 랭그래프가 시작하면 연결한 노드명
workflow.add_conditional_edges('agent', tools_condition ) # 호출이 있으면 tool 사용 없으면 분기 종료 <LLM 분기 판단
workflow.add_edge('tools', 'agent') # tools 노드가 실행이후 'agent 순환 연결

# (4) 최종 플로우 조립
agent_graph = workflow.compile() # 정의된 노드/엣지가 등록된 플로우 컴파일

# 5-3) 랭그래프 실행
def rag_agent(contents):
    # 5-2)에서 정의한 그래프 플로우 가지고 LLM 시작
    # agent_graph.invoke( {"messages": [HumanMessage(content= 사용자의 프롬프트)]} )
    result = agent_graph.invoke( {"messages": [HumanMessage(content=contents)]}, # 사용자의 질문/ 프롬프트 최소실행
                                config={"recursion_limit":10}) # 에이전트가 툴을 사용하는 반복사용 수 제한 

    final_message = result["messages"][-1]
    answer = final_message.content
    if isinstance(answer, list):
        answer = "\n".join(
            block if isinstance(block, str) else block.get("text", "")
            for block in answer
            if isinstance(block, str) or block.get("type") == "text"
        )

    used_tools = list(dict.fromkeys(
        message.name
        for message in result["messages"]
        if isinstance(message, ToolMessage) and message.status == "success" and message.name
    ))
    return {"답변": answer, "실행도구": used_tools}

# 실행확인 doker에서 PGVECTOR 실행
# 주의할점 : tool 메소드에서 타입 꼭 명시, 변수명:타입명 (2)루프제한
