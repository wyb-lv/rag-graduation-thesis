"""Session: lich su hoi thoai ngan han theo session_id, de cau follow up ("con hoc ky dau tien thi sao?") duoc hieu.

Moi session la mot thread cua LangGraph, checkpointer la MongoDB (thread_id = khoa session) nen con nguyen sau khi restart;
index TTL cua MongoDB tu xoa sau SESSION_TTL_S ke tu luot luu cuoi. Server khong bao gio nhan lich su tu client: chi luot da
hoan tat (cau hoi chuan hoa + cau tra loi cuoi sau guard dau ra) do chinh server ghi, kem `intent`, khoa / kho va thoi diem
(nho vay "luot truoc la clarify" va khoa / kho con nguyen sau khi doc lai).
Moi session co mot asyncio.Lock: request thu hai cung session cho request dau xong (ca khi stream) roi moi doc lich su.
"""
import asyncio
import hashlib
import logging
import math
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Annotated, TypedDict

from . import config as cfg

log = logging.getLogger("uvicorn.error")

_FACTS = ("khoa", "kho")
_CHECKPOINTS, _WRITES = "session_checkpoints", "session_checkpoint_writes"  # collection trong MONGODB_DB


def parse_id(raw):
    """session_id dang UUID chuan (co gach noi) -> chuoi chu thuong; khong phai UUID -> None."""
    try:
        text = str(uuid.UUID(raw))
    except (ValueError, TypeError, AttributeError):
        return None
    return text if text == raw.lower() else None


def key_for(session_id, user_id=None):
    """Khoa luu tru. Co danh tinh tin cay tu gateway (X-User-Id) thi gan vao khoa: biet UUID cua nguoi khac cung khong doc duoc."""
    return f"{user_id[:64]}:{session_id}" if user_id else session_id


def digest(key):
    """Dau van tay 8 ky tu de log (khong log session_id / user_id that)."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def _tokens(text):
    return math.ceil(len(text) / cfg.SESSION_CHARS_PER_TOKEN)


def _cut(text, limit):
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _window(messages):
    """[(role, text)] cho prompt: toi da SESSION_MAX_TURNS luot VA SESSION_MAX_HISTORY_TOKENS token (cai nao nho hon), moi tin bi cat.
    Chi lay role + noi dung nen metadata (ts, intent, khoa / kho) khong bao gio vao prompt."""
    cap = min(cfg.SESSION_MESSAGE_MAX_CHARS, int(cfg.SESSION_MAX_HISTORY_TOKENS * cfg.SESSION_CHARS_PER_TOKEN / 2))
    items = [(m["role"], _cut(m["content"] or "", cap)) for m in messages if m["role"] in ("user", "assistant")]
    items = items[-2 * cfg.SESSION_MAX_TURNS:]
    if items and items[0][0] == "assistant":
        items.pop(0)
    while items and sum(_tokens(text) + 4 for _, text in items) > cfg.SESSION_MAX_HISTORY_TOKENS:
        items = items[2:]  # bo ca mot luot (hoi + tra loi) cu nhat
    return items


def _expired(message):
    ts = message.get("ts")
    return ts is not None and time.time() - ts > cfg.SESSION_TTL_S


def _last(messages, role):
    return next((m for m in reversed(messages) if m["role"] == role), None)


def _append(old, new):
    """Reducer cua state: chi giu SESSION_MAX_TURNS luot cuoi, checkpoint khong phinh theo do dai cuoc tro chuyen."""
    return (old + new)[-2 * cfg.SESSION_MAX_TURNS:]


class _State(TypedDict):
    messages: Annotated[list, _append]


def _config(key):
    return {"configurable": {"thread_id": key}}


def _mongo_saver():
    """MongoDBSaver tren cung MongoDB voi conversations.py (client dong bo rieng: saver khong nhan AsyncMongoClient)."""
    from langgraph.checkpoint.mongodb import MongoDBSaver
    from pymongo import MongoClient

    client = MongoClient(cfg.MONGODB_URI, serverSelectionTimeoutMS=cfg.MONGODB_TIMEOUT_MS)
    try:
        for name in (_CHECKPOINTS, _WRITES):  # doi SESSION_TTL_S: MongoDB khong cho tao lai index TTL voi gia tri khac
            collection = client[cfg.MONGODB_DB][name]
            index = collection.index_information().get("created_at_1")
            if index and index.get("expireAfterSeconds") != cfg.SESSION_TTL_S:
                collection.drop_index("created_at_1")
        return MongoDBSaver(client, cfg.MONGODB_DB, _CHECKPOINTS, _WRITES, ttl=cfg.SESSION_TTL_S)
    except Exception:
        client.close()
        raise


@dataclass
class _Entry:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    used: float = 0.0
    users: int = 0  # request dang giu hoac cho lock: entry nay khong bi don


class Session:
    """Mot session dang mo cua mot request; giu lock cho den khi release()."""

    def __init__(self, store, key, entry, messages):
        self._store, self._key, self._entry, self._released = store, key, entry, False
        self.history = _window(messages)
        last_user = _last(messages, "user")
        self.facts = {k: v for k, v in (last_user or {}).items() if k in _FACTS}
        last_reply = _last(messages, "assistant")
        # luot truoc la cau hoi lam ro: chi doc tu metadata server ghi, khong bao gio tu request
        self.previous_was_clarify = bool(last_reply and last_reply.get("intent") == "clarify")

    async def add_turn(self, question, answer, intent, facts):
        """Luu mot luot da hoan tat. `facts`: khoa / kho hieu luc cua luot nay (request de len gia tri da luu)."""
        now = time.time()
        await self._store.append(self._key, [
            {"role": "user", "content": question, "ts": now,
             **{k: v for k, v in facts.items() if k in _FACTS and v is not None}},
            {"role": "assistant", "content": answer, "ts": now, "intent": str(intent)},
        ])

    def release(self):
        if not self._released:
            self._released = True
            self._entry.users -= 1
            self._entry.used = time.monotonic()
            self._entry.lock.release()


class SessionStore:
    def __init__(self, checkpointer=None):
        # Nap LangGraph luc dung (khong luc import module)
        from langgraph.graph import END, START, StateGraph

        self._saver = checkpointer or _mongo_saver()
        builder = StateGraph(_State)
        builder.add_node("save", lambda state: None)  # khong goi LLM: graph chi de ghi state vao checkpointer
        builder.add_edge(START, "save")
        builder.add_edge("save", END)
        self._graph = builder.compile(checkpointer=self._saver)
        self._entries = OrderedDict()  # theo thu tu dung gan nhat o cuoi (LRU)

    async def messages(self, key):
        return (await self._graph.aget_state(_config(key))).values.get("messages", [])

    async def append(self, key, messages):
        await self._graph.ainvoke({"messages": messages}, _config(key), durability="exit")  # mot checkpoint moi luot

    async def clear(self, key):
        await self._saver.adelete_thread(key)

    def close(self):
        if hasattr(self._saver, "close"):  # MongoDBSaver: dong MongoClient
            self._saver.close()

    async def open(self, key, reset=False):
        """Mo (hoac tao) session `key`, cho lock cua no. `reset`: xoa het lich su truoc. Nho goi Session.release()."""
        entry = self._entries.get(key)
        if entry is None:
            entry = self._entries[key] = _Entry()
        entry.users += 1  # ghim truoc khi don: _evict() khong bao gio don entry dang duoc mo
        self._entries.move_to_end(key)
        entry.used = time.monotonic()
        session = None
        try:
            await self._evict()
            await entry.lock.acquire()
            try:
                if reset:
                    await self.clear(key)
                messages = await self.messages(key)
                if messages and _expired(messages[-1]):
                    await self.clear(key)  # qua TTL nhung MongoDB chua kip xoa (TTL monitor chay moi 60s)
                    messages = []
                session = Session(self, key, entry, messages)
            finally:
                if session is None:
                    entry.lock.release()
        finally:
            if session is None:
                entry.users -= 1
        return session

    async def _evict(self):
        """Bo session het han (SESSION_TTL_S) va session cu nhat khi vuot SESSION_MAX_SESSIONS; bo la xoa luon lich su.
        Session dang co request giu hoac cho (users > 0) thi giu lai."""
        now = time.monotonic()
        for key in list(self._entries):
            entry = self._entries.get(key)
            if entry is None or entry.users or not (now - entry.used > cfg.SESSION_TTL_S or len(self._entries) > cfg.SESSION_MAX_SESSIONS):
                continue
            entry.users += 1
            try:
                async with entry.lock:  # users >= 1: chan request moi doc/tao entry khac giua luc dang xoa
                    if entry.users == 1 and self._entries.get(key) is entry:
                        await self.clear(key)
            finally:
                entry.users -= 1
            if not entry.users and self._entries.get(key) is entry and (
                now - entry.used > cfg.SESSION_TTL_S or len(self._entries) > cfg.SESSION_MAX_SESSIONS
            ):
                self._entries.pop(key, None)

    async def delete_with_lock(self, key, delete_fn):
        """Dong bo xoa lich su session va kho luu tru ma khong cap/day session khac khi key khong ton tai."""
        entry = self._entries.get(key)
        if entry is None:
            deleted = await delete_fn()
            if deleted and key not in self._entries:
                await self.clear(key)
            return deleted
        entry.users += 1
        try:
            async with entry.lock:
                await self.clear(key)
                deleted = await delete_fn()
                if entry.users == 1 and self._entries.get(key) is entry:
                    self._entries.pop(key, None)
                return deleted
        finally:
            entry.users -= 1


_store = None
_store_lock = threading.Lock()


def get_store():
    """SessionStore dung chung. Tao lan dau phai hoi MongoDB: trong luc xu ly request hay goi qua `store()`."""
    global _store
    if _store is None:
        new = SessionStore()  # ngoai lock: MongoDB chet thi cac request cho song song, khong noi duoi nhau
        with _store_lock:  # hai request dau tien khong duoc dung hai store (hai bo lock rieng)
            if _store is None:
                _store = new
            else:
                new.close()
    return _store


async def store():
    return _store or await asyncio.to_thread(get_store)


def close():
    global _store
    old, _store = _store, None
    if old is not None:
        old.close()
