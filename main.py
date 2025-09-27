import streamlit as st
import os
from dotenv import load_dotenv
import google.generativeai as genai
from PyPDF2 import PdfReader
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np
import hashlib
from pathlib import Path
import base64
import time

# === Load API keys ===
load_dotenv()
API_KEY_CIVIL = os.getenv("GOOGLE_API_KEY_CIVIL")
API_KEY_CRIMINAL = os.getenv("GOOGLE_API_KEY_CRIMINAL")

# === Custom CSS for Beautiful UI ===
def load_css():
    st.markdown(f"""
    <style>
        /* Main container */
        .stApp {{
            background: linear-gradient(135deg, #f5f7fa 0%, #e4e8f0 100%);
        }}
        
        /* Header styling */
        .header {{
            background: linear-gradient(135deg, #1a365d 0%, #2c5282 100%);
            color: white;
            padding: 1.5rem;
            border-radius: 0 0 15px 15px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.1);
            margin-bottom: 2rem;
        }}
        
        /* Card styling */
        .card {{
            background: white;
            border-radius: 12px;
            padding: 1.5rem;
            box-shadow: 0 4px 15px rgba(0,0,0,0.05);
            margin-bottom: 1.5rem;
            border-left: 4px solid #e2b979;
        }}
        
        /* Button styling */
        .stButton>button {{
            background: linear-gradient(135deg, #2c5282 0%, #1a365d 100%);
            color: white;
            border: none;
            border-radius: 8px;
            padding: 0.5rem 1rem;
            font-weight: 500;
            transition: all 0.3s ease;
        }}
        
        .stButton>button:hover {{
            transform: translateY(-2px);
            box-shadow: 0 4px 12px rgba(44, 82, 130, 0.3);
        }}
        
        /* Chat bubbles */
        .user-msg {{
            background: linear-gradient(135deg, #2c5282 0%, #1a365d 100%);
            color: white;
            padding: 12px 16px;
            border-radius: 18px 18px 4px 18px;
            margin: 8px 0;
            max-width: 80%;
            float: right;
            clear: both;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            animation: fadeIn 0.3s ease;
        }}
        
        .bot-msg {{
            background: white;
            color: #2d3748;
            padding: 12px 16px;
            border-radius: 18px 18px 18px 4px;
            margin: 8px 0;
            max-width: 80%;
            float: left;
            clear: both;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            border-left: 3px solid #e2b979;
            animation: fadeIn 0.3s ease;
        }}
        
        /* File cards */
        .file-card {{
            background: white;
            border-radius: 10px;
            padding: 1rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 10px rgba(0,0,0,0.05);
            transition: all 0.3s ease;
            border-left: 3px solid #e2b979;
        }}
        
        .file-card:hover {{
            transform: translateY(-3px);
            box-shadow: 0 6px 15px rgba(0,0,0,0.1);
        }}
        
        /* Animations */
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(10px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
        
        /* Custom select box */
        .stSelectbox div[data-baseweb="select"] {{
            border-radius: 8px !important;
            border: 1px solid #e2e8f0 !important;
        }}
    </style>
    """, unsafe_allow_html=True)

# === Initialize Gemini Model ===
def get_model_for_case(case_type):
    try:
        key = API_KEY_CIVIL if case_type == "civil" else API_KEY_CRIMINAL
        genai.configure(api_key=key)
        return genai.GenerativeModel("gemini-1.5-flash")
    except Exception as e:
        st.error(f"🔴 Failed to initialize Gemini API: {str(e)}")
        return None

# === PDF Processing ===
def extract_text_from_pdf(pdf_file):
    try:
        reader = PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
        return text
    except Exception as e:
        st.error(f"🔴 Error extracting text from PDF: {str(e)}")
        return ""

def split_text(text, doc_id, filename, max_chunk_size=1000, overlap=200):
    if not text:
        return []
    
    paras = [p for p in text.split("\n") if p.strip()]
    chunks, current_chunk = [], ""
    
    for para in paras:
        if len(current_chunk) + len(para) <= max_chunk_size:
            current_chunk += para + "\n"
        else:
            if current_chunk:
                chunks.append({
                    "text": current_chunk.strip(),
                    "doc_id": doc_id,
                    "filename": filename
                })
            current_chunk = current_chunk[-overlap:] + para + "\n" if overlap > 0 else para + "\n"
    
    if current_chunk.strip():
        chunks.append({
            "text": current_chunk.strip(),
            "doc_id": doc_id,
            "filename": filename
        })
    
    return chunks

# === Document Training ===
def train_documents(all_chunks):
    trained = {}
    for doc_id in {c["doc_id"] for c in all_chunks}:
        doc_chunks = [c for c in all_chunks if c["doc_id"] == doc_id]
        if not doc_chunks:
            continue
            
        texts = [c["text"] for c in doc_chunks]
        try:
            vectorizer = TfidfVectorizer(stop_words="english")
            tfidf_matrix = vectorizer.fit_transform(texts)
            
            trained[doc_id] = {
                "vectorizer": vectorizer,
                "tfidf_matrix": tfidf_matrix,
                "chunks": doc_chunks,
                "filename": doc_chunks[0]["filename"],
                "case_type": doc_chunks[0].get("case_type", ""),
                "filepath": doc_chunks[0].get("filepath", "")
            }
        except Exception as e:
            st.error(f"🔴 Error training document {doc_id}: {str(e)}")
            continue
            
    return trained

# === Document Search ===
def find_relevant_chunks(trained_data, doc_id, question, top_k=3):
    if doc_id not in trained_data:
        return []
    
    try:
        vectorizer = trained_data[doc_id]["vectorizer"]
        tfidf_matrix = trained_data[doc_id]["tfidf_matrix"]
        
        question_vector = vectorizer.transform([question])
        similarities = cosine_similarity(question_vector, tfidf_matrix)[0]
        top_indices = np.argsort(similarities)[-top_k:][::-1]
        
        return [trained_data[doc_id]["chunks"][i] for i in top_indices]
    except Exception as e:
        st.error(f"🔴 Error finding relevant chunks: {str(e)}")
        return []

# === Create PDF Download Link ===
def create_pdf_download_link(filepath):
    with open(filepath, "rb") as f:
        base64_pdf = base64.b64encode(f.read()).decode("utf-8")
    
    # Create a download button that opens in new tab
    download_link = f"""
    <a href="data:application/pdf;base64,{base64_pdf}" 
       target="_blank"
       style="
           display: inline-block;
           background: linear-gradient(135deg, #2c5282 0%, #1a365d 100%);
           color: white;
           padding: 0.5rem 1rem;
           border-radius: 8px;
           text-decoration: none;
           font-weight: 500;
           margin-top: 0.5rem;
       ">
       View Full Document (New Tab)
    </a>
    """
    return download_link

# === Initialize Session State ===
def initialize_session():
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    if "trained_data" not in st.session_state:
        st.session_state.trained_data = {}
    if "processed_files" not in st.session_state:
        st.session_state.processed_files = {}
    if "current_case_type" not in st.session_state:
        st.session_state.current_case_type = None
    if "model" not in st.session_state:
        st.session_state.model = None
    if "selected_doc_id" not in st.session_state:
        st.session_state.selected_doc_id = None

# === Process Uploaded Files ===
def process_uploaded_files(uploaded_files, case_type):
    if not uploaded_files:
        return []
    
    folder = Path("uploads") / case_type
    folder.mkdir(parents=True, exist_ok=True)
    all_chunks = []
    
    for uploaded_file in uploaded_files:
        try:
            # Save the file
            file_path = folder / uploaded_file.name
            file_path.write_bytes(uploaded_file.getvalue())
            
            # Generate document ID
            doc_id = "doc_" + hashlib.md5(uploaded_file.getvalue()).hexdigest()
            
            # Skip if already processed
            if uploaded_file.name in st.session_state.processed_files:
                continue
                
            # Extract and split text
            text = extract_text_from_pdf(uploaded_file)
            if not text:
                st.error(f"🔴 No text extracted from {uploaded_file.name}")
                continue
                
            chunks = split_text(text, doc_id, uploaded_file.name)
            for chunk in chunks:
                chunk["case_type"] = case_type
                chunk["filepath"] = str(file_path)
            
            all_chunks.extend(chunks)
            st.session_state.processed_files[uploaded_file.name] = doc_id
            
        except Exception as e:
            st.error(f"🔴 Error processing {uploaded_file.name}: {str(e)}")
            continue
            
    return all_chunks

# === Generate Response ===
def generate_response(query, case_type, trained_data, selected_doc_id=None):
    if not trained_data:
        return "No documents available to search. Please upload documents first."
    
    responses = []
    
    # Determine which documents to search
    if selected_doc_id:
        doc_ids = [selected_doc_id]
    else:
        doc_ids = [doc_id for doc_id, data in trained_data.items() 
                  if data["case_type"] == case_type]
    
    for doc_id in doc_ids:
        if doc_id not in trained_data:
            continue
            
        filename = trained_data[doc_id]["filename"]
        top_chunks = find_relevant_chunks(trained_data, doc_id, query)
        
        if not top_chunks:
            continue
            
        context = "\n\n".join([c["text"] for c in top_chunks])
        prompt = f"""
        You are a legal assistant analyzing a {case_type} case document.
        Document name: {filename}
        Question: {query}
        
        Relevant context from the document:
        {context}
        
        Instructions:
        1. Answer the question based ONLY on the provided context
        2. Be precise and factual
        3. If the answer isn't in the document, say "Not found in {filename}"
        4. Include relevant citations or references if available
        
        Answer:
        """
        
        try:
            response = st.session_state.model.generate_content(prompt)
            if "not found" not in response.text.lower():
                responses.append(f"**From {filename}:**\n\n{response.text}")
        except Exception as e:
            responses.append(f"🔴 Error processing {filename}: {str(e)}")
    
    if responses:
        return "\n\n".join(responses)
    else:
        return f"🔍 No relevant information found in the {case_type} documents."

# === Main App ===
def main():
    # Set page config first
    st.set_page_config(
        page_title="Legal Document AI Assistant",
        page_icon="⚖️",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Load CSS and initialize session
    load_css()
    initialize_session()
    
    # Header
    st.markdown("""
    <div class="header">
        <h1 style="color:white; margin:0;">⚖️ Legal Document AI Assistant</h1>
        <p style="color:#e2b979; margin:0;">Chat with your legal documents and get instant insights</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Sidebar for all controls
    with st.sidebar:
        st.markdown("## 🔍 Case Selection")
        case = st.selectbox(
            "Select Case Type",
            ["", "Civil", "Criminal"],
            key="case_select"
        )
        
        if case:
            case_type = case.lower()
            
            # Initialize model if case type changed
            if case_type != st.session_state.current_case_type:
                with st.spinner("🔄 Initializing model and documents..."):
                    st.session_state.current_case_type = case_type
                    st.session_state.model = get_model_for_case(case_type)
                    
                    # Reset state for new case type
                    st.session_state.chat_history = []
                    st.session_state.trained_data = {}
                    st.session_state.processed_files = {}
                    st.session_state.selected_doc_id = None
                    
                    # Process existing files
                    folder = Path("uploads") / case_type
                    folder.mkdir(parents=True, exist_ok=True)
                    
                    all_chunks = []
                    for file_path in folder.glob("*.pdf"):
                        try:
                            with open(file_path, "rb") as f:
                                file_content = f.read()
                            doc_id = "doc_" + hashlib.md5(file_content).hexdigest()
                            
                            if file_path.name in st.session_state.processed_files:
                                continue
                                
                            text = extract_text_from_pdf(file_path)
                            if text:
                                chunks = split_text(text, doc_id, file_path.name)
                                for chunk in chunks:
                                    chunk["case_type"] = case_type
                                    chunk["filepath"] = str(file_path)
                                all_chunks.extend(chunks)
                                st.session_state.processed_files[file_path.name] = doc_id
                        except Exception as e:
                            st.error(f"🔴 Error processing {file_path.name}: {str(e)}")
                    
                    if all_chunks:
                        trained_data = train_documents(all_chunks)
                        st.session_state.trained_data = trained_data
                        st.session_state.chat_history.append({
                            "role": "assistant",
                            "content": f"✅ Successfully loaded {len(trained_data)} document(s) for {case} case. You can now ask questions."
                        })
                    else:
                        st.session_state.chat_history.append({
                            "role": "assistant",
                            "content": f"ℹ️ No PDFs found in the {case} case folder."
                        })
        
        # Document selection in sidebar
        # In your sidebar section where document selection happens:
        if st.session_state.trained_data:
            st.markdown("## 📂 Document Selection")
            
            # Get files for current case type
            files = [data["filename"] for data in st.session_state.trained_data.values()
                    if data["case_type"] == st.session_state.current_case_type]
            
            selected_file = st.selectbox(
                "Select a document to focus on",
                [""] + sorted(files),
                key="doc_select",
                on_change=lambda: st.session_state.update({"chat_history": []})
            )
            
            if selected_file:
                # Find the doc_id for the selected file
                doc_id = next((doc_id for doc_id, data in st.session_state.trained_data.items()
                            if data["filename"] == selected_file), None)
                
                if doc_id:
                    st.session_state.selected_doc_id = doc_id
                    st.success(f"✅ Selected: {selected_file}")
            
            
    
    # Main content area - just the chat now
    st.markdown("### 💬 Document Chat")
    
    # Display chat history
    chat_container = st.container()
    with chat_container:
        for msg in st.session_state.chat_history:
            if msg["role"] == "user":
                st.markdown(f'<div class="user-msg">{msg["content"]}</div>', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="bot-msg">{msg["content"]}</div>', unsafe_allow_html=True)
    
    # Chat input
    query = st.chat_input("Ask a question about the documents...")
    
    if query and st.session_state.current_case_type:
        st.session_state.chat_history.append({"role": "user", "content": query})
        
        with st.spinner("🔍 Searching documents..."):
            response = generate_response(
                query,
                st.session_state.current_case_type,
                st.session_state.trained_data,
                st.session_state.selected_doc_id
            )
            
            st.session_state.chat_history.append({
                "role": "assistant",
                "content": response
            })
            st.rerun()

if __name__ == "__main__":
    main()













    # List all documents in sidebar
          #  st.markdown("## 📄 Available Documents")
           # for doc_id, data in st.session_state.trained_data.items():
              #  if data["case_type"] == st.session_state.current_case_type:
                 #   with st.expander(f"{data['filename']}", expanded=False):
                     #   st.markdown(f"""
                    # <div class="file-card">
                          #  <p><strong>Case Type:</strong> {data['case_type'].capitalize()}</p>
                           # <p><strong>Text Chunks:</strong> {len(data['chunks'])}</p>
                         #   {create_pdf_download_link(data['filepath'])}
                        #</div>
                       # """, unsafe_allow_html=True)'''