import React from "react";

const PythonKeywords = new Set([
    "and", "as", "assert", "async", "await", "break", "class", "continue",
    "def", "del", "elif", "else", "except", "False", "finally", "for",
    "from", "global", "if", "import", "in", "is", "lambda", "None", "nonlocal",
    "not", "or", "pass", "raise", "return", "True", "try", "while", "with",
    "yield", "print", "range", "len", "int", "str", "list", "dict", "input",
]);

const CppKeywords = new Set([
    "alignas", "auto", "bool", "break", "case", "catch", "char", "class",
    "const", "constexpr", "continue", "default", "delete", "do", "double",
    "else", "enum", "explicit", "extern", "false", "float", "for", "friend",
    "if", "inline", "int", "long", "namespace", "new", "noexcept", "nullptr",
    "operator", "private", "protected", "public", "return", "short", "signed",
    "sizeof", "static", "struct", "switch", "template", "this", "throw",
    "true", "try", "typedef", "typename", "union", "unsigned", "using",
    "virtual", "void", "volatile", "while", "include", "define", "std",
    "string", "vector", "map", "set", "cout", "cin", "endl", "printf",
    "scanf", "main",
]);

const JavaKeywords = new Set([
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "true", "false", "null",
    "String", "System", "Scanner", "ArrayList", "HashMap", "main", "println",
]);

function keywordsFor(language: string): Set<string> {
    if (language === "python") {
        return PythonKeywords;
    }
    if (language === "java") {
        return JavaKeywords;
    }
    if (language === "cpp" || language === "c") {
        return CppKeywords;
    }
    return new Set<string>();
}

function tokenPattern(language: string): RegExp {
    const comment = language === "python"
        ? "#[^\\n]*"
        : "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/";
    return new RegExp(
        `(${comment})|("(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*')|(\\b\\d+(?:\\.\\d+)?\\b)|([A-Za-z_]\\w*)`,
        "g"
    );
}

function renderCode(code: string, language: string): React.ReactNode[] {
    const keywords = keywordsFor(language);
    const pattern = tokenPattern(language);
    const nodes: React.ReactNode[] = [];
    let last = 0;
    let match: RegExpExecArray | null;
    let key = 0;
    while ((match = pattern.exec(code)) !== null) {
        if (match.index > last) {
            nodes.push(code.slice(last, match.index));
        }
        const text = match[0];
        let className = "";
        if (match[1]) {
            className = "code-comment";
        } else if (match[2]) {
            className = "code-string";
        } else if (match[3]) {
            className = "code-number";
        } else if (match[4] && keywords.has(text)) {
            className = "code-keyword";
        }
        if (className) {
            nodes.push(<span key={key++} className={className}>{text}</span>);
        } else {
            nodes.push(text);
        }
        last = match.index + text.length;
    }
    if (last < code.length) {
        nodes.push(code.slice(last));
    }
    return nodes;
}

interface Props {
    code: string;
    language: string;
    style?: React.CSSProperties;
}

/**
 * 轻量代码高亮：覆盖 Python / C / C++ / Java 的注释、字符串、数字与关键字，
 * 不引入额外依赖，适合讨论区里的短代码块。
 */
export function CodeHighlight({ code, language, style }: Props) {
    return (
        <pre className="code-highlight" style={style}>
            {renderCode(code, language)}
        </pre>
    );
}
