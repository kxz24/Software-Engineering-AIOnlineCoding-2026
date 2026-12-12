import React from "react";

function inline(text: string): React.ReactNode[] {
    return text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^)\s]+\))/g).map((part, index) => {
        if (part.startsWith("`") && part.endsWith("`") && part.length > 1) return <code key={index}>{part.slice(1, -1)}</code>;
        if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={index}>{part.slice(2, -2)}</strong>;
        const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+|\/(?!\/)[^)]+)\)$/i);
        if (link) return <a key={index} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>;
        return part;
    });
}

export function DocumentText({ text }: { text: string }) {
    const sections = text.replace(/\r\n/g, "\n").split(/(^```[^\n]*\n[\s\S]*?^```[ \t]*(?:\n|$))/m);
    return <div className="prose">{sections.flatMap((section, index) => {
        if (index % 2) return [<pre key={index}><code>{section.split("\n").slice(1, section.endsWith("\n") ? -2 : -1).join("\n")}</code></pre>];
        return section.trim().split(/\n\s*\n/).filter(Boolean).map((block, blockIndex) => {
            const key = index + "-" + blockIndex;
            const lines = block.split("\n");
            if (lines.length === 1 && /^#{1,6}\s/.test(block)) return <h3 key={key}>{inline(block.replace(/^#+\s+/, ""))}</h3>;
            if (lines.every(line => /^\s*[-*]\s+/.test(line))) return <ul key={key}>{lines.map((line, lineIndex) =>
                <li key={lineIndex}>{inline(line.replace(/^\s*[-*]\s+/, ""))}</li>)}</ul>;
            if (lines.every(line => /^\s*\d+\.\s+/.test(line))) return <ol key={key}>{lines.map((line, lineIndex) =>
                <li key={lineIndex}>{inline(line.replace(/^\s*\d+\.\s+/, ""))}</li>)}</ol>;
            return <p key={key}>{inline(block)}</p>;
        });
    })}</div>;
}

export function Samples({ samples }: { samples: { name: string; input: string; expected: string }[] }) {
    return <>{samples.map((sample, index) => <section key={index} className="sample">
        <h3>{sample.name || "样例 " + (index + 1)}</h3>
        <div className="sample-grid"><div>输入<pre>{sample.input || "—"}</pre></div><div>预期输出<pre>{sample.expected || "—"}</pre></div></div>
    </section>)}</>;
}
