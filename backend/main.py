from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from rag import answer_rag_question

app = FastAPI(title="Personal AI Assistant", version="0.4.1")

# Add CORS middleware to allow frontend requests
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatRequest(BaseModel):
    query: str        # ✅ keep this name exactly
    top_k: int = 8    # Retrieve more docs to enable better reranking/filtering
    mode: str = "rag" # "rag" or "llm"

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/chat")
def chat(body: ChatRequest):
    try:
        res = answer_rag_question(body.query, body.top_k, body.mode)
        return {
            "answer": res["answer"],
            "context": res["context"],
            "sources": res["sources"]
        }
    except Exception as e:
        # Log and return structured error so frontend can show details instead of generic "Network Error"
        print("Error in /chat:", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/debug/retrieve")
def debug_retrieve(q: str, top_k: int = 5):
    """Return retrieval results for a query (debug endpoint)."""
    try:
        from rag import hybrid_search
        results = hybrid_search(q, top_k)
        return results
    except Exception as e:
        print("Error in /debug/retrieve:", e)
        raise HTTPException(status_code=500, detail=str(e))
