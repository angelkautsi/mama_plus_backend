
import os
import json
from pathlib import Path

from dotenv import load_dotenv
from pypdf import PdfReader
from google import genai

# Load backend environment variables
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("GEMINI_API_KEY")
MODEL = os.getenv(
    "GEMINI_EMBEDDING_MODEL",
    "gemini-embedding-001"
)

if not API_KEY:
    raise ValueError("GEMINI_API_KEY is missing from backend/.env")

client = genai.Client(api_key=API_KEY)

# Folders
PDF_FOLDER = BASE_DIR / "knowledge_base"
OUTPUT_FILE = BASE_DIR / "pdf_embeddings.json"

CHUNK_SIZE = 1000
BATCH_SIZE = 20
EMBEDDING_DIMENSIONS = 768


def extract_pdf_text(pdf_path):
    """Extract text from every page of a PDF."""
    reader = PdfReader(str(pdf_path))

    pages = []

    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""

        if text.strip():
            pages.append({
                "page": page_number,
                "text": text
            })

    return pages


def split_text(text, chunk_size=CHUNK_SIZE):
    """Split text into manageable chunks."""
    words = text.split()
    chunks = []

    for start in range(0, len(words), chunk_size):
        chunk = " ".join(words[start:start + chunk_size])

        if chunk.strip():
            chunks.append(chunk)

    return chunks


def generate_embeddings(texts):
    """Generate Gemini embeddings in batches."""
    embeddings = []

    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start:start + BATCH_SIZE]

        response = client.models.embed_content(
            model=MODEL,
            contents=batch,
            config={
                "task_type": "RETRIEVAL_DOCUMENT",
                "output_dimensionality": EMBEDDING_DIMENSIONS
            }
        )

        if not response.embeddings:
            raise RuntimeError("Gemini returned no embeddings.")

        embeddings.extend([
            list(item.values or [])
            for item in response.embeddings
        ])

    return embeddings


def main():
    PDF_FOLDER.mkdir(parents=True, exist_ok=True)

    pdf_files = list(PDF_FOLDER.glob("*.pdf"))

    if not pdf_files:
        print("No PDF files found in the knowledge_base folder.")
        return

    all_chunks = []

    for pdf_file in pdf_files:
        print(f"Extracting: {pdf_file.name}")

        pages = extract_pdf_text(pdf_file)

        for page in pages:
            chunks = split_text(page["text"])

            for chunk_index, chunk in enumerate(chunks):
                all_chunks.append({
                    "source": pdf_file.name,
                    "page": page["page"],
                    "chunk_index": chunk_index,
                    "text": chunk
                })

    if not all_chunks:
        print("No readable text was extracted from the PDFs.")
        return

    print(f"Generating embeddings for {len(all_chunks)} chunks...")

    vectors = generate_embeddings([
        item["text"] for item in all_chunks
    ])

    if len(vectors) != len(all_chunks):
        raise RuntimeError("Embedding count does not match chunk count.")

    for item, vector in zip(all_chunks, vectors):
        item["embedding"] = vector

    OUTPUT_FILE.write_text(
        json.dumps(all_chunks, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print(f"Successfully embedded {len(all_chunks)} chunks.")
    print(f"Output saved to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
