"""Check that your API key loads, without ever showing it.

uv run --env-file .env check_key.py
"""

import os
import sys

if os.environ.get("MY_API_KEY", "").strip():
    print("Key found. It's ready to use.")
else:
    sys.exit("No key found. Open .env, add your key after MY_API_KEY= and save the file.")
