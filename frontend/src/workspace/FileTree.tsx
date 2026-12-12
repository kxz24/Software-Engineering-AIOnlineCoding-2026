import React, { useEffect, useState } from "react";

type Folder = { folders: Map<string, Folder>; files: string[] };

function folder(): Folder {
    return { folders: new Map(), files: [] };
}

export function FileTree({ paths, active, select }: {
    paths: string[]; active: string; select: (path: string) => void;
}) {
    const [collapsed, setCollapsed] = useState<string[]>([]);
    useEffect(() => {
        setCollapsed(previous => previous.filter(dir => !active.startsWith(dir)));
    }, [active]);

    const root = folder();
    for (const path of paths) {
        const parts = path.split("/");
        const name = parts.pop()!;
        let current = root;
        for (const part of parts) {
            if (!current.folders.has(part)) current.folders.set(part, folder());
            current = current.folders.get(part)!;
        }
        current.files.push(name);
    }

    function branch(node: Folder, prefix: string, depth: number): React.ReactElement {
        const style = { paddingLeft: 10 + depth * 16 };
        return <ul className={depth ? "file-list" : "file-list files"}>
            {Array.from(node.folders, ([name, child]) => {
                const dir = prefix + name + "/";
                const open = !collapsed.includes(dir);
                return <li key={dir}>
                    <button style={style} title={dir} aria-expanded={open}
                        onClick={() => setCollapsed(open ? [...collapsed, dir] : collapsed.filter(item => item !== dir))}>
                        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                            <path d="M1 3h5l2 2h7v8H1z" fill="currentColor" opacity=".17"/>
                            <path d="M1 3h5l2 2h7v8H1z" fill="none" stroke="currentColor"/>
                        </svg>{name}
                    </button>
                    {open && branch(child, dir, depth + 1)}
                </li>;
            })}
            {node.files.map(name => {
                const path = prefix + name;
                return <li key={path}><button style={style} title={path} aria-current={active === path || undefined}
                    onClick={() => select(path)}>
                    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                        <path d="M3 1h6l4 4v10H3z M9 1v4h4" fill="none" stroke="currentColor"/>
                    </svg>{name}
                </button></li>;
            })}
        </ul>;
    }
    return branch(root, "", 0);
}
