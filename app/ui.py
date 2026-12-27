"""Streamlit frontend for the Document Q&A Chatbot API."""

from __future__ import annotations

import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="Document Q&A Chatbot", page_icon="📄", layout="wide")
st.title("📄 Document Q&A Chatbot")
st.caption("Upload multiple PDFs and ask questions grounded in all indexed documents.")


def _load_documents() -> list[dict[str, object]]:
    response = requests.get(f"{API_URL}/documents", timeout=30)
    if response.ok:
        return response.json().get("documents", [])
    if response.status_code == 503:
        return []
    st.error(response.text)
    return []


with st.sidebar:
    st.subheader("Documents")
    uploaded_files = st.file_uploader("Upload PDFs", type=["pdf"], accept_multiple_files=True)
    if uploaded_files and st.button("Index selected documents", type="primary"):
        files = [("files", (uploaded.name, uploaded.getvalue(), "application/pdf")) for uploaded in uploaded_files]
        with st.spinner("Uploading and indexing documents…"):
            response = requests.post(f"{API_URL}/documents/upload", files=files, timeout=300)
        if response.ok:
            results = response.json().get("documents", [])
            st.success(f"Uploaded {len(results)} document(s).")
            st.rerun()
        else:
            st.error(response.text)

    documents = _load_documents()
    if documents:
        for document in documents:
            document_id = str(document["id"])
            st.write(f"**{document['filename']}** ({document['file_size']} bytes)")
            if st.button("Delete", key=f"delete-{document_id}"):
                response = requests.delete(f"{API_URL}/documents/{document_id}", timeout=30)
                if response.ok:
                    st.success("Document deleted.")
                    st.rerun()
                st.error(response.text)
    else:
        st.info("No documents are available yet. Configure PostgreSQL and upload a PDF.")

question = st.text_input("Ask a question", placeholder="What do the documents say about…?")
if st.button("Ask"):
    if not question.strip():
        st.warning("Enter a question first.")
    else:
        with st.spinner("Searching all documents…"):
            response = requests.post(f"{API_URL}/chat", json={"question": question}, timeout=120)
        if response.ok:
            result = response.json()
            st.write(result["answer"])
            citations = result.get("citations", [])
            if citations:
                st.subheader("Sources")
                for citation in citations:
                    st.markdown(
                        f"- **{citation['document_name']}**, page {citation['page_number']}: "
                        f"{citation.get('snippet', '')}"
                    )
        else:
            st.error(response.text)
