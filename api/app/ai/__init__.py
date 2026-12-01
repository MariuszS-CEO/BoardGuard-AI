"""Narrative engine and Board Assistant.

The local engine turns computed facts into executive prose with deterministic rules, so the product
works offline and every sentence is traceable to records. An optional LangChain chain can rephrase
those grounded statements with an LLM; it never adds facts (see ``app.ai.engine``).
"""
