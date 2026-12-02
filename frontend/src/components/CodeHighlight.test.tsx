import React from "react";
import ReactDOM from "react-dom";
import { CodeHighlight } from "./CodeHighlight";

describe("CodeHighlight", () => {
    const render = (code: string, language: string) => {
        const container = document.createElement("div");
        ReactDOM.render(<CodeHighlight code={code} language={language}/>, container);
        const html = container.innerHTML;
        ReactDOM.unmountComponentAtNode(container);
        return html;
    };

    it("高亮 Python 关键字、注释与数字", () => {
        const html = render("def f():\n# note\n    return 42", "python");
        expect(html).toContain("code-keyword");
        expect(html).toContain("code-comment");
        expect(html).toContain("code-number");
        expect(html).toContain("def");
    });

    it("高亮 C++ 字符串和行注释", () => {
        const html = render('int main() { // hi\n  cout << "x";\n}', "cpp");
        expect(html).toContain("code-comment");
        expect(html).toContain("code-string");
        expect(html).toContain("code-keyword");
    });

    it("原样保留无法识别的语言文本", () => {
        const html = render("plain text <tag>", "text");
        expect(html).toContain("plain text &lt;tag&gt;");
    });
});
