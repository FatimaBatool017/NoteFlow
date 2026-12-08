# NoteFlow
# StudyLM - a simple NotebookLM-style app

Built with Python, Streamlit and Google Gemini.

## Features
1. **YouTube to Podcast and Summary** - paste a link, get a summary plus a two-host podcast (script and audio).
2. **Notes and Quiz** - upload PDF, PPTX, DOCX or TXT files, get a summary, study notes and a practice quiz.
3. **File Editor** - upload a .docx (e.g. meeting minutes), describe one change, and only that text is edited. Formatting is preserved.

## Run locally
```bash
pip install -r requirements.txt
mkdir -p .streamlit
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # then add your key
streamlit run app.py
```
Get a free key at https://aistudio.google.com/apikey

## Deploy (Streamlit Community Cloud)
1. Push this folder to a GitHub repository (`secrets.toml` is git-ignored, so your key stays private).
2. Go to https://share.streamlit.io, click **New app**, pick the repo, and set the main file to `app.py`.
3. Open **Advanced settings > Secrets** and paste: `GEMINI_API_KEY = "your-key"`
4. Click **Deploy**.

## Notes and limits
- Some videos have no transcript (or YouTube blocks cloud servers). The app then falls back to Gemini watching the video, which works best for shorter videos.
- Podcast audio uses gTTS (free, two different accents for the two hosts).
- The editor works with .docx only. PDFs cannot be edited safely without breaking their layout.
- Scanned PDFs (images) have no text and need OCR first.
