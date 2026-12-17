import React, { useState } from "react";
import { bundleAsset, BundleAsset, StudentProblem } from "../api/client";

export function BundleMaterials({exam, problem}: { exam: number; problem: StudentProblem }) {
    const [preview, setPreview] = useState("");
    const read = (group: string, item: BundleAsset, show: boolean) => {
        bundleAsset(exam, problem.problemId, group, item, show)
            .then(text => { if (show) setPreview(item.name + "\n\n" + text); })
            .catch(e => setPreview(e.message));
    };
    return <div className="problem-body">
        {(["materials", "fixtures"] as const).map(group => {
            const items = problem.bundleOptions![group];
            return items.length ? <section key={group}>
                <h4>{group === "materials" ? "课程资料" : "只读运行资源 · fixtures/"}</h4>
                {items.map(item => <div key={item.id} className="bundle-row">
                    <span>{item.name} · {Math.ceil(item.size / 1024)} KB</span>
                    {item.size <= 262144 && /\.(txt|md|csv|json|log|xml|yaml)$/i.test(item.name) &&
                        <button className="link" onClick={() => read(group, item, true)}>预览</button>}
                    <button className="link" onClick={() => read(group, item, false)}>下载</button>
                </div>)}
            </section> : null;
        })}
        {preview && <pre style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{preview}</pre>}
    </div>;
}
