import os 
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough, RunnableLambda
from core.vector_store import build_vector_store, load_vector_store, get_retriever


# keep in mind here for query we dont have to generate embedding explicitly but CHROMA does it on its own when queried 

def get_llm():
    return ChatGroq(
        model='openai/gpt-oss-120b',
        api_key=os.getenv('GROQ_API_KEY'),
        temperature=0.5
    )

def format_docs(docs):
    return '\n\n'.join([doc.page_content for doc in docs])

def build_rag_chain(transcript:str, collection_name:str|None=None):
    vector_store=build_vector_store(transcript, collection_name=collection_name)
    retriever=get_retriever(vector_store,k=5)
    llm=get_llm()
    prompt=ChatPromptTemplate.from_messages(

        [(
            "system",
            """You are an expert meeting assistant. Answer the user's question 
            based ONLY on the meeting transcript context provided below.

            If the answer is not found in the context, say: 
            "I could not find this information in the meeting transcript."

            Always be concise and precise. If quoting someone, mention it clearly.

            Context from meeting transcript:
            {context}""",
        ),
        ("human", "{question}"),
    ]
    )


    # full LCEL RAG pipeline


    rag_chain = (
        {
            'context': retriever | RunnableLambda(format_docs),
            'question':RunnablePassthrough()
        } | prompt | llm | StrOutputParser()
    )

    return rag_chain


def load_rag_chain():
    vector_store = load_vector_store()
    retriver = get_retriever(vector_store)

    llm = get_llm()
    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """You are an expert meeting assistant. Answer the user's question 
based ONLY on the meeting transcript context provided below.

If the answer is not found in the context, say: 
"I could not find this information in the meeting transcript."

Always be concise and precise. If quoting someone, mention it clearly.

Context from meeting transcript:
{context}""",
        ),
        ("human", "{question}"),
    ])

    rag_chain = (
        {
            "context":  retriver| RunnableLambda(format_docs),
            "question": RunnablePassthrough(),
        }
        | prompt
        | llm
        | StrOutputParser()
    )

    return rag_chain


def ask_question(rag_chain, question:str) -> str:
    print(f"Question : {question}")
    answer = rag_chain.invoke(question)
    print(f"answer :{answer}")
    return answer