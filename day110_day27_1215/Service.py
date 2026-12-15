import onnxruntime as ort 
import numpy as np
session = ort.InferenceSession( "./day106~107_day25~26_1209~10/model.onnx")
from transformers import AutoTokenizer
from langchain_text_splitters import RecursiveCharacterTextSplitter
tokenizer =  AutoTokenizer.from_pretrained('jhgan/ko-sroberta-multitask') 
splitter = RecursiveCharacterTextSplitter(chunk_size=150 , chunk_overlap=25, separators=['\n\n','\n','.',' ',''])

def get_embedding( chunks ) :
    encoded = tokenizer( chunks , padding=True , truncation=True , max_length=128, return_tensors='np' )
    onnx_inputs = {   'input_ids' : encoded['input_ids'].astype( np.int64 ), 'attention_mask': encoded['attention_mask'].astype( np.int64 ) }
    embedding = session.run( None , onnx_inputs )[0]  
    mask_expanded = np.expand_dims( onnx_inputs['attention_mask'] , axis = -1 ).astype( np.float32 )
    sum_embeded = np.sum( embedding * mask_expanded,axis=1)
    sum_mask = np.clip( np.sum( mask_expanded, axis=1 )  , a_min=1e-9 , a_max=None )
    chunk_vectors = sum_embeded / sum_mask 
    return chunk_vectors # 벡터값 반환한다. 

import psycopg2
from pgvector.psycopg2 import register_vector
DB_CONFIG = { 'host':'127.0.0.1', 'port':5432, 'dbname':'mydb','user':'root','password':"1234" }

from langchain_google_genai import ChatGoogleGenerativeAI
GEMINI_API_KEY = ""
LLM = ChatGoogleGenerativeAI(
    model = "gemini-3.5-flash-lite",
    google_api_key = GEMINI_API_KEY, 
    temperature=0.0 # 창의성 억제 0으로 하여금 내부 자료만 참고  
)
 
def rag_gemini( contents ) : 
    results = search_chunks( contents ) 
    content_text = ""
    for r in results :
        content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'
    prompt_text = f""" 아래 [참고 문서] 만을 근거로 사용자의 [질문] 에 정확하게 답변한다.
    참고 문서에 없는 내용은 추측하지 말고 '제공된 문서에서 관련 정보를 찾을 수 없습니다'라고 답변한다.
    [참고 문서] {content_text}
    [질문] { contents }"""
    response  = LLM.invoke( prompt_text )   # LLM 실행 , response = LLM.invoke( 프롬프트 )  
    answer = response.content[0]['text']               # LLM 답변 , response.content[0]['text']
    return {'질문' : contents , '답변':answer , '참고문서' : results }

def search_chunks( contents ) :
    vector = get_embedding( [contents] )[0] 
    conn = psycopg2.connect( **DB_CONFIG )
    register_vector(conn)
    with conn.cursor() as cur :
        cur.execute(
            """ select chunk_no, content, 1 - ( embedding <=> %s )
             from rag_chunks order by embedding <=> %s limit 3
            """, ( vector , vector )  )
        rows = cur.fetchall() 
    conn.close() 
    return [ {  '청크번호':row[0], '원문':row[1],
            '유사도':row[2]  } for row in rows  ]
 
def ingest_doc( content ) :
    chunks = splitter.split_text( content ) # 1. 청킹 
    vectors = get_embedding( chunks ) # 2. 토큰나이즈/임베딩/평균풀링
    conn = psycopg2.connect( **DB_CONFIG )  
    register_vector( conn )
    with conn.cursor() as cur : 
        cur.executemany( "insert into rag_chunks(chunk_no,content,embedding)values( %s, %s, %s )",
                        [ (i+1, chunks[i] , vectors[i]) for i in range( len(chunks ))] )
    conn.commit() # SQL 실행 완료 
    conn.close()
    return { "저장건수" : len(chunks) }

from langchain_core.prompts import ChatPromptTemplate
rag_prompt =ChatPromptTemplate.from_messages([
    ("system","아래 [참고 문서] 만을 근거로 사용자의 [질문] 에 정확하게 답변한다.참고 문서에 없는 내용은 추측하지 말고 '제공된 문서에서 관련 정보를 찾을 수 없습니다'라고 답변한다.[참고 문서] {content_text}"),
    ("human","{contents}")
])
from langchain_core.output_parsers import StrOutputParser 
lang_chain = rag_prompt | LLM | StrOutputParser()
def rag_chain( contents ):
    results = search_chunks( contents ) # 1. 질문에 따른 유사도한 청크 찾기
    content_text = "" # 2.여러개 청크 들을 한문장(하나의 프롬프트) 으로 만들기
    for r in results :
        content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'
    answer = lang_chain.invoke( { 'content_text' : content_text , 'contents': contents } )
    return {'질문' : contents , '답변':answer , '참고문서' : results }

from langchain_core.tools import tool # 랭그래프(에이전트)에서 제공하는 기능/도구
@tool
def search_rag(contents:str):
    """" 사내 규정, 사내 보안 수칙, 교환 및 반품 정책, 배송 안내 등 내부 문서를 검색할 때 사용합니다. """
    results = search_chunks(contents) # 청크 만들기
    content_text = ""
    for r in results:
        if r['유사도'] >= 0.35: # 유사도가 35%이면 사용
            content_text += f'-[청크 {r['청크번호']} 유사도:{r['유사도']} 원문:{r['원문']} ] \n'
    if content_text == "":
        return "제공된 문서에서 관련 정보를 찾을 수 없습니다"
    return content_text

@tool
def shipping_fee( order_amount:int, island:False ):
    """주문 금액(order_amount)과 제주/도서산간 여부(island)를 받아 최종 배송비 계산할 때 사용한다."""
    base_fee = 0 if order_amount >= 50000 else 3000
    extra_fee = 3000 if island else 0
    return f'총 배송비 {base_fee + extra_fee}원 (추가비용: {extra_fee}원)'

tools = [search_rag, shipping_fee] # 리스트에 여러개 tool 함수 담아준다.
LLM_WITH_TOOLS = LLM.bind_tools(tools) # LLM 사용 가능 하도록 tools(리스트) 전달한다.

from langchain_core.messages import HumanMessage, SystemMessage
def agent_node(state):
    sys_msg = SystemMessage(content="""
    사내 규정 및 고객 응대 AI에이전트 입니다.
    질문에 답하기 위해 필요한 도구(search_rag, shipping_fee)를 적극 활용하고,
    문서검색 결과가 없으면 추측하지 말고 찾을 수 없다고 답변하세요.
    """)
    response = LLM_WITH_TOOLS.invoke( [sys_msg]+state['messages'] ) # 시스템 메시지와 누적된 대화내역 함께 전달
    return {"messages": [response]} # LLM 응답 메시지를 messages 리스트에 추가

from langgraph.graph import StateGraph, MessagesState
workflow = StateGraph(MessagesState) # 메시지 상태 구조를 사용하는 랭그래프 워크플로우 객체 생성
workflow.add_node('agent', agent_node) # 'agent' 라는 이름으로 LLM 판단 하고 상태 그래프 등록

from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.graph import START
workflow.add_node('tools', ToolNode(tools)) # ToolNode( 내가만든 툴리스트 )
workflow.add_edge( START, 'agent')  # 랭그래프가 시작하면 연결한 노드명
workflow.add_conditional_edges('agent', tools_condition ) # 호출이 있으면 tool 사용 없으면 분기 종료 <LLM 분기 판단
workflow.add_edge('tools', 'agent') # tools 노드가 실행이후 'agent 순환 연결
agent_graph = workflow.compile() # 정의된 노드/엣지가 등록된 플로우 컴파일

def rag_agent(contents):
    result = agent_graph.invoke( {"messages": [HumanMessage(content=contents)]}, config={"recursion_limit":5}) # 에이전트가 툴을 사용하는 반복사용 수 제한 
    answer = result['messages'][-1].content
    if isinstance(answer, list): # 해당 하는 답변이 리스트타입 이면
        answer = answer[0]['text'] # 첫번째 요소의 답변 꺼내기
    return answer


# [ 12.15 ] - day110
# 6) 채팅 상태 기억하는 에이전트
# 설치 : pip install langgraph-checkpoint-postgres "psycopg[binary]"
# 6-1) 데이터베이스 연결, DB_CONFIG : 0-2에서 설정한 db연동값, 
# 트랜잭션 : 여러가지 DML(insert,delete,update) 하나의 논리로 묶어서 하나라도 실패하면 RollBack 성공하면 Commit
from psycopg import Connection
from psycopg.rows import dict_row # 조회/저장 상태 딕셔너리 직렬(변경) 화
pg_conn = Connection.connect( **DB_CONFIG, autocommit=True, row_factory=dict_row)

# 6-2) 랭그래프 대화 상태를 연동한 DB에 저장하고 체크포인트 불러오기
from langgraph.checkpoint.postgres import PostgresSaver
memory = PostgresSaver( pg_conn )
memory.setup() # 최초 실행시 기록 저장을 위한 체크포인트 테이블 자동 생성
# checkpoint : 랭그래프내 각 단계의 스냅샷(상태저장)
# checkpoint_blobs : 메세지들을 직렬화 하여 바이트로 저장
# checkpoint_writes : 노드가 실행되는 동안 중간 작업 저장
# checkpoint_migrations : 변경 이력을 관리

chat_agent_graph = workflow.compile( checkpointer = memory )  # 현재 사용중인 랭그래프 워크 플로우

# 6-3) 대화 기록
def rag_pointer( contents:str, thread_id:str ):
    result = chat_agent_graph.invoke( {
        'messages': [HumanMessage(content=contents)]},
        # thread_id : 대화 기록에 세션 구분식별자, 주로 회원 pk 또는 채팅방번호  ex) uuid
        config={'configurable': {'thread_id':thread_id }, "recursion_limit":10 }
    )
    answer = result['messages'][-1].content
    if isinstance(answer, list): # 해당 하는 답변이 리스트타입 이면
        answer = answer[0]['text'] # 첫번째 요소의 답변 꺼내기
    return {'세션ID': thread_id, '질문':contents , '답변':answer}
    

# 6-4) 대화 기록 삭제 (채팅방 대화 삭제)
def delete_pointer( thread_id:str ):
    # 대화 메모리에서 특정한 스레드/세션삭제
    # memonry.delete_thread(삭제할 스레드값)
    memory.delete_thread(thread_id)
    return {'상태', '삭제완료'}

# 6-5) 대화 기록 전체 보기, 세션/스레드 별 대화 내역 전체 조회
# * 브라우저 꺼지지고 다시 켜주는 상황, 채팅 화면이 초기화 되는 경우
def history_pointer( thread_id:str ):
    config = {'configurable': {'thread_id': thread_id }}
    # .get_state( 'configurable': {'thread_id': 조회할 세션 } )  # 조회할 아이디
    state = chat_agent_graph.get_state( config )
    
    # type : human 사람, ai LLM이만든 답변
    # 1) 메시지가 없으면
    if not state.values or 'messages' not in state.values:
        return {'총메시지수' : 0, '대화목록': []}
    # 2) 대화내역이 있으면 human과 ai 구분
    history = []
    for msg in state.values['messages']:
        if msg.type =='human': #메시지 타입이 human 이면
            history.append( {'역할': 'user', '내용': msg.content} )
        elif msg.type == 'ai' : # 메시지 타입이 ai이면, and not getattr(msg, 'tool_calls', None)
            if not msg.content: continue # 도구만 호출한 메시지는 내용이 비어 있으므로 제외
            text = msg.content[0]['text'] if isinstance(msg.content, list) else msg.content
            history.append( {'역할': 'ai', '내용': text} )
    return {'총 메시지수': len(history) , '대화목록': history}