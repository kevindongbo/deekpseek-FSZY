"""飞书 OpenAPI 薄封装：tenant_access_token + 多维表格读写。

只依赖 urllib，不引额外库。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://open.feishu.cn/open-apis"


class FeishuError(RuntimeError):
    def __init__(self, code: int, msg: str, path: str = ""):
        super().__init__(f"[{code}] {msg} ({path})")
        self.code = code
        self.msg = msg


class FeishuAPI:
    def __init__(self, app_id: str, app_secret: str):
        self.app_id = app_id
        self.app_secret = app_secret
        self._token: str | None = None
        self._expire_at = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    def _raw(self, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(f"{BASE}{path}", data=data, method=method)
        req.add_header("Content-Type", "application/json; charset=utf-8")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "ignore")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                raise FeishuError(e.code, raw[:300], path) from e

    def token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._expire_at - 120:
                return self._token
            resp = self._raw(
                "POST",
                "/auth/v3/tenant_access_token/internal",
                {"app_id": self.app_id, "app_secret": self.app_secret},
            )
            if resp.get("code") != 0:
                raise FeishuError(resp.get("code", -1), resp.get("msg", "取 token 失败"), "/auth")
            self._token = resp["tenant_access_token"]
            self._expire_at = time.time() + int(resp.get("expire", 7200))
            return self._token

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        resp = self._raw(method, path, body, self.token())
        code = resp.get("code")
        if code not in (0, None):
            raise FeishuError(code, resp.get("msg", ""), path)
        return resp.get("data") or resp

    # ------------------------------------------------------------------
    # 多维表格
    # ------------------------------------------------------------------
    def list_tables(self, app_token: str) -> list[dict]:
        out, page_token = [], None
        while True:
            q = f"?page_size=100" + (f"&page_token={page_token}" if page_token else "")
            data = self.call("GET", f"/bitable/v1/apps/{app_token}/tables{q}")
            out += data.get("items") or []
            page_token = data.get("page_token")
            if not data.get("has_more") or not page_token:
                return out

    def list_fields(self, app_token: str, table_id: str) -> list[dict]:
        out, page_token = [], None
        while True:
            q = f"?page_size=100" + (f"&page_token={page_token}" if page_token else "")
            data = self.call("GET", f"/bitable/v1/apps/{app_token}/tables/{table_id}/fields{q}")
            out += data.get("items") or []
            page_token = data.get("page_token")
            if not data.get("has_more") or not page_token:
                return out

    def list_records(
        self,
        app_token: str,
        table_id: str,
        page_size: int = 100,
        max_records: int = 500,
        field_names: list[str] | None = None,
    ) -> list[dict]:
        out, page_token = [], None
        extra = ""
        if field_names:
            extra = "&field_names=" + urllib.parse.quote(json.dumps(field_names, ensure_ascii=False))
        while True:
            q = (
                f"?page_size={min(page_size, 500)}"
                + (f"&page_token={page_token}" if page_token else "")
                + extra
            )
            data = self.call("GET", f"/bitable/v1/apps/{app_token}/tables/{table_id}/records{q}")
            out += data.get("items") or []
            page_token = data.get("page_token")
            if len(out) >= max_records:
                return out[:max_records]
            if not data.get("has_more") or not page_token:
                return out

    def update_record(self, app_token: str, table_id: str, record_id: str, fields: dict) -> dict:
        return self.call(
            "PUT",
            f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/{record_id}",
            {"fields": fields},
        )

    def create_record(self, app_token: str, table_id: str, fields: dict) -> dict:
        return self.call(
            "POST",
            f"/bitable/v1/apps/{app_token}/tables/{table_id}/records",
            {"fields": fields},
        )
