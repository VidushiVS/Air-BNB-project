"""Check that your OpenRouter key loads, without ever showing it: uv run check_key.py"""

import os
import sys

from dotenv import load_dotenv

load_dotenv()

if os.environ.get("OPENROUTER_API_KEY", "").strip():
    print("Key found. It's ready to use.")
else:
    sys.exit("No key found. Open .env, add your key after OPENROUTER_API_KEY= and save the file.")
