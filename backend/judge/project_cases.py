"""标准输入输出工程题。评分进程保存答案，每个用例使用全新的学生容器。"""
import io
import json
import tarfile
import time
import zipfile

from django.conf import settings
from requests.exceptions import ConnectionError, ReadTimeout

from problem.project_package import fixture_files, read_cases, validate_delta
from .sandbox import SandboxError, _docker_client


def _source(files, fixtures, stdin):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        def add(path, content):
            item = tarfile.TarInfo(path)
            item.size = len(content)
            item.mode = 0o444
            tar.addfile(item, io.BytesIO(content))
        for path, text in files.items():
            add("src/" + path, text.encode())
        for path, content in fixtures.items():
            add("src/" + path, content)
        add("stdin", stdin.encode())
        add("ready", b"")
    return data.getvalue()


def _execute(image, command, data):
    from docker.types import LogConfig
    client = _docker_client()
    volume = client.volumes.create()
    container = None
    try:
        container = client.containers.create(
            image=image, entrypoint=["/bin/sh", "-c"],
            command=['while [ ! -f /data/ready ]; do sleep 0.05; done; '
                     'cd /data/src || exit 1; exec "$@" </data/stdin', 'run', *command],
            network_mode="none", read_only=True, cap_drop=["ALL"], user="65534:65534",
            security_opt=["no-new-privileges"], init=True, mem_limit="384m",
            pids_limit=64, nano_cpus=1_000_000_000, tmpfs={"/tmp": "rw,exec,size=96m,mode=1777"},
            volumes={volume.name: {"bind": "/data", "mode": "rw"}},
            log_config=LogConfig(type="json-file", config={"max-size": "1m", "max-file": "1"}),
            environment={"HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1"}, detach=True)
        container.start()
        container.put_archive("/data", data)
        start = time.monotonic()
        try:
            status = container.wait(timeout=5)["StatusCode"]
        except (ReadTimeout, ConnectionError):
            if time.monotonic() - start < 4.9:
                raise
            return "time_limit_exceeded", "", "运行超时", 5000
        elapsed = int((time.monotonic() - start) * 1000)
        out = container.logs(stdout=True, stderr=False)
        err = container.logs(stdout=False, stderr=True)[:2048].decode(errors="replace")
        verdict = "runtime_error" if status else "output_limit_exceeded" if len(out) > 8192 else ""
        return verdict, out[:8192].decode(errors="replace"), err, elapsed
    finally:
        try:
            if container:
                container.remove(force=True)
        finally:
            volume.remove(force=True)


def run_bundle_cases(bundle, files, *, preview=False):
    image = bundle.prepared_image or settings.PROJECT_JUDGE_RUNTIMES.get(bundle.runtime)
    if not image:
        raise SandboxError("本题尚未配置运行环境")
    with zipfile.ZipFile(io.BytesIO(bytes(bundle.archive))) as archive:
        config = json.loads(archive.read("project.json"))
        cases = read_cases(archive, "public-tests.json" if preview else "private/tests.json")
    public = bundle.public_files
    delta = {path: value for path, value in files.items() if value != public.get(path)}
    validate_delta(public, delta, config.get("allowNewFiles", False))
    fixtures = fixture_files(bundle)
    results = []
    maximum = bundle.max_score
    for index, case in enumerate(cases):
        kind, output, error, elapsed = _execute(
            image, config["runCommand"], _source({**public, **delta}, fixtures, case["input"]))
        passed = not kind and output.rstrip() == case["expected"].rstrip()
        name = case.get("name") or f"用例 {index + 1}"
        if preview:
            results.append({"index": index, "name": name, "timeMs": elapsed,
                            "verdict": kind or ("accepted" if passed else "wrong_answer"),
                            "expectedOutput": case["expected"], "outputExcerpt": output,
                            "errorExcerpt": error})
        else:
            results.append({"name": name, "score": maximum / len(cases) if passed else 0,
                            "maxScore": maximum / len(cases), "visible": False})
    if preview:
        return {"status": "completed", "compileOk": True, "compileOutput": "", "cases": results}
    return {"score": maximum * sum(bool(r["score"]) for r in results) / len(cases),
            "maxScore": maximum, "items": results}
