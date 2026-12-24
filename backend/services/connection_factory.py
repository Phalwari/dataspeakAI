"""
Database Connection Factory & SSRF Defense Service.
Implements Milestone NR-1.2 connection security:
- DNS resolution and SSRF defense (blocking RFC 1918, loopback, link-local, multicast)
- SQLite managed root validation and directory traversal prevention
- Type-safe SQLAlchemy URL.create assembly
- Dialect statement timeout options
- Safe credential resolution via crypto_service
"""
import ipaddress
import json
import logging
import os
from pathlib import Path
import socket
from typing import Any, Dict, Optional, Tuple
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.pool import NullPool

from services.crypto_service import decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

CLOUD_WAREHOUSE_DIALECTS = frozenset({"snowflake", "bigquery", "databricks", "redshift", "clickhouse"})
SQLGLOT_WAREHOUSE_DIALECT_MAP: Dict[str, str] = {
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "databricks": "databricks",
    "redshift": "redshift",
    "clickhouse": "clickhouse",
}
SUPPORTED_DIALECTS = {"postgresql", "mysql", "mariadb", "sqlite", "mongodb"} | set(CLOUD_WAREHOUSE_DIALECTS)
DEFAULT_SQLITE_ROOT = Path("data/sqlite_dbs").resolve()


def encrypt_warehouse_auth(auth_dict: Dict[str, Any]) -> str:
    """Encrypt a cloud warehouse authentication payload at rest using Fernet."""
    if not isinstance(auth_dict, dict):
        raise ValueError("warehouse_auth must be a JSON object.")
    return encrypt_secret(json.dumps(auth_dict, separators=(",", ":"), sort_keys=True))


def decrypt_warehouse_auth(token: str) -> Dict[str, Any]:
    """Decrypt a Fernet-encrypted cloud warehouse authentication payload."""
    if not token:
        return {}
    raw = decrypt_secret(token)
    parsed = json.loads(raw) if raw else {}
    return parsed if isinstance(parsed, dict) else {}


def build_warehouse_connection_url(db_conn: Any) -> Optional[str]:
    """Construct a read-only SQLAlchemy URL for a cloud warehouse dialect.

    Optional warehouse drivers are intentionally lazy-imported when an engine is
    actually opened so steady-state API and offline CI do not require them.
    """
    db_type = str(getattr(db_conn, "db_type", "") or "").strip().lower()
    if db_type not in CLOUD_WAREHOUSE_DIALECTS:
        return None
    existing_url = getattr(db_conn, "connection_string", None)
    if existing_url:
        raw = decrypt_secret(existing_url) if str(existing_url).startswith("v1:") else str(existing_url)
        return raw

    auth_blob = getattr(db_conn, "warehouse_auth_json_encrypted", None)
    auth_cfg = decrypt_warehouse_auth(auth_blob) if auth_blob else {}
    username = getattr(db_conn, "username", None) or auth_cfg.get("username") or ""
    password = getattr(db_conn, "password", None) or auth_cfg.get("password") or auth_cfg.get("token") or ""
    if isinstance(password, str) and password.startswith("v1:"):
        password = decrypt_secret(password)
    host = getattr(db_conn, "host", None) or auth_cfg.get("host") or auth_cfg.get("account") or ""
    port = getattr(db_conn, "port", None)
    database = getattr(db_conn, "database", None) or auth_cfg.get("database") or ""

    if db_type == "snowflake":
        account = auth_cfg.get("account") or host.replace(".snowflakecomputing.com", "")
        warehouse = auth_cfg.get("warehouse")
        query = {"warehouse": warehouse} if warehouse else {}
        return URL.create(
            drivername="snowflake",
            username=username or None,
            password=password or None,
            host=account or None,
            database=database or None,
            query=query,
        ).render_as_string(hide_password=False)
    if db_type == "bigquery":
        project = auth_cfg.get("project_id") or database or host
        return f"bigquery://{project}"
    if db_type == "databricks":
        http_path = auth_cfg.get("http_path") or ""
        query = {"http_path": http_path} if http_path else {}
        return URL.create(
            drivername="databricks+connector",
            username="token",
            password=password or None,
            host=host or None,
            port=port or 443,
            database=database or None,
            query=query,
        ).render_as_string(hide_password=False)
    if db_type == "redshift":
        return URL.create(
            drivername="redshift+psycopg2",
            username=username or None,
            password=password or None,
            host=host or None,
            port=port or 5439,
            database=database or None,
        ).render_as_string(hide_password=False)
    if db_type == "clickhouse":
        return URL.create(
            drivername="clickhouse+http",
            username=username or "default",
            password=password or None,
            host=host or None,
            port=port or 8443,
            database=database or "default",
            query={"protocol": "https"},
        ).render_as_string(hide_password=False)
    return None


class SSRFSecurityViolation(ValueError):
    """Raised when a target host resolves to a forbidden internal or private network IP."""
    pass


class InvalidDatabasePathError(ValueError):
    """Raised when an external database path violates storage isolation or attempts directory traversal."""
    pass


class DatabaseConnectionFactory:
    """Centralized factory for validating, assembling, and provisioning external database connections."""

    @classmethod
    def allow_private_networks(cls) -> bool:
        """Checks if internal / private subnet connections are explicitly permitted."""
        return os.getenv("ALLOW_PRIVATE_DB_HOSTS", "").strip().lower() in ("true", "1", "yes")

    DEFAULT_DIALECT_PORTS = {
        "postgresql": 5432,
        "postgres": 5432,
        "mysql": 3306,
        "mariadb": 3306,
        "mongodb": 27017,
        "mongodb+srv": 27017,
        "snowflake": 443,
        "bigquery": 443,
        "databricks": 443,
        "redshift": 5439,
        "clickhouse": 8443,
    }

    @classmethod
    def is_allowed_internal_db_target(
        cls,
        host: Optional[str],
        port: Optional[int],
        database: Optional[str],
        dialect: Optional[str] = None,
    ) -> bool:
        """Return True iff (host, port, database) exactly matches ALLOWED_INTERNAL_DB_TARGETS."""
        raw = os.getenv("ALLOWED_INTERNAL_DB_TARGETS", "").strip()
        if not raw or not host or not database:
            return False
        host_norm = host.strip().lower()
        # Never allow raw IP literals (prevents accidental IMDS 169.254.169.254 or 127.0.0.1 allowlisting)
        try:
            ipaddress.ip_address(host_norm.strip("[]"))
            return False
        except ValueError:
            pass
        default_port = cls.DEFAULT_DIALECT_PORTS.get((dialect or "").strip().lower(), 5432)
        port_norm = int(port if port is not None else default_port)
        db_norm = database.strip()
        for entry in raw.split(","):
            item = entry.strip()
            if not item or "/" not in item:
                continue
            host_port, target_db = item.split("/", 1)
            if ":" in host_port:
                target_host, port_str = host_port.rsplit(":", 1)
                try:
                    target_port = int(port_str.strip())
                except ValueError:
                    continue
            else:
                target_host, target_port = host_port, 5432
            if (
                host_norm == target_host.strip().lower()
                and port_norm == target_port
                and db_norm == target_db.strip()
            ):
                return True
        return False

    @classmethod
    def validate_network_target(
        cls,
        host: str,
        port: Optional[int] = None,
        *,
        database: Optional[str] = None,
        dialect: Optional[str] = None,
    ) -> str:
        """Validate a network DB host, honoring the narrow internal allowlist before calling validate_host_ssrf."""
        if not host:
            raise ValueError("Host name or IP address is required.")
        host_clean = host.strip()
        default_port = cls.DEFAULT_DIALECT_PORTS.get((dialect or "").strip().lower(), 5432)
        port_num = port if port is not None else default_port
        if cls.is_allowed_internal_db_target(host_clean, port_num, database, dialect=dialect):
            return host_clean
        return cls.validate_host_ssrf(host_clean, port_num)

    @classmethod
    def validate_host_ssrf(
        cls,
        host: str,
        port: Optional[int] = None,
        database: Optional[str] = None,
        dialect: Optional[str] = None,
    ) -> str:
        """Resolves target host and asserts it does not route to private/loopback/link-local addresses.
        
        Raises SSRFSecurityViolation if resolution hits blocked IP ranges.
        """
        if not host:
            raise ValueError("Host name or IP address is required.")
        
        host_clean = host.strip()
        default_port = cls.DEFAULT_DIALECT_PORTS.get((dialect or "").strip().lower(), 5432)
        port_num = port if port is not None else default_port
        
        # Check direct IP string or resolve DNS
        addr_info = []
        try:
            addr_info = socket.getaddrinfo(host_clean, port_num, proto=socket.IPPROTO_TCP)
        except socket.gaierror:
            # Check if this might be a DNS SRV record (e.g. MongoDB+srv: _mongodb._tcp.<host>)
            srv_resolved = False
            try:
                import dns.resolver
                srv_target = f"_mongodb._tcp.{host_clean}"
                answers = dns.resolver.resolve(srv_target, "SRV")
                for rdata in answers:
                    shard_host = str(rdata.target).rstrip(".")
                    shard_port = rdata.port
                    shard_addr = socket.getaddrinfo(shard_host, shard_port, proto=socket.IPPROTO_TCP)
                    addr_info.extend(shard_addr)
                    srv_resolved = True
            except Exception:
                pass

            if not srv_resolved or not addr_info:
                logger.warning("Database host DNS resolution failed")
                raise ValueError("Could not resolve database host") from None
        
        resolved_ips = set()
        for family, _, _, _, sockaddr in addr_info:
            ip_str = sockaddr[0]
            resolved_ips.add(ip_str)
        
        allow_private = cls.allow_private_networks()
        allowed_internal = cls.is_allowed_internal_db_target(host_clean, port_num, database, dialect=dialect)
        for ip_str in resolved_ips:
            ip = ipaddress.ip_address(ip_str)
            if not allow_private:
                if (
                    ip.is_loopback
                    or ip.is_link_local
                    or ip.is_multicast
                    or ip.is_reserved
                    or ip.is_unspecified
                    or (ip.is_private and not allowed_internal)
                ):
                    logger.warning("SSRF violation blocked for a database host")
                    raise SSRFSecurityViolation(
                        "Database host resolves to a prohibited IP address (private or internal IP)."
                    )
        
        return host_clean

    @classmethod
    def validate_sqlite_path(cls, database_path: str):
        """Validates SQLite database path against the managed sandbox root, blocking directory traversal.
        
        Supports ':memory:' and 'sqlite:///:memory:' for in-memory and test database fixtures.
        """
        if not database_path:
            raise ValueError("Database path is required for SQLite connections.")
        
        path_clean = str(database_path).strip().strip('"\'')
        if path_clean.startswith("sqlite:///"):
            path_clean = path_clean[len("sqlite:///"):]
            
        if path_clean in (":memory:", ""):
            return ":memory:"
        
        if ".." in path_clean:
            raise InvalidDatabasePathError("Directory traversal ('..') is strictly prohibited in SQLite database paths.")
        
        # Normalize and ensure root exists
        managed_root = DEFAULT_SQLITE_ROOT
        managed_root.mkdir(parents=True, exist_ok=True)
        
        raw_path = Path(path_clean)
        if raw_path.is_absolute():
            resolved = raw_path.resolve()
        else:
            resolved = (managed_root / raw_path).resolve()
        
        is_test_env = os.getenv("ENVIRONMENT", "").strip().lower() in ("test", "testing")
        
        try:
            resolved.relative_to(managed_root)
        except ValueError:
            if is_test_env:
                # In test environment, allow temporary test SQLite database files (e.g. pytest tmp_path)
                pass
            else:
                raise InvalidDatabasePathError(
                    f"SQLite path '{database_path}' is outside the managed sandbox root ({managed_root})."
                )
        
        if resolved.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
            raise InvalidDatabasePathError("SQLite files must have a valid extension (.db, .sqlite, .sqlite3).")
        
        return resolved

    @classmethod
    def validate_connection_string(cls, conn_str: str) -> str:
        """Parses connection URI via make_url, validates host SSRF or SQLite sandbox root, and returns validated URI."""
        if not conn_str:
            raise ValueError("Connection string cannot be empty.")
        
        raw_str = decrypt_secret(conn_str) or conn_str
        raw_clean = str(raw_str).strip().strip('"\'')
        
        try:
            url_obj = make_url(raw_clean)
        except Exception:
            logger.warning("Invalid database connection URI")
            raise ValueError("Invalid database connection URI") from None
        
        backend = url_obj.get_backend_name().lower()
        if backend == "sqlite":
            db_path = url_obj.database or ""
            cls.validate_sqlite_path(db_path)
        else:
            query = url_obj.query or {}
            if any(key.lower() in {"unix_socket", "socket", "socket_path"} for key in query):
                raise SSRFSecurityViolation("Unix socket database connections are not permitted.")
            for key in query:
                if key.lower() in {"host", "hostaddr"}:
                    val = query.get(key)
                    vals = val if isinstance(val, (tuple, list)) else [val]
                    if any(str(v or "").startswith(("/", "\\\\")) for v in vals):
                        raise SSRFSecurityViolation("Unix socket database connections are not permitted.")
            forbidden_query_keys = {
                "host",
                "hostaddr",
                "dbname",
                "database",
                "db",
                "port",
                "service",
            }
            if any(key.lower() in forbidden_query_keys for key in query):
                raise SSRFSecurityViolation(
                    "Connection URI query parameters overriding host, port, database, or socket are not permitted."
                )

            if not url_obj.host:
                raise ValueError("A network database host is required.")
            if str(url_obj.host).startswith(("/", "\\\\")):
                raise SSRFSecurityViolation("Unix socket database connections are not permitted.")
            cls.validate_network_target(
                str(url_obj.host),
                url_obj.port,
                database=url_obj.database,
                dialect=backend,
            )
        
        return raw_clean

    @classmethod
    def get_connection_url(cls, db_conn: Any) -> Optional[str]:
        """Assembles a validated SQLAlchemy connection string from a DatabaseConnection model or dict."""
        if not db_conn:
            return None
        
        def _get_attr(key: str, default=None):
            if isinstance(db_conn, dict):
                return db_conn.get(key, default)
            return getattr(db_conn, key, default)

        conn_str = _get_attr("connection_string")
        if conn_str:
            try:
                decrypted = decrypt_secret(conn_str) or conn_str
                validated = cls.validate_connection_string(decrypted)
                return validated
            except Exception as exc:
                logger.error("Failed to validate database connection URI (%s)", type(exc).__name__)
                return None
        
        db_type = _get_attr("db_type")
        if not db_type:
            return None

        if str(db_type).strip().lower() in CLOUD_WAREHOUSE_DIALECTS:
            return build_warehouse_connection_url(db_conn)
        
        try:
            url = cls.build_connection_url(
                db_type=db_type,
                host=_get_attr("host"),
                port=_get_attr("port"),
                database=_get_attr("database"),
                username=_get_attr("username"),
                password=_get_attr("password"),
            )
            return url.render_as_string(hide_password=False)
        except Exception as exc:
            logger.error("Could not assemble database connection URL (%s)", type(exc).__name__)
            return None

    @classmethod
    def build_connection_url(
        cls,
        db_type: str,
        host: Optional[str] = None,
        port: Optional[int] = None,
        database: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        query_params: Optional[Dict[str, Any]] = None,
    ) -> URL:
        """Constructs a type-safe SQLAlchemy URL object with dialect driver mappings."""
        dialect = db_type.lower()
        if dialect not in SUPPORTED_DIALECTS:
            raise ValueError(f"Unsupported database type '{db_type}'. Must be one of {SUPPORTED_DIALECTS}")
        
        # Decrypt password if stored in v1 envelope
        decrypted_password = decrypt_secret(password) if password else None
        
        if dialect == "sqlite":
            target_path = database or host
            if not target_path:
                raise ValueError("Database file path is required for SQLite connections.")
            validated_path = cls.validate_sqlite_path(target_path)
            if validated_path == ":memory:":
                from sqlalchemy.engine import make_url
                u = make_url("sqlite:///:memory:")
                if query_params:
                    u = u.set(query=query_params)
                return u
            return URL.create(
                drivername="sqlite",
                database=validated_path.as_posix() if isinstance(validated_path, Path) else validated_path,
                query=query_params or {},
            )
        
        # Network dialects: validate host SSRF
        validated_host = cls.validate_network_target(host, port, database=database, dialect=dialect)
        
        driver_map = {
            "postgresql": "postgresql+psycopg2",
            "mysql": "mysql+pymysql",
            "mariadb": "mysql+pymysql",
            "mongodb": "mongodb",
        }
        drivername = driver_map[dialect]
        
        return URL.create(
            drivername=drivername,
            username=username,
            password=decrypted_password,
            host=validated_host,
            port=port,
            database=database,
            query=query_params or {},
        )

    @classmethod
    def create_engine_instance(
        cls,
        db_type: str,
        host: Optional[str] = None,
        port: Optional[int] = None,
        database: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        query_params: Optional[Dict[str, Any]] = None,
        statement_timeout_ms: int = 5000,
    ) -> Engine:
        """Creates a configured SQLAlchemy Engine instance with dialect-specific timeouts."""
        url = cls.build_connection_url(
            db_type=db_type,
            host=host,
            port=port,
            database=database,
            username=username,
            password=password,
            query_params=query_params,
        )
        
        connect_args: Dict[str, Any] = {}
        dialect = db_type.lower()
        timeout_sec = max(1, int(statement_timeout_ms / 1000))
        
        if dialect == "postgresql":
            connect_args["connect_timeout"] = timeout_sec
        elif dialect in ("mysql", "mariadb"):
            connect_args["connect_timeout"] = timeout_sec
        elif dialect == "sqlite":
            connect_args["timeout"] = float(timeout_sec)
        
        return create_engine(
            url,
            connect_args=connect_args,
            pool_pre_ping=True,
            pool_recycle=300,
        )

    @classmethod
    def test_connection(
        cls,
        db_type: str,
        host: Optional[str] = None,
        port: Optional[int] = None,
        database: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        connection_string: Optional[str] = None,
        statement_timeout_ms: int = 5000,
    ) -> Tuple[bool, Optional[str]]:
        """Tests external connection with statement timeouts and redacts credentials on failure."""
        dialect = (db_type or "").lower().strip()
        is_mongo = dialect == "mongodb" or (
            connection_string and ("mongodb://" in connection_string or "mongodb+srv://" in connection_string)
        )

        if is_mongo:
            # For MongoDB, verify pymongo connection (supports host/port and mongodb+srv:// connection strings)
            try:
                from pymongo import MongoClient
                if connection_string:
                    validated_url = cls.validate_connection_string(connection_string)
                    client = MongoClient(validated_url, serverSelectionTimeoutMS=statement_timeout_ms)
                else:
                    validated_host = cls.validate_host_ssrf(host, port)
                    decrypted_pwd = decrypt_secret(password) if password else None
                    client = MongoClient(
                        host=validated_host,
                        port=port or 27017,
                        username=username,
                        password=decrypted_pwd,
                        serverSelectionTimeoutMS=statement_timeout_ms,
                    )
                client.admin.command("ping")
                client.close()
                return True, None
            except Exception as exc:
                logger.error("MongoDB connection test failed (%s)", type(exc).__name__)
                return False, "MongoDB connection failed"

        if connection_string:
            try:
                validated_url = cls.validate_connection_string(connection_string)
                timeout_sec = max(1, int(statement_timeout_ms / 1000))
                conn_args = {} if "sqlite" in validated_url.lower() else {"connect_timeout": timeout_sec}
                engine = create_engine(validated_url, poolclass=NullPool, connect_args=conn_args)
                with engine.begin() as conn:
                    if "postgres" in (db_type or "").lower():
                        conn.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}"))
                    conn.execute(text("SELECT 1"))
                engine.dispose()
                return True, None
            except Exception as exc:
                logger.error("Database connection test failed (%s)", type(exc).__name__)
                return False, "Database connection failed"
        
        try:
            engine = cls.create_engine_instance(
                db_type=db_type,
                host=host,
                port=port,
                database=database,
                username=username,
                password=password,
                statement_timeout_ms=statement_timeout_ms,
            )
            with engine.begin() as conn:
                if db_type.lower() == "postgresql":
                    conn.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}"))
                conn.execute(text("SELECT 1"))
            engine.dispose()
            return True, None
        except Exception as exc:
            logger.error("Database connection test failed (%s)", type(exc).__name__)
            return False, "Database connection failed"
