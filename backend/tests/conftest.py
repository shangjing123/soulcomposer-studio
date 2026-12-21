"""The test process must never inherit a live project credential or paid mode."""
import os

os.environ["MOCK_MODE"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["KILO_API_KEY"] = ""
os.environ["GEMINI_TEXT_MODEL"] = "gemini-3.1-flash-lite"
