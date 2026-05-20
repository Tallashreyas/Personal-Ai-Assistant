from fastapi import FastAPI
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
    top_k: int = 3    # Fewer docs by default for faster prompts
    mode: str = "rag" # "rag" or "llm"

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/chat")
def chat(body: ChatRequest):
    res = answer_rag_question(body.query, body.top_k, body.mode)
    return {
        "answer": res["answer"],
        "context": res["context"],
        "sources": res["sources"]
    }
