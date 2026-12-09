"""Danh tinh nguoi dung do api-gateway gan (X-User-Id/Name/Role, X-Department-Id) kem chu ky HMAC-SHA256 (X-User-Ts, X-User-Sig).

Chu ky tren "id \\n username \\n role \\n departmentId \\n ts" voi khoa IDENTITY_SIGNING_KEY dung chung voi gateway, giong
account-service / file-service. Nho do ai goi thang vao ai-service va tu dat X-User-Id (de doc hoi thoai cua nguoi khac) bi tu choi.
Gioi han: khoa doi xung nen ben nao co khoa cung ky duoc; chu ky chua gan voi duong dan nen bat duoc thi phat lai duoc trong MAX_SKEW_S giay.
"""
import hashlib
import hmac
import time

from fastapi import HTTPException

from . import config as cfg

MAX_SKEW_S = 30
_SIGNED = ("X-User-Id", "X-User-Name", "X-User-Role", "X-Department-Id")


def _now():
    return time.time()


def sign(key, user_id, username, role, department_id, ts):
    payload = "\n".join((str(user_id), username, role, str(department_id), str(ts)))
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _valid(headers, key, now):
    values = [headers.get(name) for name in _SIGNED]
    ts, sig = headers.get("X-User-Ts"), headers.get("X-User-Sig")
    if not key or ts is None or sig is None or any(v is None for v in values):
        return False
    try:
        ts_value = int(ts)
    except ValueError:
        return False
    if abs(now - ts_value) > MAX_SKEW_S:
        return False
    return hmac.compare_digest(sign(key, *values, ts_value).encode("ascii"), sig.encode("utf-8"))


def verified_user_id(headers):
    """Id nguoi dung neu danh tinh co chu ky hop le; None neu yeu cau khong mang danh tinh (goi khong qua dang nhap).
    Co header danh tinh ma thieu / sai / het han chu ky (hoac chua cau hinh khoa) thi 401: khong bao gio tin header tu dat."""
    if headers.get(cfg.SESSION_USER_HEADER) is None and headers.get("X-User-Sig") is None:
        return None
    if not _valid(headers, cfg.IDENTITY_SIGNING_KEY, _now()):
        raise HTTPException(status_code=401, detail="Danh tinh khong hop le (sai hoac het han chu ky, goi qua api-gateway)")
    return headers[cfg.SESSION_USER_HEADER]
