import json
import os
TOKENS_FILE = "tokens.json"
def load_tokens() -> list:
    with open(TOKENS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)["tokens"]


def save_tokens(tokens: list):
    with open(TOKENS_FILE, "w", encoding="utf-8") as f:
        json.dump({"tokens": tokens}, f, ensure_ascii=False, indent=2)

def get_active_token() -> str:
    tokens = load_tokens()
    for t in tokens:
        if t.get("active"):
            return t["token"]
    return tokens[0]["token"]


def rotate_token() -> str:
    tokens = load_tokens()
    active_idx = next((i for i, t in enumerate(tokens) if t.get("active")), 0)
    tokens[active_idx]["active"] = False
    next_idx = (active_idx + 1) % len(tokens)
    tokens[next_idx]["active"] = True
    save_tokens(tokens)
    return tokens[next_idx]["token"]