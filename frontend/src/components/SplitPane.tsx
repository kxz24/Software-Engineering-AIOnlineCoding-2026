import React, { useEffect, useRef, useState } from "react";
import "../styles/split-pane.css";

interface Props {
    label: string;
    first: React.ReactNode;
    second: React.ReactNode;
    direction?: "horizontal" | "vertical";
    initialSize?: number;
    firstHidden?: boolean;
    secondHidden?: boolean;
    resetVersion?: number;
}

/** 隐藏只改变布局，保留编辑器模型、组件状态和进行中的请求。 */
export function SplitPane({ label, first, second, direction = "horizontal", initialSize = 30,
    firstHidden = false, secondHidden = false, resetVersion = 0 }: Props) {
    const container = useRef<HTMLDivElement>(null);
    const drag = useRef<{ pointerId: number; start: number; size: number; length: number } | null>(null);
    const [size, setSize] = useState(initialSize);
    const vertical = direction === "vertical";
    const resize = (value: number) => setSize(Math.max(10, Math.min(90, value)));
    useEffect(() => setSize(initialSize), [initialSize, resetVersion]);

    return <div ref={container} className={"split-pane split-pane--" + direction}>
        <div key="first" className="split-pane-content" hidden={firstHidden}
             style={{ flex: secondHidden ? 1 : size }}>{first}</div>
        {!firstHidden && !secondHidden && <div key="handle" role="separator" tabIndex={0}
            className="split-pane-handle" aria-label={label}
            aria-orientation={vertical ? "horizontal" : "vertical"}
            // 旧版无障碍检查未收录可聚焦分隔条的数值属性。
            // eslint-disable-next-line jsx-a11y/role-supports-aria-props
            aria-valuemin={10} aria-valuemax={90} aria-valuenow={Math.round(size)}
            title="拖动或用方向键调整大小，双击恢复默认比例"
            onDoubleClick={() => setSize(initialSize)}
            onPointerDown={event => {
                if (event.button !== 0 || !container.current) return;
                event.preventDefault();
                const bounds = container.current.getBoundingClientRect();
                drag.current = { pointerId: event.pointerId, start: vertical ? event.clientY : event.clientX,
                    size, length: (vertical ? bounds.height : bounds.width) - 8 };
                event.currentTarget.setPointerCapture(event.pointerId);
                event.currentTarget.focus();
            }}
            onPointerMove={event => {
                const active = drag.current;
                if (!active || active.pointerId !== event.pointerId || active.length <= 0) return;
                resize(active.size + ((vertical ? event.clientY : event.clientX) - active.start) / active.length * 100);
            }}
            onPointerUp={event => {
                if (drag.current?.pointerId !== event.pointerId) return;
                drag.current = null;
                event.currentTarget.releasePointerCapture(event.pointerId);
            }}
            onPointerCancel={() => { drag.current = null; }}
            onLostPointerCapture={() => { drag.current = null; }}
            onKeyDown={event => {
                const decrease = vertical ? "ArrowUp" : "ArrowLeft";
                const increase = vertical ? "ArrowDown" : "ArrowRight";
                if (![decrease, increase, "Home", "End", "Enter"].includes(event.key)) return;
                event.preventDefault();
                resize(event.key === "Home" ? 10 : event.key === "End" ? 90 : event.key === "Enter"
                    ? initialSize : size + (event.key === increase ? 2 : -2));
            }}><span aria-hidden="true"/></div>}
        <div key="second" className="split-pane-content" hidden={secondHidden}
             style={{ flex: firstHidden ? 1 : 100 - size }}>{second}</div>
    </div>;
}
