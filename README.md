# FinBase Customer Support Assistant

Customers ask about FinBase deposits, payments, cards, savings, loans and KYC. The assistant answers only from six FinBase policy PDFs, shows the clause and page behind each statement, and says so when the documents don't cover a question.

**Live app:** _add your URL_ | **Video:** _add your URL_

## The problem

A general chatbot will happily guess a foreclosure charge. In banking a guess is worse than no answer, so this app uses retrieval-augmented generation (RAG): it finds the relevant policy text first, lets the model write only from that text, then checks the result before showing it.

## Features

- Answers with numbered citations that open the policy text and the PDF page
- Follow-up questions ("What about senior citizens?")
- Clear refusals for questions the documents don't cover
- A check that every figure in an answer appears in the text it cites
- Meaning-based and keyword search combined
- An evaluation script with retrieval and answer measures

## Architecture

```mermaid
flowchart TB
  subgraph Build["When a PDF is added or changed"]
    A[Six policy PDFs] --> B[Read text and tables<br/>PyMuPDF]
    B --> C[Clean<br/>rupee signs, line breaks, headers]
    C --> D[Split by section, FAQ and table row]
    D --> E[Embed<br/>all-MiniLM-L6-v2]
    E --> F[(ChromaDB)]
  end
  subgraph Ask["For each question"]
    Q[React chat] -->|POST /api/chat| R[Resolve follow-ups]
    R --> S[Vector + BM25 search]
    F --> S
    S --> T{Relevant enough?}
    T -->|no| N[Say it isn't covered]
    T -->|yes| U[Gemini writes from the passages]
    U --> V{Figures match the cited text?}
    V -->|no, first time| U
    V -->|no, second time| W[Withhold it, show the passages]
    V -->|yes| X[Answer with citations]
  end
```

## Technology

| Part | Choice | Why |
|---|---|---|
| API | FastAPI | Input validation and automatic API docs |
| PDF reading | PyMuPDF | Gives fonts and positions, which are needed for headings and tables |
| Embeddings | all-MiniLM-L6-v2 on ONNX Runtime | Free and local. Same model as Sentence Transformers but without PyTorch, to suit small servers |
| Vector database | ChromaDB | Saves to disk, supports filters, no separate server |
| Keyword search | BM25 (`rank-bm25`) | Finds exact codes and amounts that embeddings blur |
| LLM | Gemini, through `google-genai` | Structured JSON replies |
| Interface | React with Vite | |

## Run it on your computer

You need Python 3.11 or newer (tested on 3.13) and Node.js 22.

**1. Check the PDFs.** `sample_1.pdf` to `sample_6.pdf` are in `backend/data/`.

**2. Start the backend.** The first start downloads the embedding model (about 80 MB).

```powershell
cd backend
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env           # Mac/Linux: cp .env.example .env
uvicorn app.main:app --reload
```

Put your Gemini key in `backend/.env` as `LLM_API_KEY`, then restart. Without a key the app runs but shows policy passages instead of written answers.

**3. Start the frontend** in a second terminal, then open http://localhost:5173.

```powershell
cd frontend
npm install
npm run dev
```

**4. Compare the extracted text with the PDFs** before trusting any answer:

```powershell
cd backend
python -m app.ingest --inspect sample_5.pdf
```

**5. Run the tests** from the project folder with the backend environment active: `python -m pytest`

## Environment variables

| Name | Default | Meaning |
|---|---|---|
| `LLM_API_KEY` | none | Gemini API key |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Any Gemini text model your key can use |
| `FRONTEND_URL` | `http://localhost:5173` | Sites allowed to call the API, separated by commas |
| `VECTOR_DB_PATH` | `backend/vector_store` | Where the index is saved |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | 700, 100 | In characters. The index rebuilds when they change |
| `TOP_K` | 4 | Passages given to the model |
| `MIN_SIMILARITY` | 0.25 | Below this, the app says the question isn't covered |
| `CATEGORY_MODE` | `boost` | How a named product affects search: `none`, `boost`, `filter` |
| `REQUESTS_PER_MINUTE` | 30 | Limit for the whole app, to protect the LLM quota |
| `VITE_API_URL` (frontend) | empty | Only if the API is hosted at a different address |

## API

Interactive documentation is at `/docs`.

| Method and path | Purpose |
|---|---|
| `POST /api/chat` | Ask a question |
| `DELETE /api/chat/{conversation_id}` | Forget a conversation |
| `GET /api/documents/{name}` | Open a policy PDF |
| `GET /api/health` | Status, number of chunks, state of each PDF |

```json
POST /api/chat
{ "question": "What is the UPI daily limit?", "conversation_id": "session_001" }
```

The reply has `answer`, `status`, `grounded`, `conversation_id` and `sources` (document, section, clause, page, excerpt, link, relevance). `status` is one of:

- `answered`: passed the checks
- `not_found`: the documents don't cover it
- `unverified`: a figure couldn't be matched to its source, so the answer was withheld
- `passages_only`: no LLM key is set

## How it works

**Dataset.** Six PDFs, about 150 pages: fixed deposits and wealth, payments and UPI, credit cards, savings, personal loans, KYC and security. Reading them closely shaped the design:

| What the PDFs contain | What the pipeline does |
|---|---|
| 600 FAQs that are really 60, each repeated ten times with new case numbers | Indexes each once and remembers all ten clause codes |
| One operations template repeated in about 15 sections per document | The same |
| ₹ missing from the font, read as the letter "I" (`I1,000`) | Detects it by font and restores ₹ |
| Tables split by page breaks, some leaving only the header or one row behind | Rejoins the pieces |
| Values that disagree within a document | Shows the model both, with a rule to report both |

**Preprocessing.** Headers and footers are found by repetition and removed. Tables are rewritten as `Card: Neo; Annual Fee: Zero`, so a value never loses its column. The contents list and leftover Markdown marks are dropped.

**Chunking.** Chunks follow the document: they never cross a section, FAQ questions stay with their answers, and table rows are never cut. Each chunk is embedded with its document title and section.

**Repeats.** Two chunks are merged only if they are identical once reference numbers (case numbers, clause codes) are ignored, and they sit under the same section title. Amounts, rates and periods are always compared, so "18 months" and "26 months" stay separate. This takes the index from 948 chunks to 142. Without it, copies of one FAQ fill the results.

**Retrieval.** Vector and BM25 results are merged by rank with reciprocal rank fusion, because their scores aren't comparable. If a question names exactly one product, passages from that document get a small boost. It is not a strict filter, because a wrong guess would hide the right answer. If a question names two products, each gets a share of the places.

**Prompt.** The model sees numbered passages and must return JSON: whether the question can be answered, the answer, and the passages used. It must copy figures exactly and include conditions. The full prompt is in `backend/app/services/llm_service.py`.

**Citations.** The model only gives passage numbers. The backend looks up the document, section, clause and page, so a citation can't be invented.

**Preventing made-up answers**

1. Questions with no similar passage never reach the model.
2. The model can declare a question unanswerable.
3. Every number in the answer must appear in the cited passages or in the question, and a percentage must match a percentage. If not, the model gets one chance to correct it, then the answer is withheld.
4. Passages and questions are marked as data, so instructions inside them should be ignored.

**Memory.** The last four turns are used only to turn a follow-up into a full question. Facts always come from a new search.

## Evaluation

`backend/app/evaluation/test_questions.json` has 48 questions: 42 the documents answer (direct, numerical, conditional, comparison, table lookup, paraphrased, follow-up, cross-document, conflicting sources) and 6 they don't. Each has the text a correct passage must contain and the facts a correct answer must contain, all taken from the PDFs.

```powershell
cd backend
python -m app.evaluation.evaluate --retrieval-only   # no LLM needed
python -m app.evaluation.evaluate                    # also scores answers
python -m app.evaluation.evaluate --compare          # compares settings
```

Reports are saved in `backend/app/evaluation/results/`. The definitions of Precision@K, Recall@K, MRR, correctness and citation accuracy are at the top of `evaluate.py`.

### Results

**Retrieval, offline baseline.** Measured on the six PDFs with word-overlap vectors in place of MiniLM, plus BM25.

| Configuration | Precision@K | Recall@K | MRR |
|---|---|---|---|
| **Chosen: 700 characters, K = 4, hybrid** | 0.49 | 1.00 | 0.85 |
| Chunk size 400 | 0.45 | 0.90 | 0.82 |
| Chunk size 1000 | 0.48 | 0.96 | 0.84 |
| K = 3 | 0.56 | 0.92 | 0.83 |
| K = 6 | 0.35 | 1.00 | 0.85 |
| Without keyword search | 0.41 | 0.90 | 0.77 |
| Without product preference | 0.48 | 0.96 | 0.82 |
| Repeats not merged* | 0.68 | 0.85 | 0.81 |

\* Measured before two-product questions got shared places. Precision looks better there only because ten copies of the same FAQ all count as relevant, while the passages that complete an answer are pushed out.

What this shows: K = 4 is the smallest value that finds everything, keyword search matters, and overlap makes no difference because chunks already end at section boundaries. The settings were chosen on these same questions, so expect somewhat lower scores on new ones.

**With MiniLM and Gemini.** _Not measured yet. Run the commands above and fill this in._

| Measure | Result |
|---|---|
| Precision@4, Recall@4, MRR | |
| Correct answers (of 42) | |
| Citation accuracy | |
| Unsupported questions declined (of 6) | |
| Time per answer | |

### Problems found in the documents

These are in the PDFs themselves, so the app reports them instead of choosing.

- Loan e-mandate and stamp duty: ₹150 to ₹400 in Section 4.2, ₹150 to ₹350 in Section 21.
- Late refund of a failed merchant payment: ₹100 a day after T+2 in Section 2, after T+5 in Section 21.
- Loan FAQs refer to Section 4.2 for foreclosure, but the rule is in Section 6.2. Citations here point to where the text really is.
- Two amounts are misprinted: `₹1,00,0` (loan cancellation) and `₹5,00,0` (contactless limit). They are left as printed.
- The credit card contents list a rewards redemption section that doesn't exist, so questions about redeeming points are declined.

## Deploy

The `Dockerfile` puts the website, API, model and index in one container, so there is one URL and no storage to set up.

1. Push the project to GitHub, including the six PDFs in `backend/data/`. If the PDFs are confidential, use a private repository and give the reviewers access.
2. In Render choose **New > Blueprint** and select the repository. It reads `render.yaml`.
3. Enter `LLM_API_KEY` when asked.
4. Open the URL in a private window and try all six subjects, a follow-up and an unsupported question.

Free Render services sleep after 15 minutes without traffic, and the next visit takes about a minute. Open the app shortly before a demo.

## Limitations

- The figure check covers digits. It doesn't catch a wrong word, such as "before" instead of "after", or an amount written as "one lakh".
- Conversations are kept in memory, so a restart clears them, and the app must run as a single process.
- MiniLM reads about 256 tokens at a time and is trained mostly on English. Hindi questions will work less well.
- Scanned PDFs need OCR, which isn't included.

## Possible improvements

- Rerank passages with a cross-encoder
- Stream answers as they are written
- Prefer the newest policy when documents have different effective dates (all six are dated October 1, 2026)
- Track which questions go unanswered, to find gaps in the policies
