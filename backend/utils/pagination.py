# -*- coding: utf-8 -*-
"""统一的列表分页参数与响应结构。"""
import math

DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 50


def _positive_int(value, default):
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def page_params(query_params, default_page_size=DEFAULT_PAGE_SIZE,
                max_page_size=MAX_PAGE_SIZE):
    """从 query params 读取 page / pageSize，并限制在合理范围内。"""
    page = _positive_int(query_params.get("page"), 1)
    page_size = _positive_int(
        query_params.get("pageSize") or query_params.get("page_size"),
        default_page_size,
    )
    page_size = min(page_size, max_page_size)
    return page, page_size


def pagination_payload(page, page_size, total):
    """与前端 Pagination 组件一致的 camelCase 分页信息。"""
    page_count = max(1, math.ceil(total / page_size)) if total else 1
    return {
        "page": page,
        "pageSize": page_size,
        "total": total,
        "pageCount": page_count,
        "hasPrevious": page > 1,
        "hasNext": page < page_count,
    }


def paginate(queryset, page, page_size):
    """对 queryset 做切片，返回 (items, pagination)。"""
    total = queryset.count()
    start = (page - 1) * page_size
    items = list(queryset[start:start + page_size])
    return items, pagination_payload(page, page_size, total)
