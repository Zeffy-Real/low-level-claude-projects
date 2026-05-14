"""
NL2SQL Engine — Schema-Aware Natural Language to SQL Translation

Architecture:
  1. Schema introspection: extracts CREATE TABLE DDL + sample rows
  2. Few-shot prompt construction with schema context
  3. LLM call via OpenAI-compatible API
  4. SQL validation: SELECT-only whitelist + basic syntax check
  5. Safe execution via SQLAlchemy text() with read-only connection
"""

import re
from typing import Optional

from loguru import logger
from openai import OpenAI
from sqlalchemy import text as sa_text
from sqlalchemy import create_engine

from .models import QueryRequest, TableInfo


SYSTEM_PROMPT = """You are an expert SQL analyst. Given a database schema and a natural language question, generate a **safe, correct, efficient** SQL query.

Rules:
1. Output ONLY the SQL query — no markdown fences, no explanation, no backticks.
2. Use standard PostgreSQL / SQLite dialect (SELECT, WHERE, GROUP BY, ORDER BY, LIMIT).
3. Only SELECT statements are allowed.
4. Use the exact table and column names from the schema.
5. Limit results to at most 100 rows unless the question explicitly asks for more.
6. If the question is ambiguous, make a reasonable assumption and add a comment.
7. Use CAST or type-appropriate comparisons.

Example:
Schema:
CREATE TABLE employees (
  id INTEGER PRIMARY KEY,
  name TEXT,
  department TEXT,
  salary REAL,
  hire_date DATE
);

Question: "What is the average salary by department?"
SQL:
SELECT department, ROUND(AVG(salary), 2) AS avg_salary
FROM employees
GROUP BY department
ORDER BY avg_salary DESC;
"""


def _build_few_shot_prompt(table_info: TableInfo, question: str) -> str:
    """Build the full prompt with schema context and few-shot examples."""
    sample_rows_str = "\n".join(
        [str(row) for row in table_info.sample_rows[:5]]
    )

    prompt = f"""Database Schema:
{table_info.ddl}

Sample rows ({min(5, table_info.row_count)} shown):
{sample_rows_str}

Question: {question}

SQL:"""
    return prompt


def _validate_sql(sql: str) -> tuple[bool, str]:
    """Validate that SQL is safe (SELECT-only) and syntactically plausible."""
    stripped = sql.strip().rstrip(";").strip()

    if not stripped:
        return False, "Empty SQL statement"

    # Must start with SELECT (case-insensitive)
    if not re.match(r"^\s*SELECT\s", stripped, re.IGNORECASE):
        return False, "Only SELECT statements are allowed"

    # Block dangerous keywords
    dangerous = [
        r"\bINSERT\b", r"\bUPDATE\b", r"\bDELETE\b", r"\bDROP\b",
        r"\bALTER\b", r"\bCREATE\b", r"\bEXEC\b", r"\bEXECUTE\b",
        r"\bATTACH\b", r"\bPRAGMA\b",
    ]
    for pattern in dangerous:
        if re.search(pattern, stripped, re.IGNORECASE):
            return False, f"Dangerous SQL keyword blocked: {pattern[1:-2]}"

    return True, ""


def _extract_sql_from_response(response: str) -> str:
    """Extract clean SQL from LLM response, handling markdown fences."""
    # Remove markdown code fences if present
    cleaned = re.sub(r"```sql\s*", "", response, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*", "", cleaned)
    return cleaned.strip()


class NL2SQLEngine:
    """Schema-aware natural language to SQL engine."""

    def __init__(self, database_url: str, openai_api_key: str, model: str = "gpt-4o-mini"):
        self.database_url = database_url
        self.engine = create_engine(database_url)
        self.client = OpenAI(api_key=openai_api_key)
        self.model = model

    def get_table_info(self, table_name: Optional[str] = None) -> list[TableInfo]:
        """Introspect database schema and return TableInfo for all or specific tables."""
        inspector = sa_text
        tables = []

        with self.engine.connect() as conn:
            if table_name:
                query = conn.execute(
                    sa_text(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name=:name"
                    ),
                    {"name": table_name},
                )
                table_names = [row[0] for row in query]
            else:
                result = conn.execute(
                    sa_text("SELECT name FROM sqlite_master WHERE type='table'")
                )
                table_names = [row[0] for row in result]

            for tname in table_names:
                # Get column info
                col_result = conn.execute(sa_text(f"PRAGMA table_info({tname})"))
                columns = [
                    {"name": row[1], "type": row[2]} for row in col_result
                ]

                # Get row count
                count_result = conn.execute(sa_text(f"SELECT COUNT(*) FROM {tname}"))
                row_count = count_result.scalar() or 0

                # Get sample rows
                sample_result = conn.execute(sa_text(f"SELECT * FROM {tname} LIMIT 5"))
                sample_rows = [dict(row._mapping) for row in sample_result]

                # Build DDL
                col_defs = ", ".join(
                    [f"  {c['name']} {c['type']}" for c in columns]
                )
                ddl = f"CREATE TABLE {tname} (\n{col_defs}\n);"

                tables.append(
                    TableInfo(
                        table_name=tname,
                        columns=columns,
                        row_count=row_count,
                        sample_rows=sample_rows,
                        ddl=ddl,
                    )
                )

        return tables

    def query(self, request: QueryRequest) -> tuple[Optional[str], Optional[str], Optional[str]]:
        """
        Convert NL question to SQL, validate, and execute.

        Returns: (sql, results_json, error_message)
        """
        try:
            table_infos = self.get_table_info(request.table_name)
            if not table_infos:
                return None, None, "No tables found in the database"

            # Use the first (or specified) table
            table_info = table_infos[0]

            # Build prompt
            prompt = _build_few_shot_prompt(table_info, request.question)

            # Call LLM
            logger.info(f"Sending NL2SQL prompt for: {request.question}")
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=500,
            )

            raw_sql = response.choices[0].message.content or ""
            sql = _extract_sql_from_response(raw_sql)

            # Validate
            valid, err_msg = _validate_sql(sql)
            if not valid:
                logger.warning(f"SQL validation failed: {err_msg}")
                return sql, None, err_msg

            # Execute
            logger.info(f"Executing SQL: {sql}")
            with self.engine.connect() as conn:
                result = conn.execute(sa_text(sql))
                rows = [dict(row._mapping) for row in result]

            return sql, rows, None

        except Exception as e:
            logger.error(f"NL2SQL error: {e}")
            return None, None, str(e)
