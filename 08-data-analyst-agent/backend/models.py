from pydantic import BaseModel, Field
from typing import Optional, Any
from enum import Enum


class QueryRequest(BaseModel):
    question: str = Field(..., description="Natural language question about the data")
    table_name: Optional[str] = Field(None, description="Specific table to query; auto-detected if omitted")


class QueryResponse(BaseModel):
    question: str
    sql: str
    results: list[dict[str, Any]]
    columns: list[str]
    row_count: int
    explanation: str
    chart: Optional["ChartSpec"] = None
    error: Optional[str] = None


class ChartType(str, Enum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    SCATTER = "scatter"
    HISTOGRAM = "histogram"
    TABLE = "table"


class ChartSpec(BaseModel):
    chart_type: ChartType
    title: str
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    labels: Optional[list[str]] = None
    values: Optional[list[float]] = None
    raw_data: Optional[list[dict[str, Any]]] = None


class TableInfo(BaseModel):
    table_name: str
    columns: list[dict[str, str]]
    row_count: int
    sample_rows: list[dict[str, Any]]
    ddl: str
