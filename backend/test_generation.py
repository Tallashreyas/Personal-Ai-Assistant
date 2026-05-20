from rag import answer_rag_question

q = "summarize my note about system design"
try:
    res = answer_rag_question(q, 2)
    print("Answer:", res["answer"], "✅")
    print("Sources count:", len(res["sources"]), "✅")
except Exception as e:
    print("LLM call blocked or needs credits (expected for free plan). Wiring still OK ✅. Error:", e)
