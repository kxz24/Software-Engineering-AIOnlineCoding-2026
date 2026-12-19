import React, { useEffect, useRef, useState } from "react";

// 本地 AMD 版本由页面加载，此处只声明实际调用的运行时接口。
type TextModel = { getValue(): string; setValue(value: string): void; getLanguageId(): string; dispose(): void };
type EditorView = {
    getModel(): TextModel | null; setModel(model: TextModel): void; getValue(): string; dispose(): void;
    updateOptions(options: { readOnly: boolean }): void; onDidChangeModelContent(listener: () => void): void;
};
type Monaco = { editor: {
    create(host: HTMLElement, options: object): EditorView;
    createModel(text: string, language: string): TextModel;
    setModelLanguage(model: TextModel, language: string): void;
} };

type Loader = {
    (modules: string[], ready: () => void, failure: (error: unknown) => void): void;
    config: (options: { paths: { vs: string } }) => void;
};
type EditorWindow = { require?: Loader; monaco?: Monaco };
let loading: Promise<Monaco> | undefined;

function loadEditor() {
    const browser = window as unknown as EditorWindow;
    if (browser.monaco) return Promise.resolve(browser.monaco);
    if (!loading) loading = new Promise<Monaco>((resolve, reject) => {
        const path = (process.env.PUBLIC_URL || "") + "/monaco-vs";
        function mount() {
            const loader = browser.require;
            if (!loader) { reject(new Error("编辑器资源加载失败")); return; }
            loader.config({ paths: { vs: path } });
            loader(["vs/editor/editor.main"], () => browser.monaco ? resolve(browser.monaco) : reject(new Error("编辑器加载失败")), reject);
        }
        if (browser.require) { mount(); return; }
        const script = document.createElement("script");
        script.src = path + "/loader.js";
        script.onload = mount;
        script.onerror = () => { script.remove(); reject(new Error("编辑器资源加载失败")); };
        document.head.appendChild(script);
    }).catch(error => { loading = undefined; throw error; });
    return loading;
}

export function Editor({ filename, language, text, onChange, readOnly = false }: {
    filename: string; language: string; text: string; onChange: (value: string) => void; readOnly?: boolean;
}) {
    const host = useRef<HTMLDivElement>(null);
    const editor = useRef<EditorView>();
    const modelsRef = useRef(new Map<string, TextModel>());
    const latest = useRef({ filename, language, text, onChange, readOnly });
    latest.current = { filename, language, text, onChange, readOnly };
    const applying = useRef(false);
    const [ready, setReady] = useState(false);

    useEffect(() => {
        let active = true;
        const models = modelsRef.current;
        loadEditor().then(monaco => {
            if (!active || !host.current) return;
            const view = monaco.editor.create(host.current, {
                model: null, theme: "vs", minimap: { enabled: false }, automaticLayout: true,
                fontSize: 14, scrollBeyondLastLine: false, tabSize: 4, ariaLabel: "代码编辑器",
                accessibilitySupport: "auto",
            });
            editor.current = view;
            view.onDidChangeModelContent(() => { if (active && !applying.current) latest.current.onChange(view.getValue()); });
            setReady(true);
        }).catch(() => { /* 加载期间及失败时保留普通文本编辑入口。 */ });
        return () => {
            active = false;
            const view = editor.current;
            editor.current = undefined;
            // Monaco 的单词高亮在光标移动后延迟50毫秒执行，等它完成再释放已脱离页面的编辑器。
            if (view) window.setTimeout(() => {
                view.dispose();
                models.forEach(model => model.dispose());
            }, 70);
        };
    }, []);
    useEffect(() => {
        const view = editor.current;
        const monaco = (window as unknown as EditorWindow).monaco;
        if (!view || !monaco) return;
        const models = modelsRef.current;
        let model = models.get(filename);
        if (!model) {
            model = monaco.editor.createModel(text, language || "plaintext");
            models.set(filename, model);
        }
        applying.current = true;
        if (model.getLanguageId() !== language) monaco.editor.setModelLanguage(model, language || "plaintext");
        if (model.getValue() !== text) model.setValue(text);
        if (view.getModel() !== model) view.setModel(model);
        view.updateOptions({ readOnly });
        applying.current = false;
    }, [ready, filename, language, text, readOnly]);

    return <>
        <div ref={host} className="editor-host" hidden={!ready}/>
        {!ready && <textarea className="editor-fallback code" aria-label="代码编辑器" spellCheck={false} readOnly={readOnly}
            value={text} onChange={event => onChange(event.target.value)}/>}
    </>;
}
