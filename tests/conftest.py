import os

os.environ.setdefault("VLLM_URL", "http://localhost:11434/v1")
os.environ.setdefault("VLLM_MODEL", "qwen2.5:32b")
