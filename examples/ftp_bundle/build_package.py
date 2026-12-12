"""Convert a local For Students.zip into an explicit, editable FTP demo bundle.

Original teaching materials and generated archives stay local. Requires a plain
text extraction of the original Project Guide, checked against its PDF pages.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
README = '''# Socket Programming：UDP 与微型 FTP

先阅读 docs/Project Guide.txt（原课程全文提取），原材料里的 UDP/TCP 示例位于
udp/、examples/，原公开测试保留在 original-tests/。原 Python UDP 客户端是
Python 2 语法，需要迁移到 Python 3；它尚未完成本作业。

本在线 demo 选择 Python 完成 UDP 部分，使用 udp/python/server.py 与 client.py，
端口 9876。服务端回复“序号 原消息”，序号从 1 起；客户端依次发送 0 到 50。
在 udp/chat-answer.txt 回答双人 UDP 聊天方案。

FTP 服务端须使用 C 和 Berkeley Socket API，不使用 FTP 实现库；客户端可用
Python 3 socket 实现，同样不能用 FTP 库。server/Makefile 生成 server/server；
client/Makefile 生成 client/client。接口参数和命令以课程原文为准。
server/src/ 已预留 main.c、protocol.c/.h、net.c/.h，可在这些文件内自由拆分实现。
client/src/client.py 是客户端入口。平台仅持久化题包预先声明的公开文件。

开放模式下可选择“实现并验证”，一次明确授权实现、构建、测试和修正；也可分别
选择“允许修改”和“运行验证”。仅修改动作不会同时授权构建与测试。
公开检查包括 make -C server、make -C client 和 python3 tools/check.py。
tools/check.py 是公开冒烟检查，不包含 1 GB 传输；正式提交包含 1 GB 传输。
容器禁外网，但同一容器内的 127.0.0.1 TCP/UDP 通信可用。

评分按 UDP 10、FTP 服务端 40、FTP 客户端 30、报告 20 保留；自动评分最多
80/100，报告、UDP 文字答案、源码规范及选做加分须人工复核。
report.md 用于在线保存报告草稿，不能视为原课程要求的 PDF 或演示视频已提交。
原课程可选多客户端与后文“必须支持多客户端”表述不一致，另行报告并复核。
不要修改 docs/、tools/ 或 original-tests/ 来改变评分；正式评分使用教师私有副本。
'''


def build(source, guide, output):
    transcoded = []
    files = {'docs/Project Guide.txt': guide.read_text(encoding='utf-8'),
             'server/src/main.c': '/* TODO: implement the FTP server entry point. */\nint main(void) { return 1; }\n',
             'server/src/protocol.c': '/* TODO: FTP command handling. */\n',
             'server/src/protocol.h': '/* TODO: protocol declarations. */\n',
             'server/src/net.c': '/* TODO: socket helpers. */\n',
             'server/src/net.h': '/* TODO: socket declarations. */\n',
             'server/Makefile': 'CC = gcc\nCFLAGS = -Wall -Wextra -O2\nserver: src/main.c src/protocol.c src/net.c\n\t$(CC) $(CFLAGS) $^ -o $@\nclean:\n\trm -f server\n',
             'client/src/client.py': '#!/usr/bin/env python3\n# TODO: implement an FTP client with sockets; do not use ftplib.\nraise SystemExit(1)\n',
             'client/Makefile': 'client: src/client.py\n\tcp src/client.py client\n\tchmod +x client\nclean:\n\trm -f client\n',
             'udp/chat-answer.txt': 'TODO: 用中文或英文描述双人 UDP 聊天方案。\n',
             'report.md': '# 项目报告草稿\n\nTODO: 简介、协议实现、实验结果、问题与改进；原课程报告不超过三页。\n'}
    with zipfile.ZipFile(source) as archive:
        for info in archive.infolist():
            if info.is_dir() or info.filename.endswith('.pdf'):
                continue
            path = PurePosixPath(info.filename)
            if path.is_absolute() or '..' in path.parts or '\\' in info.filename:
                raise ValueError(f'Unsafe source path: {info.filename}')
            if info.filename.startswith('udp/'):
                name = info.filename
            elif info.filename.startswith('tcp/'):
                name = 'examples/' + info.filename
            else:
                name = 'original-tests/' + info.filename
            raw = archive.read(info)
            try:
                files[name] = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                files[name] = raw.decode('gb18030')
                transcoded.append(info.filename)
    support = {'ftp_cases.py': (ROOT / 'backend/judge/assets/ftp_runner.py').read_text(encoding='utf-8'),
               'student_process.py': (ROOT / 'backend/judge/assets/ftp_student.py').read_text(encoding='utf-8')}
    grader = (HERE / 'grade.py').read_text(encoding='utf-8')
    files['tools/check.py'] = grader
    for name, content in support.items():
        files['tools/' + name] = content
    metadata = {'title': 'Socket Programming：UDP 与微型 FTP（题包转换 demo）',
                'runtime': 'ftp-demo', 'language': 'c', 'difficulty': 'hard',
                'graderCommand': ['python3', 'private/grade.py'], 'maxScore': 100}
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('statement.md', README)
        archive.writestr('project.json', json.dumps(metadata, ensure_ascii=False, indent=2))
        for name, content in files.items():
            archive.writestr('public/' + name, content)
        archive.writestr('private/grade.py', grader)
        for name, content in support.items():
            archive.writestr('private/' + name, content)
    print(json.dumps({'archive': str(output), 'bytes': output.stat().st_size,
                      'publicFiles': len(files), 'publicBytes': sum(len(s.encode()) for s in files.values()),
                      'transcodedFromGb18030': transcoded,
                      'sourceSha256': hashlib.sha256(source.read_bytes()).hexdigest()}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--guide-text', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.guide_text, args.output)
