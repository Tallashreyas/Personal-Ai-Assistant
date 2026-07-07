#!/usr/bin/env python3
"""Check which embedding model is actually loaded"""
from embeddings import model
print(f"Model name: {model.modules()[0]}")
print(f"Model type: {type(model)}")
