import React, { useState } from "react";
import { SplitPane } from "./SplitPane";

interface Props {
    workspace: React.ReactNode;
    problem: React.ReactNode;
    editor: React.ReactNode;
    agent: React.ReactNode;
}

const Panels = [{ key: "workspace", label: "工作区" }, { key: "problem", label: "题目" },
    { key: "agent", label: "助教" }] as const;

export function WorkbenchLayout({ workspace, problem, editor, agent }: Props) {
    const [visible, setVisible] = useState({ workspace: true, problem: true, agent: true });
    const [resetVersion, setResetVersion] = useState(0);
    return <div className="workbench-layout">
        <div className="workbench-layout-toolbar" role="group" aria-label="窗口布局">
            <span>窗口</span>
            {Panels.map(panel => <button key={panel.key} type="button" aria-pressed={visible[panel.key]}
                title={(visible[panel.key] ? "隐藏" : "显示") + panel.label}
                onClick={() => setVisible(current => ({ ...current, [panel.key]: !current[panel.key] }))}>
                {panel.label}
            </button>)}
            <button type="button" onClick={() => {
                setVisible({ workspace: true, problem: true, agent: true });
                setResetVersion(current => current + 1);
            }}>恢复默认布局</button>
        </div>
        <SplitPane label="调整工作区宽度" initialSize={18} resetVersion={resetVersion}
            firstHidden={!visible.workspace} first={workspace}
            second={<SplitPane label="调整助教宽度" initialSize={68} resetVersion={resetVersion}
                secondHidden={!visible.agent} second={agent}
                first={<SplitPane label="调整题目高度" direction="vertical" initialSize={36}
                    resetVersion={resetVersion} firstHidden={!visible.problem} first={problem} second={editor}/>}/>}/>
    </div>;
}
