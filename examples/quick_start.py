#!/usr/bin/env python3
"""
Quick start example — Load documents and ask questions.

Usage:
    python examples/quick_start.py
"""

import json
from backend.app.services.ingestion import ingestion_service
from backend.app.services.rag import rag_service
from backend.app.services.vector_store import vector_store


def main():
    print("=== Document Chat RAG Example ===\n")
    
    # 1. Check current documents
    stats = vector_store.get_stats()
    print(f"📊 Current documents in store: {stats['document_count']}\n")
    
    # 2. Add example document
    print("📝 Adding example document...")
    sample_text = """
    Machine learning is a branch of artificial intelligence that focuses on 
    building systems that can learn and improve from experience without being 
    explicitly programmed. There are three main types of machine learning:
    
    1. Supervised Learning: Learning from labeled examples
    2. Unsupervised Learning: Finding patterns in unlabeled data
    3. Reinforcement Learning: Learning through interaction with environment
    
    Common applications include image recognition, natural language processing,
    recommendation systems, and autonomous vehicles.
    """
    
    result = ingestion_service.ingest_text(sample_text, source="example.txt")
    print(f"✅ {result['status'].upper()}: "
          f"{result['chunks_created']} chunks created\n")
    
    # 3. Ask questions
    questions = [
        "What is machine learning?",
        "How many types of learning are there?",
        "Give me examples of machine learning applications"
    ]
    
    print("🤖 Asking questions:\n")
    for question in questions:
        print(f"Q: {question}")
        answer = rag_service.answer(question)
        print(f"A: {answer}\n")
    
    # 4. Show final stats
    stats = vector_store.get_stats()
    print(f"📊 Final document count: {stats['document_count']}")


if __name__ == "__main__":
    main()
