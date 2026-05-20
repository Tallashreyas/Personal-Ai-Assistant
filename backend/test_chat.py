from rag import answer_question

q = "What is the main topic in my note about system design?"
res = answer_question(q, 3)

print("Answer:", res["answer"])
print("Sources:", [s["metadata"]["source_path"] for s in res["sources"]])
