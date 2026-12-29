# 📚 PDF Knowledge Assistant

A Retrieval-Augmented Generation (RAG) web application built with **Streamlit**, **FAISS**, **PyMuPDF**, and **Google Gemini**. Users can upload any text-based PDF, ask questions in natural language, and receive strictly grounded answers with exact page citations and source excerpts.

## ✨ Features
- **Page-Aware Chunking:** Extracts text page-by-page using PyMuPDF (`fitz`) with overlapping sliding windows to preserve exact page numbers.
- **Semantic Vector Search:** Generates normalized embeddings via `gemini-embedding-001` and indexes them in FAISS (`IndexFlatIP`) for cosine similarity retrieval.
- **Strict Hallucination Guardrails:** Uses a similarity threshold filter (`min_score = 0.35`), zero temperature (`temperature = 0.0`), and strict system instructions so the model refuses to answer if the PDF lacks the required information.
- **Interactive Citations:** Displays expandable source excerpts and relevance scores alongside every response.

## 🛠️ Setup & Installation

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set your API Key (Optional):**
   You can enter your API key directly in the app's sidebar, or set it as an environment variable:
   ```bash
   # Windows (Command Prompt)
   set GEMINI_API_KEY=your_api_key_here

   # Windows (PowerShell)
   \$env:GEMINI_API_KEY="your_api_key_here"
   ```

3. **Run the application:**
   ```bash
   streamlit run app.py
   ```
