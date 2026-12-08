"""StudyLM - a simple NotebookLM-style app built with Streamlit and Gemini.

Features
1. YouTube -> summary + two-person podcast (script and audio)
2. Study material (PDF / PPTX / DOCX / TXT) -> summary, notes, quiz
3. Targeted editor: change only one part of a .docx file
"""

import io
import json
import re

import streamlit as st
from docx import Document
from google import genai
from google.genai import types
from gtts import gTTS
from pptx import Presentation
from pypdf import PdfReader
from youtube_transcript_api import YouTubeTranscriptApi

st.set_page_config(page_title="StudyLM", page_icon="📓", layout="wide")


# ----------------------------------------------------------------------
# Setup: API key from Streamlit secrets, and one helper to talk to Gemini
# ----------------------------------------------------------------------
def secret(name, default=None):
    try:
        return st.secrets[name]
    except Exception:
        return default


MODEL = secret("GEMINI_MODEL", "gemini-2.5-flash")


@st.cache_resource
def get_client():
    api_key = secret("GEMINI_API_KEY")
    if not api_key:
        st.error("Missing GEMINI_API_KEY. Add it to .streamlit/secrets.toml "
                 "(or to the Secrets box on Streamlit Cloud).")
        st.stop()
    return genai.Client(api_key=api_key)


def ask_ai(prompt, as_json=False):
    """Send a prompt to Gemini. If as_json is True, return parsed JSON."""
    config = None
    if as_json:
        config = types.GenerateContentConfig(response_mime_type="application/json")
    response = get_client().models.generate_content(
        model=MODEL, contents=prompt, config=config
    )
    return json.loads(response.text) if as_json else response.text


# ----------------------------------------------------------------------
# Feature 1: YouTube -> summary + podcast
# ----------------------------------------------------------------------
def get_video_id(url):
    match = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", url)
    return match.group(1) if match else None


def get_transcript(video_id):
    snippets = YouTubeTranscriptApi().fetch(video_id, languages=["en", "ur", "hi"])
    return " ".join(s.text for s in snippets)


def summarize_video_directly(url):
    """Fallback: let Gemini watch the video itself (works for shorter videos)."""
    response = get_client().models.generate_content(
        model=MODEL,
        contents=types.Content(parts=[
            types.Part(file_data=types.FileData(file_uri=url)),
            types.Part(text="Give a clear, structured summary of this video."),
        ]),
    )
    return response.text


def make_podcast_script(source_text):
    prompt = f"""Write a friendly, easy-to-follow podcast conversation between two
hosts, Alex and Sam, about the content below. Alex asks questions, Sam explains.
Cover the main ideas in about 20-30 short turns. Plain spoken English, no stage
directions.

Return ONLY JSON in this form:
[{{"speaker": "Alex", "text": "..."}}, {{"speaker": "Sam", "text": "..."}}]

CONTENT:
{source_text}"""
    return ask_ai(prompt, as_json=True)


def make_podcast_audio(script):
    """Turn each line into speech. Two accents are used to sound like two people."""
    voices = {"Alex": "com", "Sam": "co.uk"}
    audio = io.BytesIO()
    for line in script:
        tts = gTTS(text=line["text"], lang="en", tld=voices.get(line["speaker"], "com"))
        tts.write_to_fp(audio)
    return audio.getvalue()


def youtube_tab():
    st.subheader("YouTube to Podcast and Summary")
    url = st.text_input("Paste a YouTube link", placeholder="https://www.youtube.com/watch?v=...")

    if st.button("Generate", key="yt_btn") and url:
        video_id = get_video_id(url)
        if not video_id:
            st.error("That does not look like a valid YouTube link.")
            return
        try:
            with st.spinner("Reading the video transcript..."):
                text = get_transcript(video_id)
            with st.spinner("Writing the summary..."):
                summary = ask_ai("Summarize this video transcript. Give a short overview, "
                                 "then the key points as bullet points.\n\n" + text)
                script = make_podcast_script(summary + "\n\n" + text[:60000])
        except Exception as e:
            st.warning(f"Could not get the transcript ({e}). Trying Gemini's video "
                       "understanding instead (works best for shorter videos).")
            try:
                with st.spinner("Gemini is watching the video..."):
                    summary = summarize_video_directly(url)
                    script = make_podcast_script(summary)
            except Exception as e2:
                st.error(f"Sorry, this video could not be processed: {e2}")
                return
        with st.spinner("Creating podcast audio..."):
            audio = make_podcast_audio(script)
        st.session_state["yt"] = {"summary": summary, "script": script, "audio": audio}

    result = st.session_state.get("yt")
    if result:
        st.markdown("### Summary")
        st.markdown(result["summary"])
        st.markdown("### Podcast")
        st.audio(result["audio"], format="audio/mp3")
        with st.expander("Show podcast script"):
            for line in result["script"]:
                st.markdown(f"**{line['speaker']}:** {line['text']}")


# ----------------------------------------------------------------------
# Feature 2: Study notes and quiz
# ----------------------------------------------------------------------
def read_file_text(uploaded):
    name = uploaded.name.lower()
    if name.endswith(".pdf"):
        reader = PdfReader(uploaded)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if name.endswith(".pptx"):
        slides = Presentation(uploaded).slides
        return "\n".join(
            shape.text_frame.text
            for slide in slides for shape in slide.shapes if shape.has_text_frame
        )
    if name.endswith(".docx"):
        return "\n".join(p.text for p in Document(uploaded).paragraphs)
    return uploaded.read().decode("utf-8", errors="ignore")  # .txt / .md


def make_quiz(text, count):
    prompt = f"""Create {count} multiple-choice questions from the material below.
Return ONLY JSON in this form:
[{{"question": "...", "options": ["A text", "B text", "C text", "D text"],
   "answer": 0, "explanation": "..."}}]
"answer" is the index (0-3) of the correct option.

MATERIAL:
{text}"""
    return ask_ai(prompt, as_json=True)


def study_tab():
    st.subheader("Study Notes and Quiz Generator")
    files = st.file_uploader("Upload slides, PDFs or notes",
                             type=["pdf", "pptx", "docx", "txt", "md"],
                             accept_multiple_files=True)
    count = st.slider("Number of quiz questions", 5, 20, 10)

    if st.button("Create study pack", key="study_btn") and files:
        with st.spinner("Reading your files..."):
            text = "\n\n".join(read_file_text(f) for f in files)[:150000]
        if not text.strip():
            st.error("No readable text found (scanned PDFs need OCR).")
            return
        try:
            with st.spinner("Writing summary and notes..."):
                notes = ask_ai(
                    "From the material below write:\n"
                    "## Summary (one short paragraph)\n"
                    "## Study Notes (clear headings, bullet points, key terms in bold)\n\n" + text)
            with st.spinner("Building the quiz..."):
                quiz = make_quiz(text, count)
        except Exception as e:
            st.error(f"Something went wrong: {e}")
            return
        st.session_state["study"] = {"notes": notes, "quiz": quiz}

    result = st.session_state.get("study")
    if not result:
        return

    st.markdown(result["notes"])
    st.download_button("Download notes (.md)", result["notes"], "study_notes.md")

    st.markdown("### Practice Quiz")
    with st.form("quiz_form"):
        answers = []
        for i, q in enumerate(result["quiz"]):
            answers.append(st.radio(f"{i + 1}. {q['question']}", q["options"],
                                    index=None, key=f"q{i}"))
        submitted = st.form_submit_button("Check answers")

    if submitted:
        score = 0
        for i, q in enumerate(result["quiz"]):
            correct = q["options"][q["answer"]]
            if answers[i] == correct:
                score += 1
                st.success(f"Q{i + 1}: Correct")
            else:
                st.error(f"Q{i + 1}: Correct answer is **{correct}**. {q['explanation']}")
        st.info(f"Your score: {score} / {len(result['quiz'])}")


# ----------------------------------------------------------------------
# Feature 3: Targeted file editor (.docx)
# ----------------------------------------------------------------------
def all_paragraphs(doc):
    """Every paragraph in the body and inside tables, in a fixed order."""
    paragraphs = list(doc.paragraphs)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                paragraphs.extend(cell.paragraphs)
    return paragraphs


def replace_in_paragraph(paragraph, old, new):
    """Replace text but keep the formatting (bold, font, size) of the paragraph."""
    for run in paragraph.runs:              # easy case: text is inside one run
        if old in run.text:
            run.text = run.text.replace(old, new, 1)
            return True
    full = paragraph.text                   # text is split across runs
    if old in full and paragraph.runs:
        paragraph.runs[0].text = full.replace(old, new, 1)
        for run in paragraph.runs[1:]:
            run.text = ""
        return True
    return False


def find_edits(paragraphs, instruction):
    numbered = "\n".join(f"[{i}] {p.text}" for i, p in enumerate(paragraphs) if p.text.strip())
    prompt = f"""You edit documents. Below is a document, one paragraph per line, each
starting with its number in square brackets.

User request: {instruction}

Return ONLY a JSON list of the smallest edits needed:
[{{"id": <paragraph number>, "old": "<exact text to replace, copied from that paragraph>",
   "new": "<replacement text>"}}]

Rules:
- Change ONLY what the request asks for. Do not touch anything else.
- "old" must be an exact substring of that paragraph, as short as possible.
- If the same change is needed in several paragraphs, add one edit per paragraph.
- If nothing matches, return [].

DOCUMENT:
{numbered}"""
    return ask_ai(prompt, as_json=True)


def editor_tab():
    st.subheader("Targeted File Editor")
    st.caption("Upload a Word file (.docx) and describe one change. Only that part is edited; "
               "the rest of the file, including formatting, stays exactly the same.")
    uploaded = st.file_uploader("Upload minutes / agenda (.docx)", type=["docx"], key="edit_file")
    instruction = st.text_area(
        "What should change?",
        placeholder='e.g. Replace "Mr. Ahmad Khan" with "Mr. Imran Shah" in the list of participants')

    if st.button("Apply edit", key="edit_btn") and uploaded and instruction:
        doc = Document(uploaded)
        paragraphs = all_paragraphs(doc)
        try:
            with st.spinner("Finding the part to change..."):
                edits = find_edits(paragraphs, instruction)
        except Exception as e:
            st.error(f"Something went wrong: {e}")
            return

        changes = []
        for edit in edits:
            idx = edit.get("id")
            if isinstance(idx, int) and 0 <= idx < len(paragraphs):
                if replace_in_paragraph(paragraphs[idx], edit["old"], edit["new"]):
                    changes.append(edit)

        if not changes:
            st.warning("No matching text was found, so the file was not changed.")
            return

        buffer = io.BytesIO()
        doc.save(buffer)
        st.session_state["edit"] = {"name": uploaded.name, "file": buffer.getvalue(),
                                    "changes": changes}

    result = st.session_state.get("edit")
    if result:
        st.success(f"{len(result['changes'])} change(s) made:")
        for c in result["changes"]:
            st.markdown(f"- ~~{c['old']}~~  →  **{c['new']}**")
        st.download_button(
            "Download edited file", result["file"], file_name=result["name"],
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ----------------------------------------------------------------------
# Page layout
# ----------------------------------------------------------------------
st.title("📓 StudyLM")
st.caption("Turn videos and documents into summaries, podcasts, notes and quizzes.")

tab1, tab2, tab3 = st.tabs(["🎙️ YouTube to Podcast", "📝 Notes and Quiz", "✏️ File Editor"])
with tab1:
    youtube_tab()
with tab2:
    study_tab()
with tab3:
    editor_tab()
