import os
import requests
from dotenv import load_dotenv

def main():
    """Test reseau manuel : lancer explicitement `python tests/test_openrouter.py`."""
    load_dotenv()
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY absent")
    r = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": "Bonjour, réponds juste OK"}]},
        timeout=30,
    )
    print(r.status_code)
    print(r.text[:500])


if __name__ == "__main__":
    main()
