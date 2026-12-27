import os
import time
import pymupdf as fitz
import faiss
import numpy as np
import streamlit as st
from google import genai
from google.genai import types

# ==========================================
# 1. PAGE CONFIGURATION
# ==========================================
st.set_page_config(
    page_title="PDF Knowledge Assistant",
    page_icon="📚",
    layout="wide"
)

st.title("📚 PDF Knowledge Assistant")
st.caption("Upload any PDF document, ask questions, and get grounded answers with page citations.")

# ==========================================
# 2. SIDEBAR: API KEY & PDF UPLOAD
# ==========================================
with st.sidebar:
    st.header("⚙️ Setup")
    api_key = st.text_input(
        "Enter your Google Gemini API Key:",
        type="password",
        value=os.getenv("GEMINI_API_KEY", "")
    )
    
    st.divider()
    st.header("📄 Upload Document")
    uploaded_file = st.file_uploader("Choose a PDF file", type=["pdf"])
    
    process_btn = st.button("Process PDF", type="primary", use_container_width=True)

# ==========================================
# 3. HELPER FUNCTIONS (RAG PIPELINE)
# ==========================================
def extract_and_chunk_pdf(pdf_bytes: bytes, file_name: str, chunk_size: int = 800, overlap: int = 150):
    """Extracts text page-by-page and splits it into overlapping chunks with metadata."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    chunks = []
    
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text").strip()
        if not text:
            continue
            
        # Sliding window chunking per page to preserve exact page numbers
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append({
                    "text": chunk_text,
                    "page": page_num + 1,
                    "source": file_name
                })
            start += (chunk_size - overlap)
            
    return chunks

def get_embeddings(client: genai.Client, texts: list[str]) -> np.ndarray:
    """Generates normalized embeddings using Gemini's text-embedding-004 model."""
    response = client.models.embed_content(
        model="gemini-embedding-001",
        contents=texts,
    )
    vectors = np.array([e.values for e in response.embeddings], dtype="float32")
    # Normalize vectors for cosine similarity search in FAISS
    faiss.normalize_L2(vectors)
    return vectors

def build_vector_index(client: genai.Client, chunks: list[dict]):
    """Creates a FAISS vector index from extracted text chunks."""
    texts = [c["text"] for c in chunks]
    
    # Process in batches of 50 to stay within API limits
    all_vectors = []
    batch_size = 10
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        all_vectors.append(get_embeddings(client, batch))
        time.sleep(2)
    embeddings_matrix = np.vstack(all_vectors)
    dimension = embeddings_matrix.shape[1]
    
    # IndexFlatIP computes Inner Product (Cosine Similarity on normalized vectors)
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings_matrix)
    return index

def retrieve_relevant_chunks(client: genai.Client, query: str, index, chunks: list[dict], top_k: int = 4, min_score: float = 0.35):
    """Searches the vector index and filters out low-relevance matches."""
    query_vec = get_embeddings(client, [query])
    scores, indices = index.search(query_vec, top_k)
    
    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx != -1 and score >= min_score:
            item = chunks[idx].copy()
            item["score"] = float(score)
            results.append(item)
            
    return results

def generate_grounded_answer(client: genai.Client, query: str, retrieved_chunks: list[dict]) -> str:
    """Generates an answer strictly grounded in the retrieved document snippets."""
    if not retrieved_chunks:
        return "I could not find information about that in the uploaded document. Please try asking a question related to the PDF content."

    # Format context with explicit source tags
    context_blocks = []
    for i, chunk in enumerate(retrieved_chunks, 1):
        context_blocks.append(
            f"[Snippet {i} | File: {chunk['source']} | Page: {chunk['page']}]\n{chunk['text']}"
        )
    formatted_context = "\n\n---\n\n".join(context_blocks)

    system_instruction = (
        "You are a strict, accurate PDF Knowledge Assistant. "
        "Answer the user's question using ONLY the provided document snippets below. "
        "Do NOT use outside knowledge, assumptions, or extrapolation. "
        "Whenever you state a fact, cite the page number in brackets like [Page X]. "
        "If the provided snippets do not contain the answer to the user's question, "
        "you MUST reply exactly with: 'The provided document does not contain information to answer this question.'"
    )

    prompt = f"DOCUMENT SNIPPETS:\n{formatted_context}\n\nUSER QUESTION:\n{query}"

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,  # Zero temperature minimizes hallucination
        ),
    )
    return response.text

# ==========================================
# 4. SESSION STATE MANAGEMENT
# ==========================================
if "messages" not in st.session_state:
    st.session_state.messages = []
if "vector_index" not in st.session_state:
    st.session_state.vector_index = None
if "chunks" not in st.session_state:
    st.session_state.chunks = []
if "processed_file" not in st.session_state:
    st.session_state.processed_file = None

# ==========================================
# 5. DOCUMENT PROCESSING TRIGGER
# ==========================================
if process_btn:
    if not api_key:
        st.sidebar.error("Please enter your Gemini API Key first.")
    elif not uploaded_file:
        st.sidebar.error("Please upload a PDF file.")
    else:
        with st.spinner("Extracting text and building knowledge index..."):
            try:
                client = genai.Client(api_key=api_key)
                pdf_bytes = uploaded_file.read()
                chunks = extract_and_chunk_pdf(pdf_bytes, uploaded_file.name)
                
                if not chunks:
                    st.sidebar.error("No readable text found. This PDF might be a scanned image.")
                else:
                    index = build_vector_index(client, chunks)
                    st.session_state.vector_index = index
                    st.session_state.chunks = chunks
                    st.session_state.processed_file = uploaded_file.name
                    st.session_state.messages = []  # Reset chat for new document
                    st.sidebar.success(f"Indexed '{uploaded_file.name}' ({len(chunks)} chunks)!")
            except Exception as e:
                st.sidebar.error(f"Error processing PDF: {e}")

# ==========================================
# 6. CHAT INTERFACE & SOURCE DISPLAY
# ==========================================
if st.session_state.processed_file:
    st.info(f"Active Document: **{st.session_state.processed_file}**")

# Display chat history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if "sources" in msg and msg["sources"]:
            with st.expander("📌 View Retrieved Source Excerpts"):
                for src in msg["sources"]:
                    st.markdown(f"**Page {src['page']}** *(Relevance: {src['score']:.2f})*")
                    st.caption(src["text"])
                    st.divider()

# Handle new user question
user_query = st.chat_input("Ask a question about your PDF...")

if user_query:
    if not api_key:
        st.warning("Please enter your Gemini API Key in the sidebar.")
    elif st.session_state.vector_index is None:
        st.warning("Please upload and process a PDF document first.")
    else:
        # Show user message
        st.session_state.messages.append({"role": "user", "content": user_query})
        with st.chat_message("user"):
            st.markdown(user_query)

        # Retrieve and generate answer
        with st.chat_message("assistant"):
            with st.spinner("Searching document..."):
                try:
                    client = genai.Client(api_key=api_key)
                    relevant_chunks = retrieve_relevant_chunks(
                        client,
                        user_query,
                        st.session_state.vector_index,
                        st.session_state.chunks
                    )
                    answer = generate_grounded_answer(client, user_query, relevant_chunks)
                    
                    st.markdown(answer)
                    
                    # Show exact source passages below the answer
                    if relevant_chunks:
                        with st.expander("📌 View Retrieved Source Excerpts"):
                            for src in relevant_chunks:
                                st.markdown(f"**Page {src['page']}** *(Relevance: {src['score']:.2f})*")
                                st.caption(src["text"])
                                st.divider()
                                
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                        "sources": relevant_chunks
                    })
                except Exception as e:
                    st.error(f"Failed to generate answer: {e}")
