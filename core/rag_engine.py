"""Lightweight transcript-grounded RAG without local neural embeddings.

The Render API uses lexical TF-IDF retrieval to avoid loading PyTorch and a
Sentence Transformers model into the memory-constrained web service. The LLM
still receives only transcript passages selected for the user's question.
"""
import math
import re
from collections import Counter

import os
from langchain_groq import ChatGroq
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough, RunnableLambda
from langchain_text_splitters import RecursiveCharacterTextSplitter


TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9']+")


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_PATTERN.findall(text)]


def _build_tfidf_retriever(
    transcript: str,
    top_k: int = 5,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
):
    """Build a small in-memory TF-IDF retriever using only Python's stdlib."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size.")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = [chunk.strip() for chunk in splitter.split_text(transcript) if chunk.strip()]
    if not chunks:
        raise ValueError("The transcript is empty; cannot build meeting search.")

    tokenized = [_tokens(chunk) for chunk in chunks]
    document_frequency = Counter()
    for tokens in tokenized:
        document_frequency.update(set(tokens))

    total_docs = len(chunks)
    average_length = sum(map(len, tokenized)) / max(total_docs, 1)
    idf = {
        term: math.log(1 + (total_docs - frequency + 0.5) / (frequency + 0.5))
        for term, frequency in document_frequency.items()
    }
    term_counts = [Counter(tokens) for tokens in tokenized]

    def retrieve(question: str) -> list[Document]:
        query_terms = set(_tokens(question))
        if not query_terms:
            return []

        scored = []
        for index, counts in enumerate(term_counts):
            doc_length = len(tokenized[index])
            score = 0.0
            for term in query_terms:
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                # BM25-style term-frequency saturation and length normalization.
                k1, b = 1.5, 0.75
                denominator = frequency + k1 * (
                    1 - b + b * doc_length / max(average_length, 1)
                )
                score += idf.get(term, 0.0) * (
                    frequency * (k1 + 1) / denominator
                )
            if score > 0:
                scored.append((score, index))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            Document(page_content=chunks[index], metadata={"chunk_index": index, "score": score})
            for score, index in scored[:top_k]
        ]

    return retrieve


def get_llm():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY is not configured on the API service.")
    return ChatGroq(
        model=os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-120b"),
        api_key=api_key,
        temperature=0.2,
    )


def format_docs(docs):
    return "\n\n".join(doc.page_content for doc in docs)


def build_rag_chain(transcript: str, collection_name: str | None = None):
    """Build the existing chat chain using lightweight lexical retrieval.

    collection_name is retained for backwards compatibility with callers.
    """
    print("Building lightweight transcript retriever (TF-IDF/BM25-style)")
    retrieve = _build_tfidf_retriever(transcript, top_k=5)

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

    retriever = RunnableLambda(retrieve)
    return (
        {
            "context": retriever | RunnableLambda(format_docs),
            "question": RunnablePassthrough(),
        }
        | prompt
        | get_llm()
        | StrOutputParser()
    )


def load_rag_chain():
    """Persistent vector-store loading is intentionally not used by Aura API."""
    raise RuntimeError(
        "Aura now builds a lightweight retriever per analysis. "
        "Call build_rag_chain(transcript) for the requested recording."
    )


def ask_question(rag_chain, question: str) -> str:
    print(f"Question: {question}")
    answer = rag_chain.invoke(question)
    print(f"Answer: {answer}")
    return answer
