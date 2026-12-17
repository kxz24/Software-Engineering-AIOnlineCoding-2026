import React, { useRef, useState } from "react";
import template from "./projectTemplate.json";
import "./ProjectImportGuide.css";

const entries = [
    ["project.json", "运行配置", "配置标题、语言、满分和启动命令。示例使用 Python 3，允许考生新建文件。参考答案必须拿到 100 分才能通过自检。"],
    ["statement.md", "题面", "用 Markdown 写任务、接口、约束与示例。考生在题目说明中阅读。旧包仍可用 description，两个都有时优先用这份文件。"],
    ["public/main.py", "程序入口", "public 下的 UTF-8 文件会原样放入考生编辑器。命令从该目录开始执行，路径里不用再写 public/。"],
    ["public/cart.py", "待修改代码", "保留需要考生修复的初始版本。这里故意漏乘了商品数量，运行公开测试会得到 170，正确结果是 390。"],
    ["public-tests.json", "公开测试 · 可选", "考生可反复运行，看到期望值、实际输出和报错。独立于正式评分，不消耗提交次数。每组最多 12 个用例。"],
    ["private/tests.json", "正式测试", "每个用例提供输入和期望输出，按通过比例计分。平台逐例启动容器，在容器外比较输出，忽略末尾空白。考生只看到各项判定和得分。"],
    ["private/selfcheck/cart.py", "参考答案", "按 public 下的相对路径放入改好的文件。平台把它覆盖到初始工程上，试跑正式测试。只放有改动的文件即可。"],
    ["materials/notes.md", "课程资料 · 可选", "供考生预览或下载。可放讲义、PDF 或资料 ZIP，程序和 AI 不会自动读取这些资料。"],
    ["fixtures/order.txt", "只读资源 · 可选", "程序运行时从 fixtures/order.txt 读取。考生可以查看和下载，交卷时始终使用教师提供的原件。"],
] as const;

type Props = {
    onImport?: (file: File) => Promise<void>;
    onClose?: () => void;
    templateUrl?: string;
};

function saveText(name: string, text: string) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    link.download = name.split("/").pop()!;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// 仅读取 ZIP 中央目录。服务端负责完整路径检查、解压、配置解析和试跑。
export async function inspectZip(file: File) {
    if (!/\.zip$/i.test(file.name) || file.size > 8 * 1024 * 1024) throw Error("请选择 8 MB 以内的 ZIP 文件。");
    const view = new DataView(await file.arrayBuffer());
    let end = view.byteLength - 22;
    while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
    if (end < 0) throw Error("无法读取 ZIP，请重新压缩文件。");
    const count = view.getUint16(end + 10, true);
    let offset = view.getUint32(end + 16, true);
    const names: string[] = [];
    for (let i = 0; i < count; i++) {
        if (offset + 46 > end || view.getUint32(offset, true) !== 0x02014b50) throw Error("ZIP 目录损坏。");
        const length = view.getUint16(offset + 28, true);
        const name = new TextDecoder().decode(new Uint8Array(view.buffer, offset + 46, length));
        if (!name.endsWith("/")) names.push(name);
        offset += 46 + length + view.getUint16(offset + 30, true) + view.getUint16(offset + 32, true);
    }
    if (!names.includes("project.json")) throw Error("根目录没找到 project.json。请选中题包内的文件和目录一起压缩，去掉外层文件夹。");
    for (const folder of ["public/", "private/"]) {
        if (!names.some(name => name.startsWith(folder))) throw Error("缺少 " + folder + " 目录或其中没有文件。");
    }
    return names.length;
}

export function ProjectImportGuide({onImport, onClose, templateUrl = "/project-template.zip"}: Props) {
    const input = useRef<HTMLInputElement>(null);
    const check = useRef(0);
    const [active, setActive] = useState(0);
    const [file, setFile] = useState<File>();
    const [message, setMessage] = useState("");
    const [error, setError] = useState("");
    const [busy, setBusy] = useState(false);
    const [path, title, tip] = entries[active];
    const select = async (next?: File) => {
        if (!next || busy) return;
        const id = ++check.current;
        setFile(undefined);
        setError("");
        setMessage("正在检查目录…");
        try {
            const count = await inspectZip(next);
            if (id !== check.current) return;
            setFile(next);
            setMessage("已找到必需目录，共 " + count + " 个文件。");
        } catch (e) {
            if (id === check.current) { setMessage(""); setError(e.message); }
        }
    };
    const upload = async () => {
        if (!onImport || !file || busy) return;
        setBusy(true);
        setError("");
        try { await onImport(file); }
        catch (e) { setError(e.message); }
        finally { setBusy(false); }
    };
    return <section className="pkg-guide" aria-label="导入工程题">
        <header>
            <div>{!onClose && <small>题库管理　/　工程题</small>}
                <h1>导入工程题</h1>
                <p>把题面、初始代码和评分文件打成一个 ZIP。每次导入都会创建一道新题。</p>
            </div>
            {onClose && <button disabled={busy} onClick={onClose}>返回题库</button>}
        </header>
        <main>
            <div className="pkg-card">
                <div className="pkg-line"><h2><i>1</i>从示例开始</h2>
                    <a className="pkg-primary" href={templateUrl} download="project-template.zip">↓　下载完整 ZIP</a></div>
                <p>示例「修复订单合计」包含两个 Python 文件、一组公开测试和三组正式测试。点击文件查看内容。</p>
                <div className="pkg-files">
                    <nav aria-label="题包目录">{entries.map(([name, label], index) =>
                        <button key={name} aria-pressed={active === index} onClick={() => setActive(index)}>
                            <b>{name}</b><span>{label}</span>
                        </button>)}</nav>
                    <article>
                        <div className="pkg-line"><h3>{title}</h3>
                            <button onClick={() => saveText(path, template[path])}>下载此文件</button></div>
                        <p>{tip}</p>
                        <pre>{template[path]}</pre>
                    </article>
                </div>
                <details><summary>怎样设置依赖、评分和新建文件权限？</summary>
                    <p><b>自动准备</b>　在 environment 中填写 systemPackages 和 pythonPackages 两个数组。无依赖时写空对象，并提供 private/selfcheck/。selfCheckMinScore 设置最低自检得分。</p>
                    <p><b>固定环境</b>　用管理员提供的 runtime 替换 environment。平台直接标为固定环境，需自行核对得分。两种配置只能选一种。</p>
                    <p><b>评分</b>　示例用 runCommand 运行程序，满分 maxScore 默认 100，组卷时按试卷分值折算。旧工程可保留 graderCommand 自定义评分脚本，脚本与考生程序在同一容器，勿放密钥。增加公开测试仍需 runCommand。</p>
                    <p><b>允许新建</b>　allowNewFiles 默认关闭。开启后考生可以创建和删除自己的文本文件。初始文件可还原。一次最多提交 100 个有变动的文件，序列化后合计 200 KB。</p>
                </details>
            </div>
            <aside>
                <div className="pkg-card">
                    <h2><i>2</i>上传题包</h2>
                    <p>直接压缩目录中的内容，打开 ZIP 后应能看到 project.json。</p>
                    <input ref={input} type="file" hidden accept=".zip,application/zip" onChange={event => {
                        select(event.target.files?.[0]); event.target.value = "";
                    }}/>
                    <button className="pkg-drop" disabled={busy} onClick={() => input.current?.click()}
                            onDragOver={event => event.preventDefault()} onDrop={event => {
                                event.preventDefault(); select(event.dataTransfer.files[0]);
                            }}>
                        <svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                            <path d="M4 25V8a2 2 0 0 1 2-2h7l3 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2Z"/><path d="M16 23V13m-4 4 4-4 4 4"/>
                        </svg>
                        <b>{file?.name || "选择 ZIP 或拖到这里"}</b>
                        <span>{file ? "点击重新选择" : "压缩后 ≤ 8 MB"}</span>
                    </button>
                    <p className="pkg-limit">解压后 ≤ 32 MB · 公开代码 ≤ 1 MB<br/>资料和只读资源各 ≤ 16 MB<br/>最多 512 个文件 · 源码使用 UTF-8</p>
                    {error ? <p className="pkg-error" role="alert">{error}</p> : message && <p role="status">{message}</p>}
                    {onImport ? <button className="pkg-primary" disabled={!file || busy} onClick={upload}>{busy ? "正在导入…" : "确认导入题库"}</button>
                        : <div className="pkg-local">离线预览 · 仅检查目录，文件留在本机。</div>}
                </div>
                <div className="pkg-card">
                    <h2><i>3</i>确认后组卷</h2>
                    <p><strong>自动准备</strong>　回题库查看参考答案得分。自检失败时，先检查运行命令、依赖和预期输出。</p>
                    <p><strong>固定环境</strong>　请先自行试跑。标为就绪仅表示已配置运行环境。</p>
                    <p>确认后在考试管理中选题、设置分值并发布。已发布的题目会锁定。</p>
                </div>
            </aside>
        </main>
    </section>;
}
