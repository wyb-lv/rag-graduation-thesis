# RAG QA API

API tra loi cau hoi dua tren tai lieu (RAG hybrid), index tai lieu va xu ly Voice/Call. Backend: FastAPI (`app/api.py`).

Luong xu ly `/ask`, `/ask/stream`: cau hoi -> chuan hoa -> mo session: lich su + khoa/kho -> router Gemini tu suy luan y dinh: chao hoi / tan cong / ngoai pham vi / thieu thong tin tra loi co dinh va dung o day, con lai duoc viet lai thanh cau tim kiem doc lap -> model embedding (`BAAI/bge-m3`, `sentence-transformers`, chi dense; nhanh lexical la BM25 tu viet) -> Qdrant hybrid search (loc payload ngay trong tung nhanh tim vector; prefetch dense + bm25, hop nhat RRF; Qwen viet lai cau tim kiem, dense + bm25 tim cho ca hai cau va RRF mot lan tren moi danh sach) -> top 10 (`TOP_K_RETRIEVAL`) -> `Horizon-Labs/multilingual-reranker-base` (CrossEncoder, sentence-transformers) -> top 5 doan -> prompt co rao (doan trich + lich su + cau hoi goc) -> Groq Qwen -> guard dau ra -> luu luot vao session & MongoDB -> cau tra loi co trich dan. Khong con luat tu khoa nao phan loai cau hoi: router loi thi cau hoi di thang vao RAG. Moi buoc tren luon chay, khong co cong tac bat / tat nao.

## Chay local

```bash
cd ai-service
pip install -r requirements.txt   # torch cai rieng theo CUDA/CPU, xem requirements.txt
docker compose up -d qdrant       # tu thu muc goc repo: Qdrant tai http://127.0.0.1:6333
.venv/bin/uvicorn app.api:app --reload --port 8000
```

Nap du lieu vao Qdrant qua RabbitMQ (tu `file-service` sau khi OCR xong) hoac goi `POST /embed`. Truy van va ghi di qua alias `quy_dinh` (`QDRANT_COLLECTION`); collection that dung sau no (mac dinh `quy_dinh_hybrid_v4`) duoc tu dong tao boi `qdrant_setup.create_collection()` neu chua co, collection co san tu truoc khi co alias duoc gan alias luc khoi dong.

CLI: `.venv/bin/python -m app.rag.query_model [--kho KHO] [--date YYYY-MM-DD] "cau hoi"`.

Cau hinh tap trung o `app/config.py` (nap `.env` bang `load_dotenv(..., override=False)`). Cac bien moi truong doc tu `.env` / `environment` cua compose gom `GROQ_API_KEY`, `GROQ_QWEN_MODEL`, `QDRANT_URL`, `GROQ_CACHE_DIR`, `OCR_VL_URL`, `INTERNAL_TOKEN`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `ROUTER_*`, `SESSION_*`, `STT_*`, `TTS_*`, `EDGE_TTS_ENABLED`, `ELEVENLABS_*`, `VOICE_*`, `MAX_AUDIO_BYTES`, `CALL_GREETING_TEXT`, `MONGODB_*` (them `RABBITMQ_URL`, `FILE_SERVICE_URL` cho consumer). Cac gia tri con lai la hang so trong `app/config.py`: sua o do roi build lai `ai-service`.

| Bien | Mac dinh | Y nghia |
|---|---|---|
| `GROQ_QWEN_MODEL` | (bat buoc) | ID model Qwen tren Groq, vi du `qwen/qwen3.8-27b` |
| `GROQ_API_KEY` | (bat buoc) | Groq API key (ten cu `API_KEY` khong con duoc doc) |
| `GROQ_REASONING_EFFORT` | `low` | Muc reasoning cua Qwen (`none` = tat); de trong = khong gui tham so. Hang so trong `app/config.py`, khong doc tu env |
| `GROQ_RPM` / `GROQ_TPM` | `30` / `8000` | Gioi han toc do phia client |
| `GROQ_MAX_RETRIES` | `5` | So lan thu lai khi 429/timeout (backoff mu, ton trong `Retry-After`) |
| (viet lai cau hoi) | luon chay | Qwen viet lai cau tim kiem; dense + bm25 tim cho ca hai cau, RRF mot lan tren moi danh sach (gop trung theo id) truoc khi rerank. Them mot lan goi Groq moi cau hoi RAG (cau hoi cho buoc nay toi da `QUERY_REWRITE_TIMEOUT_S`, mac dinh 6 s, tinh ca ket noi va thu lai; 429 / mat ket noi duoc thu lai mot lan sau 1 s, timeout thi khong); loi thi tim mot cau nhu cu |
| `GROQ_CACHE_DIR` | `.groq_cache` | Cache dia theo hash (model, prompt), luon bat |
| `WARMUP_WAIT_S` | `900` | Model embedding + reranker luon duoc nap ngay khi server khoi dong (thread nen). Request toi luc dang warm-up doi toi da chung nay (giay) roi moi chay router / viet lai / truy van; warm-up xong som thi di ngay |
| `OCR_VL_URL` | `http://localhost:8089` | Container `paddleocr-vl-api` (compose: `http://paddleocr-vl-api:8080`) nhan trang scan, tra Markdown |
| `OCR_VL_TIMEOUT_S` | `1800` | Cho toi da cho MOT lo trang scan |
| `OCR_PAGES_PER_REQUEST` | `8` | So trang scan gui trong mot request sang PaddleOCR-VL |
| `OCR_SCAN_IMAGE_COVER` | `0.5` | Trang PDF co anh phu tu ti le nay tro len (hoac khong co chu hien thi) coi la scan; con lai doc thang lop chu |
| `OCR_IGNORE_LABELS` | `header,header_image,footer,footer_image,aside_text` | Nhan khoi layout khong dua vao van ban (dau / chan trang). `number` khong nam o day vi layout gan nhan do cho ca gia tri that (vd "Tong so tin chi tich luy: 120") |
| `OCR_PAGE_NUMBER_MARGIN` | `0.1` | So trang = khoi `number` nam trong ty le chieu cao nay o dau / cuoi trang va khong chung hang voi khoi nao khac; chi khoi nay bi bo |
| `TOP_K_RETRIEVAL` / `TOP_K_RERANK` | `10` / `5` | So ung vien lay tu Qdrant / so doan dua vao LLM |
| `QDRANT_URL` / `QDRANT_COLLECTION` | `http://localhost:6333` / `quy_dinh` | `quy_dinh` la ALIAS Qdrant; collection that mac dinh `quy_dinh_hybrid_v4` (`QDRANT_INITIAL_COLLECTION`, dense BGE-M3). Doi model embedding thi goi `POST /reindex` de dung lai chi muc vao collection moi roi doi alias (vector hai model deu 1024 chieu nen tron chung mot collection khong bao loi nhung xep hang sai). `quy_dinh_hybrid_v3` (Vietnamese_Embedding_v2) la ban cu, khong con dung |
| `EMBED_DEVICE` / `RERANK_DEVICE` | tu chon | `cuda:0` hoac `cpu`. Dat `RERANK_DEVICE=cpu` de nhuong ~1.1GB VRAM |
| `RERANK_MODEL` / `RERANK_REVISION` | `Horizon-Labs/multilingual-reranker-base` / commit da ghim | Reranker CrossEncoder (sentence-transformers); weights, config, tokenizer lay dung revision nay. `RERANK_MODEL` co the la thu muc local |
| `RERANK_DTYPE` | `float16` | dtype tren GPU (tren CPU luon `float32`) |
| `RERANK_CPU_ON_OOM` | `0` | CUDA OOM ngay ca khi cham 1 doan/lan thi chuyen reranker sang CPU |
| `EMBED_BATCH_SIZE` / `EMBED_MAX_LENGTH` | `16` / `768` | Tu dong giam batch khi OOM |
| `RERANK_BATCH_SIZE` / `RERANK_MAX_LENGTH` | `16` / `512` | So cap (cau hoi, doan) cham mot luot (chia doi khi OOM) / so token toi da cua ca cap, phan thua bi cat |
| `RERANK_MIN_SCORE` | `0.2` | Diem rerank (sigmoid, 0..1) toi thieu cua mot doan; `0` de tat |
| `HNSW_EF` | `64` | efSearch cua nhanh dense |
| `HYBRID_LEGS` | `dense,bm25` | Cac nhanh cua pipeline hybrid, lay tu `dense`, `bm25`. Ten khac thi truy van bao `ValueError` |
| `FIELD_LOAI_VAN_BAN` | `loai_van_ban` | Ten field payload dung de loc theo `loai_van_ban` |
| `FIELD_KHO`, `..._DOI_TUONG`, `..._HIEU_LUC_TU`, `..._HIEU_LUC_DEN`, `..._KHOA_TU`, `..._KHOA_DEN` | `kho`, `doi_tuong`, `hieu_luc_tu`, `hieu_luc_den`, `khoa_tu`, `khoa_den` | Ten field payload dung de index/loc |
| `GUARD_MAX_QUESTION_CHARS` | `1000` | Cau hoi dai hon bi cat (sau khi chuan hoa) |
| `GUARD_CANARY` | (de trong) | De trong = suy ra tu noi dung system prompt, on dinh giua cac lan chay nen cache dia Groq van trung |
| `GUARD_REFUSAL_ANSWER`, `GUARD_REPLY_GREETING` / `_CAPABILITY` / `_META` / `_THANKS` / `_GOODBYE`, `OFF_TOPIC_ANSWER`, `CLARIFY_ANSWER_TOPIC` / `_AUDIENCE` / `_TIME` | xem `config.py` | Cau tra loi co dinh (moi chu hien ra cho nguoi dung deu lay tu day, khong bao gio tu chuoi do router sinh ra) |
| `GEMINI_API_KEY` | (nen co) | Router Gemini (goi thang REST `generateContent` bang httpx) luon chay; thieu khoa thi moi request di thang vao RAG va server canh bao luc khoi dong. Gui o header `x-goog-api-key`; khong bao gio log, khong nam trong image |
| `GEMINI_MODEL` (hang so `ROUTER_MODEL`) | (nen co) | Id model Gemini, vi du `gemini-3.5-flash-lite` (stable; khong dung ban `*-preview`). Tien to `gemini/` kieu cu van duoc chap nhan va bi bo |
| `ROUTER_TIMEOUT_S` / `ROUTER_MAX_RETRIES` | `10` / `1` | Timeout moi lan goi / so lan thu lai (timeout, mat ket noi, 5xx; 429 va 4xx khac khong thu lai). Do thuc te 1-9 s moi lan goi (p95 ~8.8 s); xau nhat truoc khi roi vao RAG la (1 + retry) x timeout = 20 s |
| `ROUTER_RPM` | `15` | Gioi han trong tien trinh; het ngan sach thi request vao thang RAG. Google khong cong bo RPM free tier (xem trong AI Studio) |
| `ROUTER_MIN_CONFIDENCE` / `ROUTER_BLOCK_CONFIDENCE` / `ROUTER_OFFTOPIC_CONFIDENCE` / `ROUTER_CLARIFY_CONFIDENCE` | `0.5` / `0.7` / `0.8` / `0.7` | Quyet dinh duoi nguong thi coi la `rag` |
| `ROUTER_HISTORY_TURNS` | `3` | So luot lich su gui cho router |
| `ROUTER_REASONING_EFFORT` | `low` | Khong dat `none` voi gemini-3.5-flash-lite: `standalone_query` lap vo han |
| `SESSION_TTL_S` / `SESSION_MAX_SESSIONS` | `1800` / `200` | Het han (tu luot luu cuoi, index TTL cua MongoDB xoa) hoac vuot so session thi xoa (LRU) |
| `SESSION_MAX_TURNS` / `SESSION_MAX_HISTORY_TOKENS` | `6` / `1500` | Cua so lich su dua vao prompt: lay cai nho hon |
| `MONGODB_URI` | `mongodb://localhost:27017` | Luu session va luu tru hoi thoai lau dai (luon bat), vd `mongodb://user:pass@mongodb:27017/?authSource=admin` (`session_id` la khoa cuoc hoi thoai) |
| `MONGODB_DB` / `MONGODB_TIMEOUT_MS` | `hsu_chatbot` / `2000` | Ten database / thoi gian cho chon server. MongoDB chet thi moi luot hoi dap cham them toi vai lan chung nay (cau tra loi van duoc tra, khong co lich su) |
| `INTERNAL_TOKEN` | (rong) | Token xac thuc header `X-Internal-Token` khi goi `/internal/**` cua `file-service` |
| `STT_PROVIDER` / `STT_MODEL` / `ELEVENLABS_STT_MODEL` | `elevenlabs` / `whisper-large-v3` / `scribe_v2` | Provider STT (`elevenlabs` \| `groq`); `elevenlabs` fallback ve Groq Whisper khi loi/cooldown |
| `STT_LANGUAGE` / `STT_VAD_ENERGY_THRESHOLD_DB` | `vi` / `-38.0` | Ngon ngu nhan dien & nguong nang luong VAD (dBFS) |
| `TTS_PROVIDER` / `EDGE_TTS_ENABLED` / `TTS_VOICE` / `TTS_RATE` | `elevenlabs` / `false` / `vi-VN-HoaiMyNeural` / `+0%` | Provider TTS (`elevenlabs` \| `google` \| `edge`), giong doc & toc do |
| `ELEVENLABS_API_KEY` / `ELEVENLABS_TTS_MODEL` / `ELEVENLABS_VOICE_ID` | (nen co) / `eleven_flash_v2_5` / `pNInz6obpgDQGcFmaJgB` | Cau hinh ElevenLabs TTS/STT; thieu key hoac loi thi TTS fallback Google TTS (va Edge-TTS neu bat) |
| `VOICE_TOP_K` / `VOICE_DENSE_MIN_SCORE` / `VOICE_MAX_TOKENS` | `4` / `0.55` / `1024` | Tham so Voice RAG Fast-Path chi ap dung cho `/call/turn` |
| `MAX_AUDIO_BYTES` / `CALL_GREETING_TEXT` | `5242880` / loi chao mac dinh | Gioi han file audio upload (5 MB) va cau chao `/call/greeting` |

Base URL mac dinh: `http://localhost:8000`

## Pipeline: hybrid roi rerank

Luon chay hybrid roi rerank (khong con tham so `mode`; client cu van gui `mode` thi bi bo qua):

1. Qdrant: prefetch cac nhanh trong `HYBRID_LEGS` (`dense` + `bm25`; moi nhanh `TOP_K_RETRIEVAL` = 10), hop nhat RRF o phia Qdrant, lay 10 ung vien.
2. `multilingual-reranker-base` cham lai va giu 5 doan (cham CA HAI cau, cau goc va cau viet lai, diem la trung binh; neu cham rieng cau goc thi tu long nhu "rot mon" chi duoc ~0.1 va bi loai het), bo doan co diem duoi `RERANK_MIN_SCORE`.

Moi nhanh la mot `Prefetch` trong cung mot request toi Qdrant va **cung mang mot bo loc** (`kho`, hieu luc, `khoa`, `loai_van_ban`). Bo loc nam o tung nhanh tim vector nen Qdrant ap no ngay trong luc tim, khong loc sau khi da lay top-k. Nhanh `dense` la vector cua model embedding (BGE-M3, sentence-transformers, GPU); nhanh `bm25` la BM25 tu viet (`app/bm25.py`, CPU; token am tiet + bigram, Qdrant nhan IDF luc truy van). Cau viet lai them hai nhanh nua (cung bo loc) va tat ca cac danh sach vao MOT lan RRF; chunk nam trong nhieu danh sach chi xuat hien mot lan.

Nhanh nao khong co token (vd cau hoi chi co dau cau) thi bi bo; khong con nhanh nao thi dung `dense`. Chi con mot nhanh thi truy van thang nhanh do, khi do `score` la diem cua nhanh chu khong phai diem RRF.

## Endpoints

### GET /health

Kiem tra server con song va trang thai nap model.

**Response `200`**
```json
{ "status": "ok", "models": "ready" }
```

| `models` | Y nghia |
|---|---|
| `pending` | Dang nap model (~15s sau khi server len). Request toi luc nay van duoc xu ly, chi cho nap xong |
| `ready` | Model da nap va chay thu xong, cau hoi tra loi ngay |
| `error` | Warmup loi (xem log server); model se duoc nap lai o request dau tien |

### POST /ask

Gui cau hoi, nhan cau tra loi cua LLM kem nguon trich dan.

**Request body**
```json
{
  "question": "Thi sinh duoc dang ky toi da bao nhieu nguyen vong?",
  "top_k": 5,
  "kho": "hoc_vu",
  "reference_date": "2026-01-31",
  "khoa": 2024,
  "loai_van_ban": ["thong_bao", "quy_che"],
  "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff",
  "reset": false
}
```

| Field | Type | Bat buoc | Mac dinh | Ghi chu |
|---|---|---|---|---|
| `question` | string | co | - | Khong duoc rong |
| `top_k` | int | khong | `5` | So doan van lay lam ngu canh (1-10) |
| `kho` | string | khong | - | Thu hep trong cac kho duoc doc (xem "Kho tai lieu"); kho khong duoc doc thi khong co doan nao |
| `reference_date` | date | khong | hom nay | Chi lay van ban con hieu luc tai ngay nay |
| `khoa` | int | khong | - | Khoa cua sinh vien (`1990`-`2100`); loc theo `khoa_tu`/`khoa_den`. Ho so co khoa thi dung khoa cua ho so |
| `loai_van_ban` | string[] | khong | - | Chi tim trong cac loai van ban nay: `quy_che`, `quy_dinh`, `thong_bao`, `bieu_mau`, `huong_dan`, `khac` (chunker suy ra tu ten tai lieu). Bo trong hoac `[]` = khong loc; gia tri khong ton tai thi khong co doan nao (`in_scope=false`) |
| `session_id` | string (UUID) | khong | server tao UUID v4 | Khong phai UUID -> `400`. Phai gui lai gia tri server tra ve de cac cau hoi lien tuc dung chung lich su; id chua tung thay (vd da het han) la session moi |
| `reset` | bool | khong | `false` | Xoa lich su session truoc khi xu ly request nay (khong can route `DELETE` moi) |

Server khong bao gio nhan lich su tu client: moi truong khac ngoai bang tren (ke ca `history`) bi bo qua.

Loc theo ngay va metadata: van ban hop le khi `hieu_luc_tu <= reference_date <= hieu_luc_den` va `khoa_tu <= khoa <= khoa_den`; thieu mot dau (hoac `null`) coi nhu khong gioi han o phia do. Chunker ghi `loai_van_ban`, `dieu`, `chuong`, `khoa_tu`, `khoa_den`, `document_id`, `paragraph_index`, `managed` trong payload; `kho`, `hieu_luc_tu`, `hieu_luc_den` do `POST /embed` hoac message RabbitMQ truyen vao. Tai lieu phan trang (PDF, anh, DOCX co dau ngat trang cua Word) co them `trang`, `trang_cuoi` (thu tu trang cua tep, tu 1); TXT va DOCX khong co dau ngat thi khong co. Tai lieu lap chi muc truoc khi co so trang phai chay OCR lai.

**Response `200`**
```json
{
  "answer": "Thi sinh duoc dang ky toi da 15 nguyen vong [quy_che.pdf].",
  "in_scope": true,
  "sources": [
    {
      "source": "quy_che.pdf",
      "text": "Thi sinh duoc dang ky toi da 15 nguyen vong ...",
      "score": 0.6004,
      "rerank_score": 0.6004,
      "payload": { "source": "quy_che.pdf", "text": "Thi sinh duoc dang ky toi da 15 nguyen vong ..." }
    }
  ],
  "intent": "rag",
  "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff"
}
```

Prompt yeu cau chi tra loi tu cac doan duoc cung cap, trich dan ten van ban va Dieu/Khoan cho tung khang dinh, va noi ro khi cac doan khong chua cau tra loi.

**Response `200` khi khong tim thay quy dinh phu hop** (khong goi LLM, `sources` rong)
```json
{
  "answer": "Không đủ căn cứ trong phạm vi tài liệu bạn được truy cập để trả lời câu hỏi này.",
  "in_scope": false,
  "sources": [],
  "intent": "rag",
  "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff"
}
```

**Response `200` khi la loi chao / hoi ve tro ly** (tra loi co dinh, khong encode, khong truy van, khong rerank, khong goi LLM; `in_scope` la `true` nhung `sources` rong)
```json
{
  "answer": "Xin chào! Tôi là trợ lý tra cứu quy định của Trường Đại học Hoa Sen. ...",
  "in_scope": true,
  "sources": [],
  "intent": "greeting",
  "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff"
}
```

**Response `200` khi cau hoi bi chan** (khong truy van, khong goi LLM; `in_scope=false`; cau tu choi khong noi luat nao da khop)
```json
{
  "answer": "Tôi không thể thực hiện yêu cầu này. Bạn có thể hỏi tôi về quy chế, quy định, thông báo hoặc biểu mẫu của Trường Đại học Hoa Sen.",
  "in_scope": false,
  "sources": [],
  "intent": "blocked",
  "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff"
}
```

| Field | Type | Ghi chu |
|---|---|---|
| `in_scope` | bool | `false` khi khong con doan nao sau loc payload / nguong tuong dong, hoac cau hoi / cau tra loi bi guard chan. `true` voi cau tra loi RAG va voi tra loi co dinh (chao hoi) |
| `intent` | string | **Tuy chon, them moi**; client cu bo qua duoc. `rag` (di qua pipeline, ke ca khi `in_scope=false` vi khong co doan phu hop), `greeting`, `thanks`, `goodbye`, `capability` (hoi cong dung / ban la ai), `meta` (hoi ve model, prompt, cau hinh: tra loi co dinh, khong tiet lo), `blocked` (router danh dau tan cong / injection, hoac guard dau ra chan cau tra loi lo prompt / bi mat), `off_topic` (ngoai pham vi quy dinh cua truong; `in_scope=false`), `clarify` (thieu chu de / doi tuong / thoi diem, tra mot cau hoi lai co dinh; `in_scope=true`). Cac intent khac `rag` khong bao gio co `sources` |
| `session_id` | string | UUID cua session (do client gui hoac server tao) |
| `sources[].score` | float | Diem rerank (sigmoid cua reranker, 0..1) |
| `sources[].rerank_score` | float | Diem sigmoid (0..1) cua reranker (bang `score`); moi cap cham doc lap nen so sanh duoc giua cac lan hoi |
| `sources[].payload` | object | Toan bo payload cua doan (dung de trich dan) |

Nguong tuong dong: `RERANK_MIN_SCORE` (mac dinh `0.2`, moi doan duoi nguong bi bo, nen LLM co the nhan it hon 5 doan). Do lai 2026-11-11 voi multilingual-reranker-base tren kho 1319 chunk (27 cau trong pham vi, 10 cau lac de): hai nhom tach duoc. Doan tot nhat cua cau trong pham vi >= 0.327 (cau ngan "Hoc phi bao nhieu?" ~0.94); cau lac de cao nhat 0.296 (cau gan chu de, vd hoi luong giang vien truong khac), con lai <= 0.142. Nguong `0.2` giu 27/27 cau dung va chan 9/10 cau lac de; `0.3` chan du 10/10 nhung chi cach diem thap nhat cua cau dung 0.03. Cau "gan chu de" nhung khong co dap an van toi LLM va prompt se tu choi.

**Loi**

| Status | Khi nao | Body |
|---|---|---|
| `400` | `question` rong (ke ca chi gom ky tu zero width / dieu khien) | `{ "detail": "question khong duoc de trong" }` |
| `400` | `session_id` khong phai UUID | `{ "detail": "session_id phai la UUID" }` |
| `422` | Tham so khong hop le (vd `top_k` ngoai 1-10) | chi tiet validation |
| `500` | Server thieu bien moi truong (`.env`) | `{ "detail": "Thieu bien moi truong: ..." }` |
| `502` | Qdrant loi, hoac Groq that bai sau khi het so lan thu lai (429/timeout) | `{ "detail": "Loi khi truy van Qdrant/goi LLM: ..." }` |

### POST /ask/stream

Nhu `/ask` (cung request body) nhung tra cau tra loi dang **Server-Sent Events** (`Content-Type: text/event-stream`), tung doan token ngay khi Groq sinh ra. Dung `fetch` + `ReadableStream` (khong dung `EventSource` vi `EventSource` chi ho tro GET).

Moi su kien la mot dong `data: <JSON>` ket thuc bang dong trong, theo thu tu:

```
data: {"event": "sources", "in_scope": true, "sources": [{"source": "quy_che.pdf", "text": "...", "score": 0.6004, "rerank_score": 0.6004, "payload": {...}}], "session_id": "6f9619ff-8b86-4011-b42d-00c04fc964ff"}

data: {"event": "delta", "text": "Thí sinh "}

data: {"event": "delta", "text": "được đăng ký tối đa 15 nguyện vọng [quy_che.pdf]."}

data: [DONE]
```

| Su kien | So lan | Noi dung |
|---|---|---|
| `sources` | 1, dau tien | `in_scope` + `sources` (cung dinh dang voi `/ask`) |
| `delta` | >= 1 | `text`: doan tiep theo cua cau tra loi, noi lai theo thu tu. Ngoai pham vi (`in_scope=false`): 1 `delta` duy nhat la cau "Không đủ căn cứ trong phạm vi..." va khong goi LLM. Chao hoi / bi chan: 1 `delta` duy nhat la cau tra loi co dinh |
| `error` | 0-1 | `detail`: loi khi dang sinh cau tra loi. Stream dong ngay sau do, **khong** co `[DONE]`. Guard dau ra phat hien canary / lo system prompt / bi mat giua chung thi `detail` la cau tu choi (`GUARD_REFUSAL_ANSWER`); cac `delta` da gui truoc do (khong chua du mau lo) khong thu hoi duoc |
| `[DONE]` | 1, cuoi cung | Cau tra loi da xong |

- Tra loi co dinh (chao hoi, cau bi chan, `off_topic`, `clarify`) van theo dung hop dong tren: `sources` voi danh sach rong (`in_scope=true` cho chao hoi va `clarify`, `false` cho cau bi chan va `off_topic`), dung 1 `delta`, roi `[DONE]`. Su kien `sources` cua chung co them khoa `intent` (`greeting`, `thanks`, `goodbye`, `capability`, `meta`, `blocked`, `off_topic`, `clarify`); su kien `sources` cua cau hoi RAG **khong** co khoa nay.
- Su kien `sources` luon co them khoa `session_id`. Luot hoi dap chi duoc luu sau delta cuoi (truoc `[DONE]`); stream loi (`error`) thi khong luu gi. Khoa session duoc giu den het stream: request thu hai cung session cho request dau xong.
- Truy van Qdrant + rerank chay **truoc** khi gui header, nen loi o buoc nay van tra ma HTTP `400/422/500/502` voi body JSON nhu `/ask`. Sau khi da nhan `200`, loi chi bao bang su kien `error`.
- Stream ket thuc ma khong co `[DONE]` (va khong co `error`) = mat ket noi giua chung, FE nen coi la loi.
- Groq 429/timeout truoc token dau tien van duoc thu lai nhu `/ask` (client cho lau hon, chua nhan `delta` nao). Loi sau khi da gui token thi khong thu lai, gui `error`.
- Cau tra loi day du duoc ghi vao cache dia nhu `/ask`; cau hoi lap lai tra ve trong 1 `delta` duy nhat.
- Khoi `<think>...</think>` (neu bat reasoning) duoc loc ngay trong stream.

## Router Gemini va session

**Router.** Mot lan goi Gemini (REST `generateContent`, structured output) phan loai cau hoi, khong co danh sach tu khoa nao: `rag`, `off_topic`, `clarify`, `greeting`, `thanks`, `goodbye`, `capability`, `meta`, `injection`. Chinh sach (theo thu tu): `injection` >= 0.7 -> tu choi (`intent=blocked`, khong luu); `off_topic` >= 0.8 -> `OFF_TOPIC_ANSWER` (khong luu); `clarify` >= 0.7 -> mot cau hoi lai co dinh theo `missing` (`topic` / `audience` / `time`, co luu), khong hoi hai lan lien tiep va bo qua `audience` khi `khoa` da biet; chao hoi / cam on / tam biet / capability / meta >= 0.5 -> cau co dinh; con lai (ke ca duoi nguong) -> RAG. Voi RAG, `standalone_query` (cau tim kiem doc lap, vd "con hoc ky dau tien thi sao?" -> "Sinh vien duoc dang ky toi da bao nhieu tin chi trong hoc ky dau tien?") thay cau hoi cho encode / Qdrant / rerank; prompt tra loi van mang cau hoi goc. Gemini chi nhan cau hoi da chuan hoa, vai luot lich su cuoi, `khoa` / `kho` va co "luot truoc la clarify" (suy ra tu luot da luu, khong tu request); khong nhan doan trich, system prompt, bi mat hay dinh danh nguoi dung. Router loi (timeout, quota, JSON hong, het `ROUTER_RPM`, thieu khoa / model) thi cau hoi di thang vao RAG, request khong bao gio loi vi router.

Luu y rieng tu: goi Gemini free tier cho phep Google dung noi dung de cai thien san pham; goi tra phi thi khong.

**Session.** Moi `session_id` giu lich su ngan han cua cuoc tro chuyen de hieu cau follow up. Server lay `session_id` tu body (hoac tao moi va tra lai trong response / su kien `sources`); FE (`ChatContext.tsx`) da luu va gui lai gia tri nay o cac cau tiep theo. `khoa` va `kho` hop le cua cac request truoc duoc nho trong session va dung lam bo loc khi request sau khong gui; gia tri trong request luon de len gia tri da luu; `reference_date` khong bao gio duoc luu. Cac luot `rag`, `clarify` va small talk duoc luu sau khi tra loi xong; `injection`, `off_topic`, cau bi guard dau ra chan va stream loi khong duoc luu. Het han sau `SESSION_TTL_S` (mac dinh 30 phut tu luot cuoi) hoac khi qua `SESSION_MAX_SESSIONS`. Lich su la state cua mot thread LangGraph luu trong MongoDB (collection `session_checkpoints`, `session_checkpoint_writes`) nen con sau khi restart. Session khong luu vinh vien: het han, bi LRU loai hoac `reset` deu xoa, va chi giu `SESSION_MAX_TURNS` luot gan nhat. Khong mo duoc session store thi request van duoc tra loi, chi khong co lich su.

**Bao mat session.** Neu gateway gui header `X-User-Id` (api-gateway lam viec nay sau khi xac thuc JWT) thi khoa luu tru la `user:session_id`, nen biet UUID cua nguoi khac cung khong doc duoc lich su. Neu khong co header, `session_id` la bi mat mang theo nguoi dung (bearer): ai biet UUID thi doc/ghi duoc session do. Trong `docker-compose.yml`, cong `8001` cua ai-service chi bind `127.0.0.1` tren may host de tranh client ben ngoai tu dat `X-User-Id`.

## Luu tru hoi thoai (MongoDB)

Luon bat (`session_id` la khoa cuoc hoi thoai). Khac session (lich su ngan han cho prompt, het han sau `SESSION_TTL_S`): day la ban ghi lau dai cho nguoi dung xem lai, khong bao gio vao prompt. Moi luot hoi dap da hoan tat duoc them vao cuoc hoi thoai `session_id` (ke ca luot bi chan / lac de, vi nguoi dung da thay chung; stream loi thi khong luu). `reset=true` chi xoa lich su prompt, khong xoa ban luu tru. Loi ghi chi ghi log, khong lam hong cau tra loi.

Khoa luu tru giong session: co header `X-User-Id` thi la `user:session_id` (nguoi khac biet UUID cung khong doc duoc). Khong co header (goi thang, khong qua gateway) thi cuoc hoi thoai chi truy cap duoc bang `session_id` va **khong** liet ke duoc. Qua gateway: `/api/ai/conversations/...`.

| Method | Path | Tra ve |
|---|---|---|
| `GET` | `/conversations?limit=50` | `[{session_id, title, created_at, updated_at}]` cua nguoi dung, moi nhat truoc (`limit` 1-200). Thieu `X-User-Id` -> `401` |
| `GET` | `/conversations/{session_id}` | `{session_id, title, created_at, updated_at, messages: [{role, content, intent?, sources?, ts}]}`; `intent` va `sources` chi co o tin nhan `assistant`. Khong co -> `404` |
| `DELETE` | `/conversations/{session_id}` | Xoa ban luu tru va lich su ngan han cua session. Khong co -> `404` |

Loi chung: `400` `session_id` khong phai UUID, `502` khong truy cap duoc MongoDB. `title` la cau hoi dau tien (toi da 80 ky tu).

## Kho tai lieu (phan quyen doc)

Moi tai lieu thuoc dung mot kho: `hoc_vu`, `nghien_cuu`, `giang_vien_nhan_su`, `nghiep_vu_noi_bo`. Quyen theo vai tro (`READ` hoi dap, `MANAGE` upload / xoa / embed lai / doi kho) nam trong bang `document_store` va `role_store_grant` cua account-service; mac dinh `STUDENT` doc `hoc_vu`, `nghien_cuu`; `LECTURER` them `giang_vien_nhan_su`; `STAFF` them `nghiep_vu_noi_bo`; `ADMIN` doc va quan ly moi kho. api-gateway lay quyen tu auth-service o moi request (khong nam trong JWT, nen thu hoi quyen co hieu luc ngay), xoa header `X-User-*` client gui len va dat `X-User-Stores`, `X-User-Cohort` kem chu ky HMAC.

ai-service chi tin cac header nay khi chu ky dung. Pham vi moi cau hoi (chat, stream, thoai) = kho duoc doc ∩ `kho` client gui; goi khong co danh tinh thi khong doc duoc tai lieu nao. `khoa` lay tu ho so, chi dung gia tri client gui khi ho so khong co. Bo loc kho (`MatchAny`) nam trong tung nhanh `Prefetch`; payload index `kho` bat `is_tenant`.

Doi kho: file-service goi `PUT /embed/{document_id}/kho` (chi `X-Internal-Token`, body `{"kho": "hoc_vu"}`, chi sua payload, khong embed lai). Sau moi lan embed va khi nhan message `PRUNE`, ai-service doc lai kho tu file-service de sua payload lech.

Gioi han: lich su ngan han cua phien (toi da `SESSION_TTL_S`) va cuoc hoi thoai da luu van chua cau tra loi nhan duoc truoc khi bi thu quyen.

## Embed / Index (Noi bo & Quan tri)

Qua `api-gateway`: `/api/ai/embed` va `/api/ai/embed/{document_id}` (yeu cau JWT role `ADMIN`). ai-service tu kiem tra: `/embed`, `DELETE /embed/{document_id}`, `/reindex` can danh tinh `ADMIN` co chu ky hoac `X-Internal-Token`, khong thi `401`.

### POST /embed

Chunk van ban theo Chuong/Dieu/khoan -> encode `dense` + `bm25` -> xoa vector cu cua `document_id` (idempotent) -> upsert vao Qdrant.

- **Request body**: `{ "document_id": int, "text": string, "source": string, "kho"?: string, "hieu_luc_tu"?: string, "hieu_luc_den"?: string }`
- **Response `200`**: `{ "document_id": int, "paragraphs": int, "upserted": int, "message": string }`

### DELETE /embed/{document_id}

Xoa toan bo vector co `document_id` tuong ung khoi Qdrant (khi xoa hoac thu hoi tai lieu). Tra `200` voi `{ "document_id": int, "message": string }` hoac `500` neu Qdrant loi.

### POST /reindex

Chi noi bo (gateway khong dinh tuyen duong nay). Tao collection moi `quy_dinh_hybrid_v4_<thoi diem>`, embed lai tung doan tu `text` trong payload (giu nguyen id va payload), kiem so diem hai collection bang nhau roi tro alias `quy_dinh` sang collection moi trong mot yeu cau. Truy van doc alias nen luon thay tron collection cu hoac tron collection moi; `/embed`, `DELETE /embed` va prune cho den khi xong. Loi giua chung hoac lech so diem thi xoa collection moi, collection cu van phuc vu. Collection cu duoc giu de quay lai. Tra `200` voi `{ "old": string, "new": string, "points": int }` hoac `500`.

## Voice & Call

Qua `api-gateway`: `/api/ai/stt`, `/api/ai/tts`, `/api/ai/ask/voice/stream`, `/api/ai/call/greeting`, `/api/ai/call/turn`. Tat ca endpoint nhan audio kiem tra dung luong (`<= MAX_AUDIO_BYTES`, loi -> `413`), Magic Bytes dinh dang hop le (loi -> `415`) va loc khoang lang VAD truoc khi goi STT (`elevenlabs` Scribe v2 hoac `groq` Whisper + sua loi dong am hoc vu HSU).

### POST /stt

- **Request**: `multipart/form-data` voi field `file` (audio upload).
- **Response `200`**: `{ "is_speech": bool, "text": string }`.

### POST /tts

- **Request body** (`application/json`): `{ "text": string (1..4000 ky tu), "voice"?: string (mac dinh TTS_VOICE) }`.
- **Response**: `200` stream `audio/mpeg` (MP3), `204 No Content` neu sau chuan hoa khong con ky tu doc duoc hoac khong co byte audio nao, `400` neu `text` rong.

### POST /ask/voice/stream

Upload audio (`multipart/form-data`: `file` + cac Form field tuy chon `top_k`, `kho`, `reference_date`, `khoa`, `loai_van_ban`, `session_id`) -> STT -> Router + Session -> RAG -> SSE stream (`event: transcription` -> `sources` -> `delta`... -> `[DONE]`). Khong nhan dien duoc tieng noi -> `400`.

### POST /call/greeting

- **Request**: `multipart/form-data` tuy chon `session_id` (UUID; bo trong thi server tao moi).
- **Response `200`**: stream `audio/mpeg` cau chao `CALL_GREETING_TEXT` kem header `X-Call-Action: listen` va `X-Session-Id` (`api-gateway` expose ca 2 header nay trong `CorsConfig`).

### POST /call/turn

Xu ly tron goi mot luot dam thoai trong che do Call: nhan `multipart/form-data` (`file` + tuy chon `top_k`, `kho`, `reference_date`, `khoa`, `loai_van_ban`, `session_id`) -> STT -> neu im lang/tap am tra `204 No Content` voi header `X-Call-Action: listen` (va `X-Session-Id` neu hop le). Neu co tieng noi -> chay song song `encode_texts` voi `_plan` (Router Gemini); neu la RAG se dung **Voice RAG Fast-Path** (`_find_hits_voice`: `dense` `VOICE_TOP_K`=4 + nguong `VOICE_DENSE_MIN_SCORE`=0.55, khong rerank/query rewrite, `VOICE_MAX_TOKENS`=320) -> cat cau theo thoi gian thuc va stream `audio/mpeg` voi header `X-Call-Action` (`listen` hoac `hangup` khi intent la `goodbye`) va `X-Session-Id`. Luu luot vao session (khong ghi archive MongoDB).

## Vi du goi tu FE

```js
async function askQuestion(question) {
  const res = await fetch("http://localhost:8000/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail || "Loi khong xac dinh");
  }
  return res.json(); // { answer, in_scope, sources }
}
```

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "Hoc bong Tinh hoa HSU giam bao nhieu hoc phi?"}'
```

Stream (FE day du: `ui-graduation-thesis/src/services/conversationService.ts`, ham `askQuestionStream`):

```js
async function askQuestionStream(question, { onSources, onDelta }) {
  const res = await fetch("http://localhost:8000/ask/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok) throw new Error((await res.json()).detail || "Loi khong xac dinh");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) throw new Error("Mat ket noi truoc khi tra loi xong");
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop();
    for (const block of blocks) {
      const data = block.replace(/^data: /, "");
      if (data === "[DONE]") return;
      const ev = JSON.parse(data);
      if (ev.event === "sources") onSources(ev.sources, ev.in_scope);
      else if (ev.event === "delta") onDelta(ev.text);
      else if (ev.event === "error") throw new Error(ev.detail);
    }
  }
}
```

```bash
curl -N -X POST http://localhost:8000/ask/stream \
  -H "Content-Type: application/json" \
  -d '{"question": "Hoc bong Tinh hoa HSU giam bao nhieu hoc phi?"}'
```

## Ghi chu

- Model embedding (~1.1GB VRAM, fp16) va reranker (~0.6GB) nap ngay khi server khoi dong (~15s tren RTX 3050; lan dau con tai model tu Hugging Face) roi nam trong bo nho cho cac request sau. Reranker cung duoc nap ngay khi khoi dong.
- Windows: goi `http://localhost:8000` tu Python/curl co the cham them ~2s moi ket noi (thu IPv6 `::1` truoc, uvicorn chi nghe IPv4). Dung `http://127.0.0.1:8000` de tranh. Reranker (fp16) dinh ~0.83GB khi cham 40 doan dai x 512 token, batch 16 (do 2026-11-11 tren RTX 3050 4GB), cong ~1.1GB cua model embedding; sat gioi han thi dat `RERANK_DEVICE=cpu` hoac `RERANK_CPU_ON_OOM=1`.
- `Horizon-Labs/multilingual-reranker-base` (giay phep Apache-2.0) la model ModernBERT chuan (`ModernBertForSequenceClassification`, 1 nhan, 308M, mmBERT-base chung cat tu Qwen3-Reranker-4B, da ngon ngu gom tieng Viet) nen nap bang `sentence_transformers.CrossEncoder`, khong can `trust_remote_code` va khong chay code tai ve luc chay. Model huan luyen o 384 token/cap (`RERANK_MAX_LENGTH` dang la 512 nhu model card).
- Groq bi gioi han client-side 30 RPM / 8K TPM, nen request co the cho; cau hoi lap lai tra ngay tu cache dia.
- CORS khong bat tai `ai-service` (tranh trung lap header `Access-Control-Allow-Origin`): toan bo CORS do `api-gateway` (`CorsConfig.java`) kiem soat theo origin whitelist va expose `X-Session-Id`, `X-Call-Action`.
- Chay test trong `ai-service`: `.venv/bin/pytest -m "not integration and not live" -q` (unit test offline); bo `-m ...` neu co Qdrant va model that, hoac `-m live` de chay test goi Gemini that.
