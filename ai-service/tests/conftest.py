import scipy.linalg  # noqa: F401  (must load BLAS before torch to avoid a Windows DLL/heap crash)
import sklearn.metrics.pairwise  # noqa: F401
import socket

import pytest

_LOCAL_HOSTS = {None, "", "localhost", "127.0.0.1", "::1"}


def pytest_collection_modifyitems(config, items):
    """Test `live` goi Gemini that va an vao han muc moi ngay cua app: bo qua tru khi chon ro `pytest -m live`."""
    if "live" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="goi Gemini that (ton han muc); chay bang `pytest -m live`")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def no_external_network(request, monkeypatch):
    """Router (Gemini), viet lai cau va tra loi (Groq) luon bat, nen test nao khong tu gia lap chung se goi mang that va tru han muc
    moi ngay. Chan moi lan phan giai ten mien ngoai may (chi cho localhost: Qdrant, TestClient); router / viet lai loi thi cau hoi di
    thang vao RAG nhu khi chung hong. Test `integration` va `live` duoc di mang vi chung can model that / Qdrant / Gemini."""
    if request.node.get_closest_marker("live") or request.node.get_closest_marker("integration"):
        return
    real_getaddrinfo = socket.getaddrinfo

    def guarded(host, *args, **kwargs):
        if host not in _LOCAL_HOSTS:
            raise socket.gaierror(f"test khong duoc goi mang that: {host}")
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)


@pytest.fixture(autouse=True)
def no_real_mongodb(request, monkeypatch):
    """Test khong danh dau `integration` khong mo AsyncMongoClient that (tranh timeout 2s va ro ri task khi TestClient bo qua lifespan)."""
    if request.node.get_closest_marker("integration"):
        return
    from langgraph.checkpoint.memory import InMemorySaver

    from app import conversations, session

    class _NoopCollection:
        async def create_index(self, *args, **kwargs):
            return None

        async def update_one(self, *args, **kwargs):
            return None

    noop = _NoopCollection()
    monkeypatch.setattr(conversations, "collection", lambda: noop)
    monkeypatch.setattr(session, "_mongo_saver", InMemorySaver)  # session trong RAM cho test


TEST_SIGNING_KEY = "test-signing-key"
FIXED_NOW = 1_700_000_000


@pytest.fixture(autouse=True)
def gateway_identity(monkeypatch):
    """Khoa ky danh tinh va dong ho co dinh: test dung `signed()` de gia lap header ma api-gateway gan."""
    from app import config as cfg, identity

    monkeypatch.setattr(cfg, "IDENTITY_SIGNING_KEY", TEST_SIGNING_KEY)
    monkeypatch.setattr(identity, "_now", lambda: FIXED_NOW)


def internal_token(monkeypatch):
    """Header X-Internal-Token cua service noi bo (file-service)."""
    from app import config as cfg

    monkeypatch.setattr(cfg, "INTERNAL_TOKEN", "test-internal-token")
    return {"X-Internal-Token": "test-internal-token"}


# moi kho co that + nhan kho ma cac test dung cho tham so `kho`
ALL_STORES = ["hoc_vu", "nghien_cuu", "giang_vien_nhan_su", "nghiep_vu_noi_bo", "tuyen_sinh", "ok"]


@pytest.fixture
def all_stores(monkeypatch):
    """Cho test kiem hanh vi pipeline chu khong kiem quyen: nguoi goi doc duoc moi kho (quyen kho: test_store_access.py)."""
    from app import identity

    real = identity.profile
    monkeypatch.setattr(identity, "profile", lambda headers: (ALL_STORES, real(headers)[1]))


def signed(user_id, role="STUDENT", ts=FIXED_NOW, key=TEST_SIGNING_KEY, stores="", cohort=""):
    """Header danh tinh nhu api-gateway gan sau khi xac thuc token."""
    from app import identity

    return {"X-User-Id": user_id, "X-User-Name": user_id, "X-User-Role": role, "X-Department-Id": "1",
            "X-User-Stores": stores, "X-User-Cohort": cohort,
            "X-User-Ts": str(ts), "X-User-Sig": identity.sign(key, user_id, user_id, role, "1", ts, stores, "", cohort)}
