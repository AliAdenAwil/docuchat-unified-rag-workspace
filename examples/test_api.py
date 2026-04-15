#!/usr/bin/env python3
"""
API Testing Script — Test endpoints with requests.

Usage:
    python examples/test_api.py
"""

import requests
import json

BASE_URL = "http://localhost:8000/api"


def test_health():
    """Test health endpoint"""
    print("🏥 Testing /health...")
    response = requests.get(f"{BASE_URL}/health")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")


def test_ingest():
    """Test ingest endpoint"""
    print("📥 Testing /ingest...")
    data = {
        "url": "Python is a programming language known for its simplicity and readability.",
        "max_pages": 1
    }
    response = requests.post(f"{BASE_URL}/ingest", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")


def test_stats():
    """Test stats endpoint"""
    print("📊 Testing /stats...")
    response = requests.get(f"{BASE_URL}/stats")
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")


def test_chat():
    """Test chat endpoint"""
    print("💬 Testing /chat...")
    data = {
        "messages": [
            {"role": "user", "content": "What is Python?"}
        ]
    }
    response = requests.post(f"{BASE_URL}/chat", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")


def main():
    print("🚀 Starting API Tests\n")
    print("=" * 50)
    
    try:
        test_health()
        test_stats()
        test_ingest()
        test_chat()
        print("=" * 50)
        print("✅ All tests completed!")
    
    except Exception as e:
        print(f"❌ Error: {e}")
        print("Make sure the backend is running: python -m uvicorn backend.app.main:app --reload")


if __name__ == "__main__":
    main()
