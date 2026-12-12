import React, { ReactNode, useEffect, useRef, useState } from "react";

export function Split({ first, second, label, initial, vertical = false, hideFirst = false, hideSecond = false, reset, minimum, maximum }: {
    first: ReactNode; second: ReactNode; label: string; initial: number; vertical?: boolean;
    hideFirst?: boolean; hideSecond?: boolean; reset: number; minimum: number; maximum: number;
}) {
    const [size, setSize] = useState(initial);
    const container = useRef<HTMLDivElement>(null);
    const drag = useRef<{ position: number; size: number; distance: number }>();
    useEffect(() => setSize(initial), [initial, reset]);
    const clamp = (value: number) => Math.max(minimum, Math.min(maximum, value));
    return <div className={"split" + (vertical ? " split-vertical" : "")} ref={container}>
        <div className="split-pane" hidden={hideFirst} style={{ flex: hideSecond ? "1" : "0 0 " + size + "%" }}>{first}</div>
        {!hideFirst && !hideSecond && <div className="split-handle" role="separator" tabIndex={0} aria-label={label}
            aria-orientation={vertical ? "horizontal" : "vertical"}
            {...{ "aria-valuemin": minimum, "aria-valuemax": maximum, "aria-valuenow": Math.round(size) }}
            onPointerDown={event => {
                if (event.button !== 0 || !container.current) return;
                const box = container.current.getBoundingClientRect();
                event.currentTarget.setPointerCapture(event.pointerId);
                drag.current = { position: vertical ? event.clientY : event.clientX, size, distance: vertical ? box.height : box.width };
            }}
            onPointerMove={event => {
                const current = drag.current;
                if (!current || !current.distance) return;
                const position = vertical ? event.clientY : event.clientX;
                setSize(clamp(current.size + (position - current.position) * 100 / current.distance));
            }}
            onLostPointerCapture={() => { drag.current = undefined; }}
            onDoubleClick={() => setSize(initial)}
            onKeyDown={event => {
                const increase = vertical ? "ArrowDown" : "ArrowRight";
                const decrease = vertical ? "ArrowUp" : "ArrowLeft";
                if (![increase, decrease, "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                setSize(event.key === "Home" ? minimum : event.key === "End" ? maximum : clamp(size + (event.key === increase ? 3 : -3)));
            }}/>}
        <div className="split-pane" hidden={hideSecond} style={{ flex: "1 1 0" }}>{second}</div>
    </div>;
}

const panelLabels = { files: "工作区", statement: "题面", editor: "编辑器", assistant: "助教", output: "底部面板" };
type Panel = keyof typeof panelLabels;

export function Layout({ files, statement, editor, assistant, output, resultId }: Record<Panel, ReactNode> & { resultId?: number }) {
    const [visible, setVisible] = useState({ files: true, statement: true, assistant: true, output: true });
    const [selected, setSelected] = useState<Exclude<Panel, "output">>("editor");
    const [reset, setReset] = useState(0);
    const [narrow, setNarrow] = useState(() => window.matchMedia("(max-width: 900px)").matches);
    useEffect(() => {
        if (resultId) { setVisible(previous => ({ ...previous, output: true })); setSelected("editor"); }
    }, [resultId]);
    useEffect(() => {
        const query = window.matchMedia("(max-width: 900px)");
        const change = () => setNarrow(query.matches);
        query.addEventListener("change", change);
        return () => query.removeEventListener("change", change);
    }, []);
    type OptionalPanel = keyof typeof visible;
    const hidden = (panel: Exclude<Panel, "output">) => narrow ? selected !== panel : panel !== "editor" && !visible[panel];
    const controls: Panel[] = narrow ? ["files", "statement", "editor", "assistant", "output"] : ["files", "statement", "assistant", "output"];
    return <>
        <div className="work-layout-controls" role="group" aria-label="窗口布局">
            {controls.map(panel => {
                const pressed = narrow && panel !== "output" ? selected === panel : visible[panel as OptionalPanel];
                return <button key={panel} aria-pressed={pressed} onClick={() => {
                    if (narrow && panel !== "output") setSelected(panel);
                    else setVisible(previous => ({ ...previous, [panel]: !previous[panel as OptionalPanel] }));
                }}>{panelLabels[panel]}</button>;
            })}
            <button className="layout-reset" onClick={() => {
                setVisible({ files: true, statement: true, assistant: true, output: true }); setSelected("editor"); setReset(value => value + 1);
            }}>恢复布局</button>
        </div>
        <div className="work-main">
            <Split label="调整工作区宽度" initial={16} minimum={11} maximum={36} reset={reset} hideFirst={hidden("files")} hideSecond={narrow && selected === "files"}
                first={files} second={<Split label="调整助教宽度" initial={73} minimum={54} maximum={86} reset={reset} hideSecond={hidden("assistant")}
                    hideFirst={narrow && selected === "assistant"} second={assistant}
                    first={<Split label="调整题面宽度" initial={37} minimum={21} maximum={64} reset={reset} hideFirst={hidden("statement")}
                        hideSecond={hidden("editor")} first={statement}
                        second={<Split label="调整终端高度" initial={70} minimum={24} maximum={77} reset={reset} vertical hideSecond={!visible.output}
                            first={editor} second={output}/>}/>}/>}/>
        </div>
    </>;
}
