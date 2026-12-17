import React from "react";

export interface PageInfo {
    page: number;
    pageSize: number;
    total: number;
    pageCount: number;
    hasPrevious: boolean;
    hasNext: boolean;
}

interface Props {
    page: PageInfo | null;
    onChange: (page: number) => void;
    compact?: boolean;
    label?: string;
}

function pageWindow(page: number, pageCount: number): number[] {
    const span = 5;
    let start = Math.max(1, page - Math.floor(span / 2));
    const end = Math.min(pageCount, start + span - 1);
    start = Math.max(1, end - span + 1);
    const pages: number[] = [];
    for (let index = start; index <= end; index += 1) {
        pages.push(index);
    }
    return pages;
}

/**
 * 通用分页条：评论、提交记录、举报列表与导入预览共用。
 */
export function Pagination({ page, onChange, compact, label }: Props) {
    if (!page || page.total === 0) {
        return null;
    }
    const pages = pageWindow(page.page, page.pageCount);
    return (
        <div className={"pagination-bar" + (compact ? " compact" : "")}>
            <span className="pagination-info">
                {label || "共"} {page.total} 条 · 第 {page.page} / {page.pageCount} 页
            </span>
            <div className="pager">
                <button type="button" className="page-btn"
                        disabled={!page.hasPrevious}
                        title="上一页"
                        onClick={() => onChange(page.page - 1)}>
                    ‹
                </button>
                {pages[0] > 1 && (
                    <>
                        <button type="button" className="page-btn" onClick={() => onChange(1)}>1</button>
                        {pages[0] > 2 && <span className="page-ellipsis">…</span>}
                    </>
                )}
                {pages.map(value => (
                    <button type="button"
                            key={value}
                            className={"page-btn" + (value === page.page ? " active" : "")}
                            onClick={() => onChange(value)}>
                        {value}
                    </button>
                ))}
                {pages[pages.length - 1] < page.pageCount && (
                    <>
                        {pages[pages.length - 1] < page.pageCount - 1 && (
                            <span className="page-ellipsis">…</span>
                        )}
                        <button type="button" className="page-btn"
                                onClick={() => onChange(page.pageCount)}>
                            {page.pageCount}
                        </button>
                    </>
                )}
                <button type="button" className="page-btn"
                        disabled={!page.hasNext}
                        title="下一页"
                        onClick={() => onChange(page.page + 1)}>
                    ›
                </button>
            </div>
        </div>
    );
}
