"""Local ProjectBundle demo adapter; reuses the repository's FTP test cases.

The official course score also needs human review of the report and optional
features. The public smoke command omits 1 GB transfers; private grading includes
them. This uses the existing ProjectBundle sandbox, not the separate two-user
FTP sandbox. No claim of equivalent process isolation is made.
"""
import json
import logging
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time

import ftp_cases as cases
from student_process import main as execute

SOURCE = Path(os.environ.get('PROJECT_SUBMISSION', Path(__file__).resolve().parents[1]))
FORMAL = 'PROJECT_RESULT' in os.environ


def request_student(action, **arguments):
    if action == 'copy_client':
        shutil.copytree(SOURCE / 'client', arguments['cwd'])
        return {}
    try:
        return execute({'action': action, **arguments})
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    except OSError as exc:
        raise cases.CheckFailed(str(exc)) from exc


cases.request_student = request_student


def prepare(side):
    source = SOURCE / side
    try:
        status, output = cases.run_student(['make', '-B'], source, 12)
        executable = source / side
        if status or not executable.is_file():
            return False, output[-2000:]
        executable.chmod(0o755)
        return True, output[-2000:]
    except (TimeoutError, cases.CheckFailed) as exc:
        return False, str(exc)


def udp_server():
    process = subprocess.Popen(['python3', str(SOURCE / 'udp/python/server.py')],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    try:
        time.sleep(0.2)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(1)
            for index in range(51):
                sock.sendto(str(index).encode(), ('127.0.0.1', 9876))
                data = sock.recv(8192).decode().strip()
                cases.check(data == f'{index + 1} {index}', 'UDP 序号或原消息不正确')
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def udp_client():
    received = []
    stopped = threading.Event()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 9876))
        sock.settimeout(0.1)

        def respond():
            while not stopped.is_set():
                try:
                    data, address = sock.recvfrom(8192)
                    received.append(data.decode().strip())
                    sock.sendto(f'{len(received)} '.encode() + data, address)
                except socket.timeout:
                    pass

        worker = threading.Thread(target=respond)
        worker.start()
        try:
            result = request_student('run', argv=['python3', 'client.py'],
                                     cwd=str(SOURCE / 'udp/python'), timeout=5)
            cases.check(result['status'] == 0, 'UDP 客户端未正常退出')
            cases.check(received == list(map(str, range(51))), '客户端未依次发送 0 至 50')
        finally:
            stopped.set()
            worker.join(timeout=1)


def grade():
    cases.config_logging(level=logging.CRITICAL)
    results, diagnostics = [], {}
    scratch = '/sandbox/ftp-scratch' if FORMAL else None
    with tempfile.TemporaryDirectory(prefix='ftp-demo-', dir=scratch) as base_name:
        base = Path(base_name)
        for side in ('server', 'client'):
            source = SOURCE / side
            ready, diagnostics[side] = prepare(side)
            specs = cases.SERVER_CASES if side == 'server' else [
                (name, points, cases.client_scenario, options)
                for name, points, options in cases.CLIENT_CASES]
            for name, points, test, options in specs:
                if not FORMAL and options.get('size') == cases.LARGE_BYTES:
                    continue
                started = time.monotonic()
                verdict, feedback = ('accepted', '') if ready else ('compile_error', diagnostics[side])
                if ready:
                    with tempfile.TemporaryDirectory(dir=base) as shared, tempfile.TemporaryDirectory(dir=base) as private:
                        work = cases.CaseDirectory(Path(shared), Path(private))
                        try:
                            if side == 'server':
                                timeout = 30 if options.get('size') == cases.LARGE_BYTES else 3
                                with cases.student_server(source, work, timeout) as (ftp, root):
                                    test(ftp, root, work, **options)
                            else:
                                test(source, work, **options)
                        except TimeoutError:
                            verdict, feedback = 'time_limit_exceeded', '未在时限内完成'
                        except Exception as exc:
                            verdict, feedback = 'wrong_answer', f'{type(exc).__name__}: {str(exc)[:400]}'
                results.append({'name': name, 'score': points if verdict == 'accepted' else 0,
                                'maxScore': points, 'visible': True, 'verdict': verdict,
                                'feedback': feedback, 'timeMs': round((time.monotonic() - started) * 1000)})
        for name, test in [('UDP 服务端序号', udp_server), ('UDP 客户端 0–50', udp_client)]:
            try:
                test()
                score, feedback = 5, ''
            except Exception as exc:
                score, feedback = 0, f'{type(exc).__name__}: {str(exc)[:400]}'
            results.append({'name': name, 'score': score, 'maxScore': 5, 'visible': True, 'feedback': feedback})
    results.append({'name': '报告、UDP 文字答案及课程规范待人工复核', 'score': 0,
                    'maxScore': 20, 'visible': True, 'feedback': '不以文件存在代替人工评分；选做加分另行复核。'})
    return {'score': sum(i['score'] for i in results), 'maxScore': 100,
            'needsReview': True, 'items': results, 'fullSizeTransferIncluded': FORMAL,
            'compile': diagnostics}


if __name__ == '__main__':
    outcome = grade()
    encoded = json.dumps(outcome, ensure_ascii=False, indent=2)
    if FORMAL:
        Path(os.environ['PROJECT_RESULT']).write_text(encoded, encoding='utf-8')
    print(encoded)
