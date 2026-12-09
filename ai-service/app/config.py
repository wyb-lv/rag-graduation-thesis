"""Cau hinh tap trung cho pipeline RAG hybrid (BGE-M3 dense + BM25 -> Qdrant RRF -> reranker -> Groq Qwen).

Bon bien doc tu moi truong (file .env, `environment` cua docker-compose, ENV cua Dockerfile):
GROQ_API_KEY, GROQ_QWEN_MODEL, QDRANT_URL, GROQ_CACHE_DIR; cong them cac bien ROUTER_* / SESSION_* / GEMINI_API_KEY / MONGODB_*
o cuoi file (router LLM, session va luu tru hoi thoai; khong co cong tac bat / tat nao, tat ca luon chay). Moi gia tri khac la hang so, sua truc tiep o day
(container phai build lai: `docker-compose up -d --build ai-service`).
"""
import os

from dotenv import load_dotenv

from . import texts

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)


def _env(name, default, cast=str):
    raw = os.environ.get(name, "").strip()
    return cast(raw) if raw else default


# ---- Model (tai mot lan moi tien trinh, xem encoders.py) ----
EMBED_MODEL = "BAAI/bge-m3"  # da ngon ngu (1024 chieu, MIT); khong can tien to cau hoi/doan
# Ghim revision: vector trong Qdrant phai cung model voi luc truy van, ban moi cua repo se lam lech khong gian vector.
EMBED_REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
# Reranker CrossEncoder (sentence-transformers): mmBERT-base (ModernBERT, 308M) chung cat tu Qwen3-Reranker-4B, da ngon ngu
# (co tieng Viet), giay phep Apache-2.0. Huan luyen o 384 token/cap, model card van dung max_length 512.
RERANK_MODEL = "Horizon-Labs/multilingual-reranker-base"
# Weights/config/tokenizer lay dung revision nay (de trong = ban moi nhat cua nhanh main; repo nay con dang duoc cap nhat).
RERANK_REVISION = "7330f6d0b3f560af0c2b9a63820ea299a45fd91b"
RERANK_DTYPE = "float16"  # tren CPU luon dung float32
USE_FP16 = True  # model embedding (tren GPU)
# Thiet bi: "cuda:0", "cpu"... None = tu chon (cuda:0 neu co GPU, khong thi cpu).
EMBED_DEVICE = None
# Dat RERANK_DEVICE = "cpu" de chay reranker bang CPU, nhuong ~1.1GB VRAM cho model embedding (RTX 3050 4GB).
RERANK_DEVICE = None
# Khi CUDA OOM ngay ca khi chi cham 1 doan/lan: chuyen reranker sang CPU thay vi bao loi.
RERANK_CPU_ON_OOM = False
EMBED_BATCH_SIZE = 16
EMBED_MAX_LENGTH = 768  # chunk dai nhat ~720 token voi OCR hien tai (BGE-M3 toi da 8192); 512 cu chi cat ~1% chunk (12/1205)
# So cap (cau hoi, doan) cham trong mot luot chay model; khi OOM thi chia doi. Moi cap cham doc lap nen batch khong doi diem.
RERANK_BATCH_SIZE = 16
RERANK_MAX_LENGTH = 512  # token toi da cua ca cap (cau hoi + doan), phan thua bi cat; de vua VRAM 4GB

# Model luon duoc nap + chay thu 1 lan ngay khi server khoi dong (thread nen), de cau hoi dau tien khong phai cho ~16s.
# request /ask den luc dang warm-up doi toi da chung nay roi moi chay tiep (warm-up ket thuc som hon thi di ngay). Phai du cho lan tai model dau tien
# (~3GB) + khoi tao CUDA + bien dich triton: het gio som thi router / viet lai chay giua luc tai, timeout, con retrieve van phai doi model nap xong.
WARMUP_WAIT_S = _env("WARMUP_WAIT_S", 900.0, float)

# ---- Qdrant ----
QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333")
# dense (EMBED_MODEL) + bm25. Moi truy van va moi lan ghi di qua ALIAS nay; collection that dung sau no duoc doi nguyen tu bang
# embed_service.reindex (POST /reindex): dung lai chi muc vao collection moi roi tro alias, nen khong co luc nao thieu hay tron du lieu.
# Doi EMBED_MODEL (v4 = BGE-M3; v3 = Vietnamese_Embedding_v2) van phai reindex: vector hai model cung 1024 chieu, tron chung se xep hang sai.
QDRANT_COLLECTION = "quy_dinh"
# Collection that dau tien: tao o lan embed dau, hoac co san tu truoc khi co alias (qdrant_setup.ensure_alias gan alias vao do).
QDRANT_INITIAL_COLLECTION = "quy_dinh_hybrid_v4"
# Collection dense-only cu: app khong con doc hay ghi; chi tests/test_qdrant_hybrid.py kiem tra no khong bi dong toi.
QDRANT_LEGACY_COLLECTION = "paragraphs"
DENSE_VECTOR_NAME = "dense"
BM25_VECTOR_NAME = "bm25"
EMBED_DIM = 1024
# Cau hinh HNSW cua collection moi (qdrant_setup.create_collection), da benchmark truoc day.
HNSW_M = 32
HNSW_EF_CONSTRUCT = 200
HNSW_EF = 64  # efSearch: lon hon -> recall cao hon, cham hon. Chi co tac dung khi Qdrant duyet do thi (segment lon hon full_scan_threshold)
# Mac dinh Qdrant chi dung do thi HNSW khi segment >= 20000 KB, nho hon thi quet tuan tu.
# Ha nguong xuong de tap nho nay van duoc dung do thi HNSW that.
INDEXING_THRESHOLD = 1
UPSERT_BATCH_SIZE = 64

# Ten field payload dung cho index va filter. Doi o day neu payload dung ten khac.
FIELD_KHO = "kho"
FIELD_DOI_TUONG = "doi_tuong"
FIELD_HIEU_LUC_TU = "hieu_luc_tu"
FIELD_HIEU_LUC_DEN = "hieu_luc_den"
# Khoa ap dung cua van ban (so nguyen, de trong = ap dung moi khoa); loc theo khoa cua sinh vien.
FIELD_KHOA_TU = "khoa_tu"
FIELD_KHOA_DEN = "khoa_den"
# Loai van ban (quy_che, thong_bao, ...) do chunker.infer_metadata ghi san; loc theo truong nay qua `loai_van_ban` cua request.
FIELD_LOAI_VAN_BAN = "loai_van_ban"

# ---- Pipeline ----
TOP_K_RETRIEVAL = 10  # so ung vien moi nhanh va dua vao reranker; hybrid K=10 khong kem K=20, rerank nhanh gan gap doi
TOP_K_RERANK = 5  # so doan dua vao ngu canh LLM

# Ten nhanh -> ten vector trong collection Qdrant
HYBRID_LEG_VECTORS = {"dense": DENSE_VECTOR_NAME, "bm25": BM25_VECTOR_NAME}

# Cac nhanh cua pipeline hybrid (luon roi rerank bang CrossEncoder): moi nhanh cua moi cau (cau goc va cau viet lai) la mot danh sach,
# tat ca duoc hop nhat bang MOT lan RRF phia Qdrant (gop trung theo id).
HYBRID_LEGS = ("dense", "bm25")

# ---- BM25 (nhanh lexical, xem bm25.py). Doi tokenizer/K1/B/AVG_LEN thi phai nap lai (reindex) bm25 cua collection ----
BM25_TOKENIZERS = ("syllable", "syllable_bigram")
BM25_TOKENIZER = "syllable_bigram"
BM25_K1 = 1.2
BM25_B = 0.75
# So token BM25 trung binh moi chunk, do tren kho that (1319 chunk / 78 van ban, 2026-11-07). Trong so cua chunk luu o Qdrant da gom
# do dai chunk / gia tri nay, nen doi o day thi phai embed lai tai lieu (gia tri moi = trung binh len(bm25.bm25_tokens(text)) tren cac chunk dang luu).
BM25_AVG_LEN = 370.13

# Diem rerank (sigmoid cua CrossEncoder, 0..1) toi thieu de doan van duoc coi la lien quan. Dat 0 de tat.
# Do lai 2026-11-11 voi multilingual-reranker-base tren kho 1319 chunk (27 cau trong pham vi, 10 cau lac de): hai nhom tach duoc.
# Doan tot nhat cua cau trong pham vi >= 0.327 (cau ngan "Hoc phi bao nhieu?" ~0.94); cau lac de cao nhat 0.296 ("Luong giang vien
# truong Hoa Sen", gan chu de), con lai <= 0.142. Nguong 0.2 giu 27/27 cau dung va chan 9/10 cau lac de; 0.3 chan du 10/10 nhung chi
# cach diem thap nhat cua cau dung 0.03 tren mot bo cau hoi nho. Tra "khong co thong tin" cho cau dung te hon de lot mot cau lac de
# (router phia truoc va prompt tra loi van tu choi duoc). Doi model/corpus thi do lai (scripts/calibrate_rerank.py).
# 2026-11-12: find_hits cham CA HAI cau (goc + viet lai), diem trung binh. Do lai 46 cau voi cau viet lai that: 27/27 trong pham vi, 9/10 lac de
# (nhu cu), nhom tach tot hon (trong pham vi thap nhat 0.394, lac de cao nhat 0.334; chi cham cau goc: 0.327 / 0.283), nen giu 0.2.
RERANK_MIN_SCORE = 0.2

# ---- Guard (guard.py): quet doan trich, prompt co rao + canary, guard dau ra; cau tra loi co dinh (small_talk.py) cho router ----
GUARD_MAX_QUESTION_CHARS = 1000
# "" = guard.harden_prompt() suy ra tu noi dung system prompt (on dinh moi lan trien khai, khong ngau nhien theo
# tien trinh, nen cache dia cua Groq van trung). Dat tay neu muon doi canary ma khong sua prompt.
GUARD_CANARY = ""

# Cau tra loi co dinh (app/texts/answers.json; {ABOUT} duoc thay bang mo ta tro ly). Giong giong dieu cua SYSTEM_PROMPT; khong nhac ten model / nha cung cap.
_ANSWERS = texts.read_json("answers.json")


def _answer(key):
    return _ANSWERS[key].replace("{ABOUT}", _ANSWERS["ABOUT"])


NO_RESULT_ANSWER = _answer("NO_RESULT_ANSWER")
GUARD_REFUSAL_ANSWER = _answer("GUARD_REFUSAL_ANSWER")
GUARD_REPLY_GREETING = _answer("GUARD_REPLY_GREETING")
GUARD_REPLY_CAPABILITY = _answer("GUARD_REPLY_CAPABILITY")
GUARD_REPLY_META = _answer("GUARD_REPLY_META")
GUARD_REPLY_THANKS = _answer("GUARD_REPLY_THANKS")
GUARD_REPLY_GOODBYE = _answer("GUARD_REPLY_GOODBYE")
OFF_TOPIC_ANSWER = _answer("OFF_TOPIC_ANSWER")
CLARIFY_ANSWER_TOPIC = _answer("CLARIFY_ANSWER_TOPIC")
CLARIFY_ANSWER_AUDIENCE = _answer("CLARIFY_ANSWER_AUDIENCE")
CLARIFY_ANSWER_TIME = _answer("CLARIFY_ANSWER_TIME")

# ---- Router LLM (router_llm.py): Gemini (REST generateContent) tu suy luan chao hoi / tan cong / ngoai pham vi / hoi lai / RAG, khong con
# luat tu khoa nao. Luon bat; loi (timeout, quota, thieu GEMINI_API_KEY / GEMINI_MODEL) thi cau hoi di thang vao RAG ----
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")  # gui o header x-goog-api-key; khong bao gio log
# Id model Gemini, vi du gemini-3.5-flash-lite (ban stable, nhanh nhat cua 3.5; khong dung ban *-preview).
# Tien to `gemini/` kieu cu (thoi LiteLLM) van duoc chap nhan va bi bo.
ROUTER_MODEL = (os.environ.get("GEMINI_MODEL") or "").removeprefix("gemini/")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"  # {} = ROUTER_MODEL
# Do 2026-10 voi gemini-3.5-flash-lite: p50 ~2.4s, p95 ~8.8s moi lan goi, nen 10s. Xau nhat truoc khi roi vao RAG: (1 + ROUTER_MAX_RETRIES) x nay.
ROUTER_TIMEOUT_S = _env("ROUTER_TIMEOUT_S", 10.0, float)
ROUTER_MAX_RETRIES = _env("ROUTER_MAX_RETRIES", 1, int)
# Gioi han cua tien trinh nay (khong phai cua Google). 15 RPM la con so cu LiteLLM ghi cho gemini-3.5-flash-lite; Google khong cong bo
# free tier tren trang rate-limits ("xem trong AI Studio"), nen doi theo gia tri hien trong AI Studio cua project.
ROUTER_RPM = _env("ROUTER_RPM", 15, int)
ROUTER_MIN_CONFIDENCE = _env("ROUTER_MIN_CONFIDENCE", 0.5, float)  # y dinh co dinh duoi muc nay -> rag
ROUTER_BLOCK_CONFIDENCE = _env("ROUTER_BLOCK_CONFIDENCE", 0.7, float)  # injection tu muc nay tro len -> tu choi
ROUTER_OFFTOPIC_CONFIDENCE = _env("ROUTER_OFFTOPIC_CONFIDENCE", 0.8, float)
ROUTER_CLARIFY_CONFIDENCE = _env("ROUTER_CLARIFY_CONFIDENCE", 0.7, float)
ROUTER_HISTORY_TURNS = _env("ROUTER_HISTORY_TURNS", 3, int)
ROUTER_MAX_TOKENS = 512  # JSON that ~100 token; 512 chua cho token "suy nghi" (tinh vao max_output_tokens)
# Do 2026-10 voi gemini-3.5-flash-lite + structured output: "none" (= thinkingLevel minimal) lam standalone_query lap vo han tai
# ~500 token, 7/8 lan JSON bi cat, ~5s; "low" cho JSON hop le ~100 token, ~2s. Chi ha xuong "none" khi doi model va do lai.
ROUTER_REASONING_EFFORT = _env("ROUTER_REASONING_EFFORT", "low")
ROUTER_QUERY_MAX_CHARS = 300  # standalone_query dai hon bi cat
# Moi tin nhan lich su gui cho router bi cat con ngan nay. 1500: du thay cac muc 1, 2, 3... cua mot cau tra loi dai, de cau hoi kieu
# "giai thich ro dieu 2" tro duoc vao muc cua cau tra loi truoc (300 chi thay duoc muc 1 nen router hieu thanh Dieu 2 cua van ban)
ROUTER_HISTORY_MSG_CHARS = 1500
ROUTER_CACHE_SIZE = 512
ROUTER_CACHE_TTL_S = 3600

# ---- Session (session.py): lich su hoi thoai ngan han theo session_id (LlamaIndex Memory). Luon bat ----
SESSION_STORE = _env("SESSION_STORE", "memory")  # memory: SQLite trong RAM, mat khi restart | sqlite: file, can volume
SESSION_DB_URI = _env("SESSION_DB_URI", "")  # vd sqlite+aiosqlite:////data/sessions/sessions.db (chi khi SESSION_STORE=sqlite)
SESSION_TTL_S = _env("SESSION_TTL_S", 1800, int)
SESSION_MAX_SESSIONS = _env("SESSION_MAX_SESSIONS", 200, int)
SESSION_MAX_TURNS = _env("SESSION_MAX_TURNS", 6, int)
SESSION_MAX_HISTORY_TOKENS = _env("SESSION_MAX_HISTORY_TOKENS", 1500, int)  # van nho vi Groq chi co ~8K TPM; 1500 chua du mot cau tra loi dai + cau hoi
SESSION_CHARS_PER_TOKEN = 2.0  # dem token bao thu cho tieng Viet (co dau): it ky tu / token hon uoc luong 2.5 cua Groq
SESSION_MESSAGE_MAX_CHARS = 1500  # moi tin nhan lich su dua vao prompt bi cat con ngan nay (cau tra loi dai khong chiem het ngan sach; xem ROUTER_HISTORY_MSG_CHARS)
SESSION_USER_HEADER = "X-User-Id"  # gateway gan sau khi xac thuc JWT (JwtAuthFilter); co header nay thi khoa session = user:session

# ---- Conversations (conversations.py): luu tru lau dai moi cuoc hoi thoai trong MongoDB (khac session: lich su ngan han cho prompt, het
# han sau SESSION_TTL_S). Luon bat (session_id la khoa cua cuoc hoi thoai) ----
MONGODB_URI = _env("MONGODB_URI", "mongodb://localhost:27017")  # vd mongodb://user:pass@mongodb:27017/?authSource=admin
MONGODB_DB = _env("MONGODB_DB", "hsu_chatbot")
MONGODB_TIMEOUT_MS = _env("MONGODB_TIMEOUT_MS", 2000, int)  # Mongo chet thi moi luot hoi dap cham them toi chung nay
CONVERSATIONS_LIST_MAX = 200
CONVERSATION_TITLE_CHARS = 80  # tieu de = cau hoi dau tien, bi cat

if SESSION_STORE not in ("memory", "sqlite"):
    raise ValueError(f"SESSION_STORE phai la 'memory' hoac 'sqlite', nhan duoc '{SESSION_STORE}'")
if SESSION_STORE == "sqlite" and not SESSION_DB_URI.startswith("sqlite+aiosqlite:"):
    raise ValueError("SESSION_STORE=sqlite can SESSION_DB_URI dang sqlite+aiosqlite:///duong/dan/sessions.db")

# ---- Groq ----
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
# Bat buoc: ID model Qwen tren Groq, vi du qwen/qwen3.8-27b (doc console.groq.com/docs/models).
GROQ_QWEN_MODEL = os.environ.get("GROQ_QWEN_MODEL")
# "none" tat reasoning (Qwen tren Groq ho tro none/default/low/medium/high). "" = khong gui tham so.
GROQ_REASONING_EFFORT = "none"
GROQ_MAX_TOKENS = 1024
GROQ_TEMPERATURE = 0.0
GROQ_TIMEOUT = 60.0
# Mang cua container hay roi goi SYN toi api.groq.com (do 2026-11: 17/45 lan ket noi cham 1-16 s theo chuoi truyen lai 1/3/7/15 s, Google thi khong).
# Ket noi TCP/TLS toi Groq bi cat o GROQ_CONNECT_TIMEOUT (moi dia chi IP) roi tu ket noi lai toi GROQ_CONNECT_RETRIES lan; chi tac dong luc
# DANG thiet lap ket noi, request da gui khong bao gio bi gui lai. Truoc day timeout 60 s ap dung ca cho buoc ket noi.
GROQ_CONNECT_TIMEOUT = 2.0
GROQ_CONNECT_RETRIES = 3
# Giu ket noi toi Groq song lau (httpx mac dinh dong sau 5 s roi) de cac cau hoi lien tiep dung lai ket noi thay vi bat tay lai qua duong dang roi goi.
# Do trong container, 25 lan viet lai cach nhau 6 s: loi 2 -> 0, trung vi 1,70 s -> 0,58 s, so lan > 1,5 s 15 -> 3.
GROQ_KEEPALIVE_S = 120.0
GROQ_RPM = 30
GROQ_TPM = 8000
# Uoc luong so token tu so ky tu de giu cho truoc khi goi; sau khi co usage that thi thay bang so that.
GROQ_CHARS_PER_TOKEN = 2.5
GROQ_MAX_RETRIES = 5
GROQ_BACKOFF_BASE = 2.0  # giay; nhan doi moi lan thu lai
GROQ_BACKOFF_MAX = 60.0
GROQ_CACHE_DIR = os.environ.get("GROQ_CACHE_DIR", os.path.join(BASE_DIR, ".groq_cache"))

# ---- Voice (speech/stt.py & speech/tts.py) ----
STT_PROVIDER = _env("STT_PROVIDER", "elevenlabs").lower()  # elevenlabs | groq
STT_MODEL = _env("STT_MODEL", _env("GROQ_STT_MODEL", "whisper-large-v3"))
STT_LANGUAGE = _env("STT_LANGUAGE", "vi")
STT_VAD_ENERGY_THRESHOLD_DB = _env("STT_VAD_ENERGY_THRESHOLD_DB", -38.0, float)

TTS_PROVIDER = _env("TTS_PROVIDER", "elevenlabs").lower()  # elevenlabs | google | edge
TTS_VOICE = _env("TTS_VOICE", "vi-VN-HoaiMyNeural")
TTS_RATE = _env("TTS_RATE", "+0%")
EDGE_TTS_ENABLED = _env("EDGE_TTS_ENABLED", False, lambda raw: raw.lower() in ("1", "true", "yes", "on"))

ELEVENLABS_API_KEY = _env("ELEVENLABS_API_KEY", "")
ELEVENLABS_STT_MODEL = _env("ELEVENLABS_STT_MODEL", "scribe_v2")
ELEVENLABS_TTS_MODEL = _env("ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5")
ELEVENLABS_VOICE_ID = _env("ELEVENLABS_VOICE_ID", "pNInz6obpgDQGcFmaJgB")

# Voice call RAG fast-path (chi ap dung cho /call/turn, khong anh huong /ask va /ask/stream)
VOICE_TOP_K = _env("VOICE_TOP_K", 4, int)
VOICE_DENSE_MIN_SCORE = _env("VOICE_DENSE_MIN_SCORE", 0.55, float)
VOICE_MAX_TOKENS = _env("VOICE_MAX_TOKENS", 320, int)

# Giới hạn dung lượng file âm thanh tối đa (5MB ~ 2.5 phút WAV 16kHz) để chống tràn RAM/OOM
MAX_AUDIO_BYTES = _env("MAX_AUDIO_BYTES", 5 * 1024 * 1024, int)

# ---- Viet lai cau truy van (rag/query_rewrite.py): Qwen viet lai cau tim kiem, tim dense + bm25 cho CA HAI cau roi RRF mot lan tren
# moi danh sach truoc khi rerank. Them mot lan goi Groq cho moi cau hoi RAG (chia doi ngan sach GROQ_RPM).
# Luon bat ----
QUERY_REWRITE_MAX_CHARS = 300  # cau viet lai dai hon bi cat
QUERY_REWRITE_TIMEOUT_S = _env("QUERY_REWRITE_TIMEOUT_S", 6.0, float)  # cau hoi cho buoc viet lai TOI DA chung nay (ket noi + cho gioi han toc do + thu lai), cung la timeout moi request Groq cua no. Do thuc te trung vi 0,6 s, p90 2,6 s

# ---- OCR (app/ocr): consumer file-service.ocr.jobs. PDF co chu hien thi va DOCX doc thang (khong the sai chinh ta); chi trang scan / anh moi qua PaddleOCR-VL-1.6 ----
# Pipeline `paddleocr[doc-parser]` (PP-DocLayoutV3 + VLM 0.9B) chay o container chinh thuc `paddleocr-vl-api` (docker-compose.yml)
OCR_VL_URL = os.environ.get("OCR_VL_URL", "http://localhost:8089").rstrip("/")
# Token chung voi file-service cho /internal/** (header X-Internal-Token): ai-service bao ket qua OCR bang no. Khong bao gio log.
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")
# Khoa HMAC kiem chu ky danh tinh (X-User-Sig) do api-gateway ky, trung voi gateway / account-service / file-service. Khong bao gio log.
# Chua dat thi yeu cau mang header X-User-* bi tu choi (yeu cau khong mang danh tinh van chay nhu khach).
IDENTITY_SIGNING_KEY = os.environ.get("IDENTITY_SIGNING_KEY", "")
OCR_VL_TIMEOUT_S = _env("OCR_VL_TIMEOUT_S", 1800.0, float)  # toi da cho MOT lo trang; service doc cham theo so trang va GPU
OCR_PAGES_PER_REQUEST = _env("OCR_PAGES_PER_REQUEST", 8, int)  # so trang scan gui trong mot request (giu request / thoi gian cho vua phai)
OCR_SCAN_IMAGE_COVER = _env("OCR_SCAN_IMAGE_COVER", 0.5, float)  # trang co anh phu tu ti le nay tro len coi la scan, bo qua lop chu
# Nhan khoi layout khong dua vao Markdown (so trang, dau / chan trang lap lai o moi trang); mac dinh cua PaddleOCR-VL bo them `footnote`
# `number` KHONG nam trong danh sach nay: layout gan nhan do cho ca gia tri that ("Tong so tin chi tich luy: 120"), loc theo nhan la mat so.
# paddle_vl chi bo so trang that: khoi `number` nam trong OCR_PAGE_NUMBER_MARGIN (ti le chieu cao) o dau / cuoi trang va khong chung hang voi khoi nao khac.
OCR_IGNORE_LABELS = _env("OCR_IGNORE_LABELS", ["header", "header_image", "footer", "footer_image", "aside_text"],
                          lambda raw: [x.strip() for x in raw.split(",") if x.strip()])
OCR_PAGE_NUMBER_MARGIN = _env("OCR_PAGE_NUMBER_MARGIN", 0.1, float)

CALL_GREETING_TEXT = _env(
    "CALL_GREETING_TEXT",
    "Xin chào! Mình là trợ lý học vụ Đại học Hoa Sen. Bạn có câu hỏi nào cần giải đáp không?",
)
