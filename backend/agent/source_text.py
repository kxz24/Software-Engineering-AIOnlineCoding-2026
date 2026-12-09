"""Observed text fragments and conservative display-only quotation comparison."""
import json
import re
import textwrap


def read_fragments(result):
    """Decode only actually returned source; a cut JSON excerpt is not a source file."""
    try:
        data = json.loads(result) if isinstance(result, str) else result
        if not isinstance(data, dict) or data.get("ok") is not True:
            return []
        return [{"path": f.get("path"), "revision": f.get("revision"),
                 "offset": f.get("offset", 0), "text": f["content"],
                 "contentTruncated": bool(f.get("truncated")), "sourceType": "observed_read"}
                for f in data.get("files", []) if isinstance(f, dict)
                and isinstance(f.get("content"), str)]
    except (ValueError, TypeError):
        return []


def source_texts(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [part if isinstance(part, str) else part.get("text", "")
                for part in value if isinstance(part, (str, dict))]
    return []


def bounded_fragments(fragments, limit=24000):
    selected = []
    remaining = limit
    for item in reversed(fragments):
        part = {"text": item} if isinstance(item, str) else dict(item)
        text = part.get("text", "")
        if not isinstance(text, str) or not text or remaining <= 0:
            continue
        part["text"] = text[:remaining]
        part["contentTruncated"] = part.get("contentTruncated", False) or len(text) > remaining
        selected.append(part)
        remaining -= len(part["text"])
    return list(reversed(selected))


def _display_line(line):
    """Collapse horizontal alignment outside literals, preserving indentation."""
    prefix = re.match(r"[ \t]*", line).group(0)
    result, i = [prefix], len(prefix)
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line) and line[i + 1].isspace():
            return line  # Escaped whitespace may be part of an unquoted literal.
        if ch in " \t":
            end = i + 1
            while end < len(line) and line[end] in " \t":
                end += 1
            result.append(" "); i = end
        elif ch in "'\"`[/":
            # Strings, regex delimiters and character classes keep exact bytes.
            # Unknown/unclosed constructs conservatively keep the original line.
            closing = "]" if ch == "[" else ch
            end, escaped = i + 1, False
            while end < len(line):
                if not escaped and line[end] == closing:
                    break
                if not escaped and line[end] == "\\":
                    escaped = True
                else:
                    escaped = False
                end += 1
            if end == len(line):
                return line
            result.append(line[i:end + 1]); i = end + 1
        else:
            result.append(ch); i += 1
    return "".join(result).rstrip(" \t")


def _display_form(text):
    if any(marker in text for marker in ("'''", '"""', "/*", "*/")):
        return None  # Multiline literal/comment syntax needs its own parser.
    return "\n".join(_display_line(line) for line in textwrap.dedent(text).splitlines())


def quoted_from(quote, sources):
    quote = quote.strip("\r\n")
    if not quote.strip():
        return False
    for source in source_texts(sources):
        if quote.strip() in source:
            return True
        candidate = _display_form(quote)
        if candidate is None:
            continue
        lines = source.splitlines()
        length = len(quote.splitlines())
        # Match one contiguous observed fragment, never stitch separate reads.
        for start in range(len(lines) - length + 1):
            if _display_form("\n".join(lines[start:start + length])) == candidate:
                return True
    return False
