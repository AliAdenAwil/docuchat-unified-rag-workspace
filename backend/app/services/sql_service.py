"""Natural language to SQL service with read-only execution."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import create_engine, inspect, text

from backend.app.config import DATABASE_URL, SQL_SERVICE_MAX_ROWS, SQL_SERVICE_ENABLED, STARTER_SQL_SEED_ENABLED
from backend.app.services.llm import llm_service


@dataclass
class SQLResponse:
    response: str
    sql: str | None = None
    rows: list[dict[str, Any]] | None = None
    error: str | None = None


class SQLService:
    def __init__(self) -> None:
        self.database_url = DATABASE_URL
        self.max_rows = SQL_SERVICE_MAX_ROWS
        self.enabled = SQL_SERVICE_ENABLED
        self.engine = create_engine(self.database_url, future=True)
        if STARTER_SQL_SEED_ENABLED:
            self.ensure_seed_data()

    def ensure_seed_data(self) -> None:
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    price REAL NOT NULL,
                    category TEXT
                )
                """
            )
            connection.exec_driver_sql(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    product_id INTEGER NOT NULL,
                    quantity INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

            users_count = connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one()
            if users_count == 0:
                connection.execute(
                    text("INSERT INTO users (id, name, email) VALUES (:id, :name, :email)"),
                    [
                        {"id": 1, "name": "Ava Carter", "email": "ava@example.com"},
                        {"id": 2, "name": "Noah Kim", "email": "noah@example.com"},
                        {"id": 3, "name": "Mia Singh", "email": "mia@example.com"},
                    ],
                )

            products_count = connection.execute(text("SELECT COUNT(*) FROM products")).scalar_one()
            if products_count == 0:
                connection.execute(
                    text("INSERT INTO products (id, name, price, category) VALUES (:id, :name, :price, :category)"),
                    [
                        {"id": 1, "name": "Notebook Pro", "price": 1299.0, "category": "laptops"},
                        {"id": 2, "name": "Noise-Cancel Headphones", "price": 249.0, "category": "audio"},
                        {"id": 3, "name": "4K Monitor", "price": 399.0, "category": "displays"},
                    ],
                )

            orders_count = connection.execute(text("SELECT COUNT(*) FROM orders")).scalar_one()
            if orders_count == 0:
                connection.execute(
                    text(
                        "INSERT INTO orders (id, user_id, product_id, quantity, status, created_at) "
                        "VALUES (:id, :user_id, :product_id, :quantity, :status, :created_at)"
                    ),
                    [
                        {
                            "id": 1,
                            "user_id": 1,
                            "product_id": 2,
                            "quantity": 1,
                            "status": "shipped",
                            "created_at": "2026-04-01",
                        },
                        {
                            "id": 2,
                            "user_id": 2,
                            "product_id": 1,
                            "quantity": 1,
                            "status": "processing",
                            "created_at": "2026-04-03",
                        },
                        {
                            "id": 3,
                            "user_id": 3,
                            "product_id": 3,
                            "quantity": 2,
                            "status": "delivered",
                            "created_at": "2026-04-05",
                        },
                    ],
                )

    def schema_summary(self) -> str:
        inspector = inspect(self.engine)
        tables = []
        for table_name in inspector.get_table_names():
            columns = inspector.get_columns(table_name)
            column_bits = [f"{column['name']}:{column['type']}" for column in columns]
            tables.append(f"{table_name}({', '.join(column_bits)})")
        return "\n".join(tables) if tables else "No tables found."

    def _table_names(self) -> list[str]:
        inspector = inspect(self.engine)
        return inspector.get_table_names()

    def _table_columns(self, table_name: str) -> list[str]:
        inspector = inspect(self.engine)
        return [column["name"] for column in inspector.get_columns(table_name)]

    def _user_text(self, messages: list[dict]) -> str:
        return " ".join(message.get("content", "") for message in messages).lower()

    def _target_table(self, user_text: str, tables: list[str]) -> str:
        for table_name in tables:
            if table_name.lower() in user_text:
                return table_name
        if "users" in tables:
            return "users"
        return tables[0]

    def _intent_projection(self, user_text: str) -> str:
        asks_name = any(token in user_text for token in [" name", "names", "user names", "name only"])
        asks_email = any(token in user_text for token in [" email", "emails", "email address"])

        if asks_name and asks_email:
            return "name_email"
        if asks_name:
            return "name"
        if asks_email:
            return "email"
        return "all"

    def _build_prompt(self, messages: list[dict], schema_text: str) -> list[dict]:
        system_prompt = (
            "You are a SQL assistant. Generate a single read-only SQL query for the user's request. "
            "Only use SELECT or WITH queries. Return JSON with keys sql and explanation. "
            "For text comparisons always use LOWER(column) = LOWER('value') or LIKE to handle case variations. "
            "If the user asks about multiple unrelated tables, use UNION ALL or a JOIN — do NOT generate two separate statements. "
            f"Database schema:\n{schema_text}"
        )
        prompt_messages = [{"role": "system", "content": system_prompt}]
        prompt_messages.extend(messages)
        return prompt_messages

    def _extract_sql(self, llm_text: str) -> str:
        # Bare JSON object
        try:
            data = json.loads(llm_text)
            sql = data.get("sql", "")
            if sql:
                return sql.strip()
        except Exception:
            pass

        # ```json fence wrapping a JSON object
        json_fence = re.search(r"```json\s*(.*?)\s*```", llm_text, re.IGNORECASE | re.DOTALL)
        if json_fence:
            try:
                data = json.loads(json_fence.group(1))
                sql = data.get("sql", "")
                if sql:
                    return sql.strip()
            except Exception:
                pass

        # ```sql fence
        sql_fence = re.search(r"```sql\s*(.*?)\s*```", llm_text, re.IGNORECASE | re.DOTALL)
        if sql_fence:
            return sql_fence.group(1).strip()

        return llm_text.strip()

    def _validate_sql(self, sql: str) -> None:
        normalized = sql.strip().lower()
        if not (normalized.startswith("select") or normalized.startswith("with")):
            raise ValueError("Only read-only SELECT/WITH queries are allowed")
        forbidden = [" insert ", " update ", " delete ", " drop ", " alter ", " create ", " replace "]
        padded = f" {normalized} "
        for token in forbidden:
            if token in padded:
                raise ValueError("Mutating SQL is not allowed")

    def _fallback_sql(self, messages: list[dict]) -> str:
        tables = self._table_names()
        if not tables:
            raise ValueError("No tables available for fallback SQL")

        user_text = self._user_text(messages)
        table_name = self._target_table(user_text, tables)
        columns = self._table_columns(table_name)
        projection = self._intent_projection(user_text)

        if projection == "name_email" and "name" in columns and "email" in columns:
            return f"SELECT name, email FROM {table_name} LIMIT {self.max_rows}"
        if projection == "name" and "name" in columns:
            return f"SELECT name FROM {table_name} LIMIT {self.max_rows}"
        if projection == "email" and "email" in columns:
            return f"SELECT email FROM {table_name} LIMIT {self.max_rows}"
        return f"SELECT * FROM {table_name} LIMIT {self.max_rows}"

    def _align_sql_with_intent(self, sql: str, messages: list[dict]) -> str:
        tables = self._table_names()
        if not tables:
            return sql

        # Never override JOIN, aggregate, subquery, or CTE — trust the LLM for complex SQL
        normalized_check = sql.strip().lower()
        complex_keywords = (r"\bjoin\b", r"\bgroup\s+by\b", r"\bcount\s*\(", r"\bsum\s*\(",
                            r"\bavg\s*\(", r"\bmin\s*\(", r"\bmax\s*\(", r"\bhaving\b",
                            r"\bunion\b", r"\bwith\b")
        if any(re.search(pat, normalized_check) for pat in complex_keywords):
            return sql

        user_text = self._user_text(messages)
        table_name = self._target_table(user_text, tables)
        columns = self._table_columns(table_name)
        projection = self._intent_projection(user_text)
        normalized = sql.strip().lower()

        if f"from {table_name.lower()}" not in normalized:
            return sql

        if projection == "name_email" and "name" in columns and "email" in columns:
            if normalized.startswith("select *"):
                return sql
            has_name = re.search(r"\bname\b", normalized) is not None
            has_email = re.search(r"\bemail\b", normalized) is not None
            if not (has_name and has_email):
                return f"SELECT name, email FROM {table_name} LIMIT {self.max_rows}"

        if projection == "name" and "name" in columns and not normalized.startswith("select *"):
            has_name = re.search(r"\bname\b", normalized) is not None
            if not has_name:
                return f"SELECT name FROM {table_name} LIMIT {self.max_rows}"

        if projection == "email" and "email" in columns and not normalized.startswith("select *"):
            has_email = re.search(r"\bemail\b", normalized) is not None
            if not has_email:
                return f"SELECT email FROM {table_name} LIMIT {self.max_rows}"

        return sql

    def _nl_summary(self, messages: list[dict], sql: str, rows: list[dict[str, Any]]) -> str:
        """Generate a natural language answer to the user's question from the query results."""
        if not rows:
            return "No results were found for your query."
        user_question = " ".join(m.get("content", "") for m in messages if m.get("role") == "user")
        result_preview = json.dumps(rows[:20], default=str)
        nl_messages = [
            {
                "role": "system",
                "content": (
                    "You are a data assistant. The user asked a question and a SQL query was run against the database. "
                    "Answer the user's question in plain, conversational natural language based on the query results. "
                    "Do not mention SQL, column names, or technical terms unless the user asked for them. "
                    "Be concise and direct."
                ),
            },
            {
                "role": "user",
                "content": f"Question: {user_question}\n\nQuery results (JSON): {result_preview}",
            },
        ]
        try:
            return llm_service.chat(nl_messages)
        except Exception:
            # Fall back to a plain readable summary if LLM call fails
            if len(rows) == 1:
                return ", ".join(f"{k}: {v}" for k, v in rows[0].items())
            lines = [", ".join(str(v) for v in row.values()) for row in rows[:10]]
            suffix = f" (and {len(rows) - 10} more)" if len(rows) > 10 else ""
            return "\n".join(lines) + suffix

    def _split_statements(self, sql: str) -> list[str]:
        """Split a semicolon-separated SQL string into individual statements."""
        parts = [s.strip() for s in sql.split(";") if s.strip()]
        return parts

    def _execute_statements(self, statements: list[str]) -> tuple[str, list[dict[str, Any]]]:
        """Execute one or more SELECT statements; return the last SQL run and combined rows."""
        all_rows: list[dict[str, Any]] = []
        last_sql = statements[-1]
        with self.engine.connect() as connection:
            for stmt in statements:
                self._validate_sql(stmt)
                result = connection.execute(text(stmt))
                batch = [dict(row._mapping) for row in result.fetchmany(self.max_rows)]
                all_rows.extend(batch)
        return last_sql, all_rows

    def chat(self, messages: list[dict]) -> SQLResponse:
        if not self.enabled:
            return SQLResponse(response="SQL service is disabled in configuration.")

        schema_text = self.schema_summary()
        llm_messages = self._build_prompt(messages, schema_text)
        sql = None

        try:
            llm_text = llm_service.chat(llm_messages)
            candidate_sql = self._extract_sql(llm_text)
            self._validate_sql(candidate_sql.split(";")[0].strip())  # validate first statement
            sql = self._align_sql_with_intent(candidate_sql, messages)
        except Exception:
            sql = self._fallback_sql(messages)

        statements = self._split_statements(sql)
        last_sql, rows = self._execute_statements(statements)

        summary = self._nl_summary(messages, last_sql if len(statements) == 1 else sql, rows)
        return SQLResponse(response=summary, sql=sql, rows=rows)


sql_service = SQLService()
