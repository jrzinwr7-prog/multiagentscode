"""
Porteiro — login de usuário único.

Sem cookie frágil e sem biblioteca externa: senha com scrypt (stdlib), sessão por
token opaco (Bearer) que o front guarda no localStorage. O token também é aceito
na query string (`?t=`) porque EventSource não permite cabeçalhos — por isso o
token é obrigatório em TODA rota /api, e o app deve escutar em rede privada
(Tailscale) ou só no localhost.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from pathlib import Path
from typing import Any

from .db import DATA_DIR

AUTH_PATH = DATA_DIR / "auth.json"
TOKEN_TTL = 30 * 86400
SCRYPT_N = 2**14


def _hash_senha(senha: str, salt: bytes) -> str:
    dk = hashlib.scrypt(senha.encode("utf-8"), salt=salt, n=SCRYPT_N, r=8, p=1, dklen=32)
    return dk.hex()


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def totp(secret_b32: str, passo: int = 30, offset: int = 0) -> str:
    pad = "=" * ((8 - len(secret_b32) % 8) % 8)
    chave = base64.b32decode(secret_b32.upper() + pad)
    contador = int(time.time() // passo) + offset
    msg = struct.pack(">Q", contador)
    h = hmac.new(chave, msg, hashlib.sha1).digest()
    o = h[-1] & 0x0F
    codigo = (struct.unpack(">I", h[o : o + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{codigo:06d}"


def totp_uri(secret_b32: str, conta: str = "superagente") -> str:
    return f"otpauth://totp/SuperAgente:{conta}?secret={secret_b32}&issuer=SuperAgente&period=30&digits=6"


class Porteiro:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else AUTH_PATH
        self.data: dict[str, Any] = {}
        self.tentativas: dict[str, list[float]] = {}
        self._carregar()

    # ------------------------------------------------------------------ persistência
    def _carregar(self) -> None:
        try:
            if self.path.exists():
                self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.data = {}
        self.data.setdefault("tokens", {})
        self.data.setdefault("totp", "")

    def _salvar(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
        except OSError:
            pass

    # ------------------------------------------------------------------ estado
    @property
    def configurado(self) -> bool:
        return bool(self.data.get("hash"))

    @property
    def totp_ativo(self) -> bool:
        return bool(self.data.get("totp"))

    def info(self) -> dict[str, Any]:
        return {
            "configurado": self.configurado,
            "usuario": self.data.get("usuario", "eu"),
            "totp": self.totp_ativo,
            "criado_em": self.data.get("criado_em"),
        }

    # ------------------------------------------------------------------ setup / login
    def configurar(self, senha: str, usuario: str = "eu", ativar_totp: bool = False) -> dict[str, Any]:
        if self.configurado:
            raise ValueError("já existe uma senha configurada")
        if len(senha) < 6:
            raise ValueError("a senha precisa de pelo menos 6 caracteres")
        salt = secrets.token_bytes(16)
        self.data.update(
            {
                "usuario": usuario or "eu",
                "salt": salt.hex(),
                "hash": _hash_senha(senha, salt),
                "criado_em": time.time(),
            }
        )
        if ativar_totp:
            self.data["totp"] = _b32(secrets.token_bytes(20))
        self._salvar()
        return {"totp": self.data.get("totp", ""), "uri": totp_uri(self.data["totp"]) if self.data.get("totp") else ""}

    def bloquear(self, ip: str) -> None:
        self.tentativas.setdefault(ip, []).append(time.time())

    def bloqueado(self, ip: str) -> int:
        """Retorna segundos de bloqueio restantes (0 = liberado)."""
        agora = time.time()
        marcas = [t for t in self.tentativas.get(ip, []) if agora - t < 900]
        self.tentativas[ip] = marcas
        if len(marcas) >= 5:
            return int(900 - (agora - marcas[0]))
        return 0

    def login(self, senha: str, ip: str = "?", codigo_totp: str = "") -> str | None:
        if not self.configurado:
            return None
        saldo = self.bloqueado(ip)
        if saldo > 0:
            raise PermissionError(f"muitas tentativas; aguarde {saldo}s")
        salt = bytes.fromhex(self.data["salt"])
        if not hmac.compare_digest(_hash_senha(senha, salt), self.data["hash"]):
            self.bloquear(ip)
            return None
        if self.totp_ativo:
            c = (codigo_totp or "").strip()
            if c not in (totp(self.data["totp"]), totp(self.data["totp"], offset=-1)):
                self.bloquear(ip)
                return None
        token = secrets.token_urlsafe(32)
        self.data["tokens"][_sha(token)] = time.time() + TOKEN_TTL
        self._limpar_tokens()
        self._salvar()
        self.tentativas.pop(ip, None)
        return token

    def _limpar_tokens(self) -> None:
        agora = time.time()
        tokens = self.data.get("tokens", {})
        self.data["tokens"] = {k: v for k, v in tokens.items() if v > agora}

    # ------------------------------------------------------------------ validação
    def validar(self, token: str | None) -> bool:
        if not token:
            return False
        exp = self.data.get("tokens", {}).get(_sha(token))
        return bool(exp and exp > time.time())

    def sair(self, token: str) -> None:
        self.data.get("tokens", {}).pop(_sha(token), None)
        self._salvar()

    def derrubar_tudo(self) -> None:
        """Botão de pânico: todas as sessões de login caem."""
        self.data["tokens"] = {}
        self._salvar()

    def trocar_senha(self, atual: str, nova: str) -> bool:
        if not self.configurado:
            return False
        if self.login(atual, ip="local") is None:
            return False
        salt = secrets.token_bytes(16)
        self.data["salt"] = salt.hex()
        self.data["hash"] = _hash_senha(nova, salt)
        self.derrubar_tudo()
        return True
