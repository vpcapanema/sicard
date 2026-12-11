"""Conexão PostgreSQL read-only — banco SIGMA (usuarios)."""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from threading import BoundedSemaphore, Lock, local
from typing import Any, Generator, cast

import psycopg
from psycopg.rows import dict_row

from api.config import get_settings
from api.exceptions import DatabaseUnavailableError

SigmaConnectionDict = psycopg.Connection[dict[str, Any]]

# Toda requisição autenticada consulta o SIGMA. Abrir uma conexão nova a cada
# vez custava o handshake TLS remoto (~130 ms) mais um SET; o pool reaproveita
# conexões já abertas e marcadas como somente leitura.
_POOL_MAX = max(1, int(os.getenv("SIGMA_DB_POOL_MAX", "5")))
_POOL_TIMEOUT = max(1.0, float(os.getenv("SIGMA_DB_POOL_TIMEOUT", "30")))
_IDLE_CHECK_SECONDS = max(0.0, float(os.getenv("SIGMA_DB_IDLE_CHECK_SECONDS", "30")))

_slots = BoundedSemaphore(_POOL_MAX)
_lock = Lock()
_idle: list[tuple[SigmaConnectionDict, str, float]] = []
_thread = local()


def _fechar(conn: SigmaConnectionDict) -> None:
    try:
        conn.close()
    except Exception:
        pass


def _conectar(dsn: str) -> SigmaConnectionDict:
    conn = cast(SigmaConnectionDict, psycopg.connect(dsn, row_factory=cast(Any, dict_row), connect_timeout=8))
    conn.execute("SET default_transaction_read_only = ON")
    conn.commit()
    return conn


def _pegar(dsn: str) -> SigmaConnectionDict:
    while True:
        with _lock:
            entrada = _idle.pop() if _idle else None
        if entrada is None:
            return _conectar(dsn)
        conn, dsn_guardado, desde = entrada
        if dsn_guardado != dsn or conn.closed or conn.broken:
            _fechar(conn)
            continue
        if time.monotonic() - desde >= _IDLE_CHECK_SECONDS:
            try:
                conn.execute("SELECT 1")
                conn.commit()
            except Exception:
                _fechar(conn)
                continue
        return conn


def _devolver(conn: SigmaConnectionDict, dsn: str) -> None:
    usavel = not conn.closed and not conn.broken
    if usavel and conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        try:
            conn.rollback()
        except Exception:
            usavel = False
    if usavel:
        with _lock:
            _idle.append((conn, dsn, time.monotonic()))
    else:
        _fechar(conn)


@contextmanager
def get_sigma_connection() -> Generator[SigmaConnectionDict, None, None]:
    """Empresta uma conexão read-only do pool do banco SIGMA, em formato dict."""
    dsn = get_settings().sigma_database_url
    if not dsn:
        raise DatabaseUnavailableError(
            "Banco SIGMA não configurado. Defina SIGMA_POSTGRES_HOST, "
            "SIGMA_POSTGRES_PASSWORD e demais variáveis SIGMA_POSTGRES_* no .env "
            "(mesmo padrão do PLI-HazardTrack)."
        )
    # Blocos aninhados na mesma thread compartilham a conexão (não ocupam outro slot).
    atual = getattr(_thread, "conn", None)
    if atual is not None and not atual.closed:
        yield atual
        return
    if not _slots.acquire(timeout=_POOL_TIMEOUT):
        raise DatabaseUnavailableError("Todas as conexões com o banco SIGMA estão ocupadas. Tente novamente em instantes.")
    try:
        try:
            conn = _pegar(dsn)
        except Exception as exc:
            raise DatabaseUnavailableError(f"Falha ao conectar ao banco SIGMA: {exc}") from exc
        _thread.conn = conn
        try:
            yield conn
            if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                conn.commit()
        except DatabaseUnavailableError:
            raise
        except Exception as exc:
            if isinstance(exc, psycopg.OperationalError):
                _fechar(conn)
            raise DatabaseUnavailableError(f"Falha ao conectar ao banco SIGMA: {exc}") from exc
        finally:
            _thread.conn = None
            _devolver(conn, dsn)
    finally:
        _slots.release()
