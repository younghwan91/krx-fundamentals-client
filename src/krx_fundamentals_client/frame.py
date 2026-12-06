"""모델을 pandas DataFrame 으로 — ``pip install "krx-fundamentals-client[pandas]"`` 가 필요하다."""

from __future__ import annotations

from collections.abc import Sequence
from enum import Enum
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    import pandas


def to_dataframe(items: BaseModel | Sequence[BaseModel]) -> pandas.DataFrame:
    """모델 하나 또는 리스트를 DataFrame 으로 바꾼다. 행 = 모델 하나, 열 = 모델 필드.

    enum(``Market``·``ReportType``)은 값 문자열로, 없는 값(``None``)은 결측으로 들어간다.

    Args:
        items: 모델 하나 또는 모델 목록.

    Returns:
        모델 필드를 열로 둔 DataFrame. 빈 리스트는 빈 DataFrame.

    Raises:
        ImportError: pandas 가 설치되어 있지 않을 때.
    """
    try:
        import pandas as pd
    except ImportError as e:
        raise ImportError(
            'to_dataframe 에는 pandas 가 필요합니다: pip install "krx-fundamentals-client[pandas]"'
        ) from e
    rows = [items] if isinstance(items, BaseModel) else list(items)
    records = [
        {k: v.value if isinstance(v, Enum) else v for k, v in row.model_dump().items()}
        for row in rows
    ]
    return pd.DataFrame.from_records(records)
