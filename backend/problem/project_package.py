"""Portable teacher package format for multi-file engineering problems."""

import io
import json
import re
import stat
import zipfile
from pathlib import PurePosixPath

MAX_ARCHIVE_BYTES = 8 * 1024 * 1024
MAX_UNPACKED_BYTES = 32 * 1024 * 1024
MAX_PUBLIC_BYTES = 1024 * 1024
SYSTEM_PACKAGE = re.compile(r"^[a-z0-9][a-z0-9+.-]{0,79}$")
PYTHON_PACKAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,79}(?:==[A-Za-z0-9._+-]{1,40})?$")


class ProjectPackageError(ValueError):
    pass


def safe_name(name):
    path = PurePosixPath(name)
    if (not name or "\\" in name or path.is_absolute() or
            any(part in ("", ".", "..") for part in name.split("/")) or
            len(name) > 256):
        raise ProjectPackageError(f"非法文件路径: {name}")
    return str(path)


# 与编辑器、Agent 和判题器共用的题包约定。
MAX_FILES = 100
MAX_DELTA = 200_000
RESERVED = {"private", "fixtures", "materials", "project.json", "statement.md", "public-tests.json"}


def editable_path(path):
    if (not isinstance(path, str) or not path or len(path) > 110 or ":" in path
            or any(ord(c) < 32 for c in path) or path.split("/")[0].casefold() in RESERVED):
        raise ProjectPackageError("请使用工作区内的相对路径，不能覆盖系统目录")
    if safe_name(path) != path or path != path.strip():
        raise ProjectPackageError("文件路径无效")
    return path


def validate_delta(public, changes, allow_new):
    if not isinstance(changes, dict) or len(changes) > MAX_FILES:
        raise ProjectPackageError("一次最多修改 100 个文件")
    paths = {name.casefold(): name for name in public}
    for path, value in changes.items():
        editable_path(path)
        if not isinstance(value, str) or "\x00" in value:
            raise ProjectPackageError("仅支持 UTF-8 文本源码")
        if path not in public and not allow_new:
            raise ProjectPackageError("本题不允许新建文件")
        if paths.setdefault(path.casefold(), path) != path:
            raise ProjectPackageError("文件路径不能仅大小写不同")
    if any(str(parent) in paths for path in paths for parent in PurePosixPath(path).parents):
        raise ProjectPackageError("文件和目录重名")
    if len(json.dumps({"files": changes}, ensure_ascii=False).encode()) > MAX_DELTA:
        raise ProjectPackageError("提交差量超过 200 KB，请减小改动")
    return changes


def read_cases(archive, name):
    if archive.getinfo(name).file_size > 128 * 1024:
        raise ProjectPackageError(f"{name} 不能超过 128 KB")
    try:
        cases = json.loads(archive.read(name))
    except ValueError as exc:
        raise ProjectPackageError(f"{name} 不是有效 JSON") from exc
    if not isinstance(cases, list) or not 1 <= len(cases) <= 12:
        raise ProjectPackageError(f"{name} 需要 1 至 12 个测试用例")
    for item in cases:
        if (not isinstance(item, dict) or not isinstance(item.get("input"), str)
                or not isinstance(item.get("expected"), str)
                or len(item["expected"].encode()) > 8192
                or not isinstance(item.get("name", ""), str) or len(item.get("name", "")) > 64):
            raise ProjectPackageError(f"{name} 每项需包含字符串 input 和 expected，输出最多 8 KB")
    return cases


def bundle_options(bundle):
    """只投影公开选项和资源索引。兼容历史无归档的题目。"""
    if not bundle.archive or not zipfile.is_zipfile(io.BytesIO(bytes(bundle.archive))):
        return {"allowNewFiles": False, "materials": [], "fixtures": [], "publicTests": False}
    with zipfile.ZipFile(io.BytesIO(bytes(bundle.archive))) as archive:
        config = json.loads(archive.read("project.json"))
        options = {"allowNewFiles": config.get("allowNewFiles") is True,
                   "publicTests": "public-tests.json" in archive.namelist()}
        for group in ("materials", "fixtures"):
            options[group] = [
                {"id": i, "name": info.filename[len(group)+1:], "size": info.file_size}
                for i, info in enumerate(archive.infolist())
                if info.filename.startswith(group + "/") and not info.is_dir()
            ]
        return options


def fixture_files(bundle):
    if not bundle.archive or not zipfile.is_zipfile(io.BytesIO(bytes(bundle.archive))):
        return {}
    with zipfile.ZipFile(io.BytesIO(bytes(bundle.archive))) as archive:
        return {p: archive.read(p) for p in archive.namelist()
                if p.startswith("fixtures/") and not p.endswith("/")}


def parse_package(raw):
    try:
        return _parse_package(raw)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError, RuntimeError,
            UnicodeError, RecursionError) as exc:
        raise ProjectPackageError("题包损坏、编码异常或压缩方式不受支持") from exc


def _parse_package(raw):
    """Validate ZIP and return (metadata, public text files)."""
    if not raw or len(raw) > MAX_ARCHIVE_BYTES:
        raise ProjectPackageError("工程题 ZIP 必须非空且不超过 8 MB")
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except (OSError, zipfile.BadZipFile) as exc:
        raise ProjectPackageError("工程题 ZIP 无法读取") from exc
    with archive:
        for entry in archive.infolist():
            if entry.is_dir():
                safe_name(entry.filename[:-1])
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > 512:
            raise ProjectPackageError("工程题文件过多（上限 512）")
        names = set()
        public = {}
        total = 0
        public_total = 0
        group_sizes = {"materials": 0, "fixtures": 0}
        for info in infos:
            name = safe_name(info.filename)
            if info.flag_bits & 1:
                raise ProjectPackageError("不接受加密文件")
            if name in names:
                raise ProjectPackageError(f"重复文件: {name}")
            names.add(name)
            if stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK:
                raise ProjectPackageError("不允许符号链接")
            total += info.file_size
            if total > MAX_UNPACKED_BYTES:
                raise ProjectPackageError("解压后文件过大（上限 32 MB）")
            if name.startswith("public/"):
                public_total += info.file_size
                if public_total > MAX_PUBLIC_BYTES:
                    raise ProjectPackageError("公开代码过大（上限 1 MB）")
                relative = editable_path(name[len("public/"):])
                if not relative or len(relative) > 110:
                    raise ProjectPackageError("公开文件路径无效或过长")
                try:
                    public[relative] = archive.read(info).decode("utf-8")
                    if "\x00" in public[relative]:
                        raise ProjectPackageError("公开代码不能包含二进制内容")
                except UnicodeDecodeError as exc:
                    raise ProjectPackageError("公开文件必须是 UTF-8 文本") from exc
            elif name.startswith(("materials/", "fixtures/")):
                group = name.split("/")[0]
                group_sizes[group] += info.file_size
                if group_sizes[group] > 16 * 1024 * 1024:
                    raise ProjectPackageError(f"{group} 解压后不能超过 16 MB")
                if any(ord(c) < 32 for c in name) or ":" in name:
                    raise ProjectPackageError("资料或资源路径无效")
            elif not name.startswith("private/") and name not in ("project.json", "statement.md", "public-tests.json"):
                raise ProjectPackageError(f"未知位置 {name}，请直接压缩题包内容，勿多套一层目录")
        if "project.json" not in names or not public or not any(
            name.startswith("private/") for name in names
        ):
            raise ProjectPackageError("需要 project.json、public/ 和 private/ 文件")
        validate_delta(public, {}, False)
        if any(str(parent) in names for path in names for parent in PurePosixPath(path).parents):
            raise ProjectPackageError("题包内文件和目录重名")
        if archive.getinfo("project.json").file_size > 1024 * 1024:
            raise ProjectPackageError("project.json 不能超过 1 MB，请拆分题面和资料")
        if archive.testzip():
            raise ProjectPackageError("ZIP 文件校验失败")
        try:
            config = json.loads(archive.read("project.json"))
        except ValueError as exc:
            raise ProjectPackageError("project.json 不是有效 JSON") from exc
        if not isinstance(config, dict) or type(config.get("allowNewFiles", False)) is not bool:
            raise ProjectPackageError("project.json 必须是对象，allowNewFiles 必须为布尔值")
        selfcheck_names = [name for name in names if name.startswith("private/selfcheck/")]
        if selfcheck_names:
            if len(selfcheck_names) > 100 or sum(
                archive.getinfo(name).file_size for name in selfcheck_names
            ) > 200_000:
                raise ProjectPackageError("参考提交最多 100 个文件、200 KB")
            reference = {}
            for name in selfcheck_names:
                try:
                    reference[name[len("private/selfcheck/"):]] = archive.read(name).decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ProjectPackageError("参考提交必须是 UTF-8 文本") from exc
            validate_delta(public, reference, config.get("allowNewFiles", False))
        title = config.get("title")
        description = config.get("description")
        if "statement.md" in names:
            if archive.getinfo("statement.md").file_size > 256 * 1024:
                raise ProjectPackageError("题面不能超过 256 KB")
            try:
                description = archive.read("statement.md").decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ProjectPackageError("statement.md 必须是 UTF-8 文本") from exc
        runtime = config.get("runtime")
        command = config.get("graderCommand")
        if "graderCommand" in config and command is None:
            raise ProjectPackageError("请删除空的 graderCommand")
        run = config.get("runCommand")
        if "public-tests.json" in names:
            read_cases(archive, "public-tests.json")
            if not run:
                raise ProjectPackageError("使用公开测试需要 runCommand")
        if run is not None and (not isinstance(run, list) or not 1 <= len(run) <= 24
                                or any(not isinstance(a, str) or not 1 <= len(a) <= 256 or "\x00" in a for a in run)):
            raise ProjectPackageError("runCommand 需要可执行文件和参数组成的数组")
        if command is None and run:
            if "private/tests.json" not in names:
                raise ProjectPackageError("独立判题需要 private/tests.json")
            read_cases(archive, "private/tests.json")
            command = run
        max_score = config.get("maxScore", 100)
        environment = config.get("environment")
        has_dockerfile = "private/Dockerfile" in names
        if has_dockerfile:
            if environment is not None:
                raise ProjectPackageError("已有 private/Dockerfile，不必再填写 environment")
            if archive.getinfo("private/Dockerfile").file_size > 64 * 1024:
                raise ProjectPackageError("Dockerfile 不能超过 64 KB")
            environment = {"dockerfile": True}
        if environment is not None:
            if not isinstance(environment, dict) or set(environment) - {"systemPackages", "pythonPackages", "dockerfile"}:
                raise ProjectPackageError("environment 只能包含 systemPackages 和 pythonPackages")
            if has_dockerfile:
                environment = {"dockerfile": True}
            else:
                if "dockerfile" in environment:
                    raise ProjectPackageError("Dockerfile 模式需提供 private/Dockerfile")
                for key, pattern in (("systemPackages", SYSTEM_PACKAGE), ("pythonPackages", PYTHON_PACKAGE)):
                    packages = environment.get(key, [])
                    if (not isinstance(packages, list) or len(packages) > 30 or
                            any(not isinstance(value, str) or not pattern.fullmatch(value)
                                for value in packages)):
                        raise ProjectPackageError(f"{key} 必须是最多 30 个安全包名的数组")
                environment = {
                    "systemPackages": sorted(set(environment.get("systemPackages", []))),
                    "pythonPackages": sorted(set(environment.get("pythonPackages", []))),
                }
        if not isinstance(config.get("language", "c"), str) or not isinstance(config.get("difficulty", "hard"), str):
            raise ProjectPackageError("language 和 difficulty 必须是字符串")
        if not isinstance(title, str) or not title.strip() or len(title) > 128:
            raise ProjectPackageError("title 必须是 1–128 字符")
        if not isinstance(description, str) or not description.strip() or len(description.encode()) > 256 * 1024:
            raise ProjectPackageError("请提供非空且不超过 256 KB 的 statement.md 或 description")
        if environment is None and (not isinstance(runtime, str) or not runtime or len(runtime) > 64):
            raise ProjectPackageError("runtime 无效")
        if environment is not None and runtime not in (None, ""):
            raise ProjectPackageError("environment 和 runtime 只能选择一种")
        if environment is not None and not selfcheck_names:
            raise ProjectPackageError("自动准备环境的题包需有 private/selfcheck/ 参考提交")
        if has_dockerfile and "private/build/Dockerfile" in names:
            raise ProjectPackageError("private/build/ 中不能再放 Dockerfile")
        if (not isinstance(command, list) or not command or len(command) > 24 or
                any(not isinstance(part, str) or not part or len(part) > 256 for part in command)):
            raise ProjectPackageError("请提供 runCommand 或 graderCommand 非空参数数组")
        if type(max_score) is not int or not 1 <= max_score <= 1000:
            raise ProjectPackageError("maxScore 需在 1–1000 之间")
        minimum = config.get("selfCheckMinScore", 1)
        if type(minimum) not in (int, float) or not 0 < minimum <= max_score:
            raise ProjectPackageError("selfCheckMinScore 需大于 0 且不超过满分")
        metadata = {
            "title": title.strip(), "description": description,
            "runtime": runtime or "managed", "environment": environment,
            "grader_command": command,
            "max_score": max_score,
            "self_check_min_score": minimum,
            "difficulty": config.get("difficulty", "hard"),
            "language": config.get("language", "c"),
        }
        return metadata, public
