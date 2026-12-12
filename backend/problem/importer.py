# -*- coding: utf-8 -*-
"""测试用例批量导入：支持 CSV / TSV / JSON。

CSV 需要表头，兼容中英文列名，例如：
    name,input,expected,isSample
    隐藏 1,"1 2",3,false
    隐藏 2,"-5 7",2,false

字段值可能包含换行，使用标准 CSV 引号包裹即可。导入默认按隐藏用例处理，
isSample=true / 是否样例=是 时作为公开样例。
"""
import csv
import io
import json

MAX_SAMPLES = 500
MAX_IMPORT_BYTES = 20 * 1024 * 1024

_ALIASES = {
    "name": {"name", "名称", "用例名称", "case", "title"},
    "input": {"input", "输入", "stdin", "inputdata", "input_data"},
    "expected": {"expected", "expectedoutput", "expected_output", "output", "期望输出", "输出"},
    "isSample": {"issample", "is_sample", "是否样例", "样例", "sample"},
}


class SampleImportError(Exception):
    """导入文件格式错误。"""


def _norm_key(value):
    return str(value or "").strip().lower()


def _header_map(fieldnames):
    mapping = {}
    for raw in fieldnames or []:
        key = _norm_key(raw)
        for field, aliases in _ALIASES.items():
            if key in aliases:
                mapping[field] = raw
                break
    return mapping


def _is_true(value):
    return _norm_key(value) in {"1", "true", "yes", "y", "样例", "是", "公开"}


def _normalize_row(row, counters):
    """把一行/一个对象整理成前端 SamplePayload。"""
    name = str(row.get("name") or "").strip()
    input_data = str(row.get("input") or "")
    expected = str(row.get("expected") or "")
    is_sample = bool(row.get("isSample"))
    if not name:
        if is_sample:
            counters["sample"] += 1
            name = f"样例 {counters['sample']}"
        else:
            counters["hidden"] += 1
            name = f"隐藏 {counters['hidden']}"
    if len(name) > 64:
        name = name[:64]
    return {
        "name": name,
        "input": input_data,
        "expected": expected,
        "isSample": is_sample,
    }


def _parse_csv(text, delimiter=","):
    try:
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        fieldnames = reader.fieldnames
    except csv.Error as exc:
        raise SampleImportError(f"CSV 解析失败: {exc}") from exc
    if not fieldnames:
        raise SampleImportError("CSV 为空或缺少表头")

    mapping = _header_map(fieldnames)
    if "input" not in mapping or "expected" not in mapping:
        raise SampleImportError(
            "CSV 表头需要包含 input 与 expected（兼容中文：输入 / 期望输出）"
        )

    counters = {"sample": 0, "hidden": 0}
    samples = []
    try:
        for index, row in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in row.values()):
                continue
            normalized = {
                "name": row.get(mapping.get("name", "")) if mapping.get("name") else "",
                "input": row.get(mapping["input"]),
                "expected": row.get(mapping["expected"]),
                "isSample": (
                    _is_true(row.get(mapping["isSample"]))
                    if mapping.get("isSample") else False
                ),
            }
            samples.append(_normalize_row(normalized, counters))
    except csv.Error as exc:
        raise SampleImportError(f"CSV 解析失败: {exc}") from exc

    return samples


def _get_value(item, *keys):
    for key in keys:
        if key in item:
            return item[key]
    return None


def _parse_json(text):
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise SampleImportError(f"JSON 解析失败: {exc}") from exc

    if isinstance(data, dict):
        data = data.get("samples") or data.get("cases") or [data]
    if not isinstance(data, list):
        raise SampleImportError("JSON 需要是数组，或包含 samples / cases 数组的对象")

    counters = {"sample": 0, "hidden": 0}
    samples = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict):
            raise SampleImportError(f"第 {index} 个用例不是对象")
        samples.append(_normalize_row({
            "name": _get_value(item, "name", "名称", "title", "case"),
            "input": _get_value(item, "input", "输入", "stdin", "inputData", "input_data"),
            "expected": _get_value(item, "expected", "expectedOutput", "expected_output",
                                  "output", "期望输出", "输出"),
            "isSample": _is_true(_get_value(item, "isSample", "is_sample", "是否样例", "样例")),
        }, counters))
    return samples


def _decode(upload):
    raw = upload.read()
    if len(raw) > MAX_IMPORT_BYTES:
        raise SampleImportError("文件过大（上限 20 MB）")
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise SampleImportError("无法识别文件编码，请保存为 UTF-8")


def parse_sample_upload(upload, file_format=None):
    """解析上传文件，返回 (samples, format)。"""
    text = _decode(upload)
    name = str(getattr(upload, "name", "") or "")
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    fmt = (file_format or "").strip().lower()
    if not fmt:
        if suffix == "json" or text.lstrip().startswith(("[", "{")):
            fmt = "json"
        elif suffix == "tsv":
            fmt = "tsv"
        else:
            fmt = "csv"

    if fmt == "json":
        samples = _parse_json(text)
    elif fmt in ("tsv", "tab"):
        samples = _parse_csv(text, delimiter="\t")
    else:
        samples = _parse_csv(text, delimiter=",")

    if not samples:
        raise SampleImportError("文件中没有可导入的用例")
    if len(samples) > MAX_SAMPLES:
        raise SampleImportError(f"用例数量过多（单次最多 {MAX_SAMPLES} 条）")
    return samples, fmt


def _signature(input_value, expected_value):
    """用例去重指纹：忽略换行风格和首尾空白。"""
    def normalize(value):
        return str(value if value is not None else "").replace(
            "\r\n", "\n"
        ).replace("\r", "\n").strip()

    return normalize(input_value), normalize(expected_value)


def detect_duplicates(samples, existing_samples=None):
    """
    检测导入文件内部重复，以及与题目已有用例重复。

    返回 (duplicates, unique_count)。duplicates 中 index 是在 samples 里的下标，
    reason 为 file（文件内重复）或 existing（与题库已有用例重复）。
    """
    existing_map = {}
    for index, item in enumerate(existing_samples or []):
        if isinstance(item, dict):
            input_value = item.get("input", item.get("input_data", ""))
            expected_value = item.get("expected", item.get("expected_output", ""))
            name = item.get("name", "")
        else:
            input_value = getattr(item, "input_data", "")
            expected_value = getattr(item, "expected_output", "")
            name = getattr(item, "name", "")
        existing_map.setdefault(_signature(input_value, expected_value), {
            "name": name or f"已有用例 {index + 1}",
            "index": index,
        })

    seen = {}
    duplicates = []
    for index, sample in enumerate(samples):
        signature = _signature(sample.get("input"), sample.get("expected"))
        if signature in existing_map:
            duplicates.append({
                "index": index,
                "name": sample.get("name", ""),
                "reason": "existing",
                "duplicateOf": existing_map[signature]["name"],
            })
            continue
        if signature in seen:
            duplicates.append({
                "index": index,
                "name": sample.get("name", ""),
                "reason": "file",
                "duplicateOf": seen[signature],
            })
            continue
        seen[signature] = sample.get("name", "")
    return duplicates, len(samples) - len(duplicates)
