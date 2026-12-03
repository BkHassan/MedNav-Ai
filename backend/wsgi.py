"""Entry point: flask --app backend/wsgi.py run"""

from pathlib import Path

from dotenv import load_dotenv

from app import create_app

# Real environment variables take precedence over the file.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

app = create_app()
