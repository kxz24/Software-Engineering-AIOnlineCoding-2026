import { ProjectImportGuide } from "../../components/ProjectImportGuide";
import React, { useEffect, useRef, useState } from "react";
import { TeacherLayout } from "../../layouts/TeacherLayout";
import { Icon } from "../../components/Icon";
import { Pagination } from "../../components/Pagination";
import { toast } from "../../components/Toast";
import {
    ApiError,
    createProblem,
    deleteProblem,
    fetchProblem,
    fetchProblems,
    importProblemSamples,
    importProject,
    retryProjectPreparation,
    ProblemSummary,
    SampleImportDuplicate,
    SamplePayload,
    updateProblem,
} from "../../api/client";

/** 题型 / 语言 / 难度的展示与选项映射（与后端 problem.models 的 choices 对应） */
const TypeLabels: Record<string, string> = {
    engineering: "工程题",
    algorithm: "算法题",
};

/** 表单里的题型选项：直接标出当前是否支持自动判题 */
const TypeOptionLabels: Record<string, string> = {
    algorithm: "算法题（自动判题）",
    engineering: "工程题",
};

const LanguageLabels: Record<string, string> = {
    python: "Python",
    cpp: "C++",
    c: "C",
    java: "Java",
};

const DifficultyLabels: Record<string, string> = {
    easy: "简单",
    medium: "中等",
    hard: "困难",
};

const DifficultyBadge: Record<string, string> = {
    easy: "badge green",
    medium: "badge gray",
    hard: "badge red",
};

/** 表单里的用例（提交时去掉本地 id 之外的额外字段） */
type SampleForm = SamplePayload;

interface SampleImportPreview {
    samples: SamplePayload[];
    duplicates: SampleImportDuplicate[];
    count: number;
    uniqueCount: number;
    format: string;
    fileName: string;
}

const SAMPLE_PAGE_SIZE = 10;

function previewPageInfo(page: number, total: number) {
    const pageCount = Math.max(1, Math.ceil(total / SAMPLE_PAGE_SIZE));
    return {
        page,
        pageSize: SAMPLE_PAGE_SIZE,
        total,
        pageCount,
        hasPrevious: page > 1,
        hasNext: page < pageCount,
    };
}

/** 编辑器表单：id 为空表示新建 */
interface ProblemForm {
    id: number | null;
    hasProjectBundle?: boolean;
    title: string;
    type: string;
    language: string;
    difficulty: string;
    image: string;
    description: string;
    starterCode: string;
    timeLimitMs: number;
    memoryLimitMb: number;
    outputLimitKb: number;
    practiceEnabled: boolean;
    samples: SampleForm[];
}

const EmptyForm: ProblemForm = {
    id: null,
    title: "",
    type: "algorithm",
    language: "python",
    difficulty: "medium",
    image: "",
    description: "",
    starterCode: "",
    timeLimitMs: 2000,
    memoryLimitMb: 256,
    outputLimitKb: 1024,
    practiceEnabled: true,
    samples: [],
};

/** 后端返回的 ISO 时间 → 本地「MM-DD HH:mm」 */
function formatTime(iso: string): string {
    const date = new Date(iso);
    if (isNaN(date.getTime())) {
        return iso;
    }
    const pad = (value: number) => String(value).padStart(2, "0");
    return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** 表单与用例编辑器共用的小号输入样式 */
const SmallInputStyle: React.CSSProperties = {
    height: 30,
    padding: "0 8px",
    fontSize: 11.5,
};

const SmallAreaStyle: React.CSSProperties = {
    width: "100%",
    minHeight: 44,
    padding: "6px 8px",
    fontSize: 11.5,
    lineHeight: 1.5,
    fontFamily: "\"SFMono-Regular\", Consolas, \"Liberation Mono\", Menlo, monospace",
    resize: "vertical",
};

/**
 * 题库管理（教师 / 管理员）：题目列表 + 新建 / 编辑表单 + 测试样例管理。
 *
 * 对应迭代计划第一轮「题库与测试样例管理」：样例测试对学生可见，
 * 隐藏测试仅用于判分；接口见 /api/v1/problems。
 */
export function ProblemBankPage() {
    const [problems, setProblems] = useState<ProblemSummary[]>([]);
    const [keyword, setKeyword] = useState("");
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const [form, setForm] = useState<ProblemForm | null>(null);
    const [formError, setFormError] = useState<string | null>(null);
    const [saving, setSaving] = useState(false);
    const [importingSamples, setImportingSamples] = useState(false);
    const [importPreview, setImportPreview] = useState<SampleImportPreview | null>(null);
    const [importPreviewPage, setImportPreviewPage] = useState(1);
    const [samplePage, setSamplePage] = useState(1);
    const sampleInputRef = useRef<HTMLInputElement>(null);
    const [guide, setGuide] = useState(false);
    const [showHelp, setShowHelp] = useState(false);

    const loadProblems = (search: string) => {
        setLoading(true);
        setError(null);
        fetchProblems(search ? { keyword: search } : {})
            .then(result => {
                setProblems(result.problems);
                setLoading(false);
            })
            .catch((e: ApiError) => {
                setError(e.message);
                setLoading(false);
            });
    };

    useEffect(() => {
        loadProblems("");
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const preparing = problems.some(problem =>
        problem.preparationStatus === "pending" || problem.preparationStatus === "preparing"
    );
    useEffect(() => {
        if (!preparing) return;
        const timer = window.setInterval(() => {
            fetchProblems(keyword ? { keyword } : {})
                .then(result => setProblems(result.problems))
                .catch((e: ApiError) => setError(e.message));
        }, 5000);
        return () => window.clearInterval(timer);
    }, [preparing, keyword]);

    const openCreate = () => {
        setForm({ ...EmptyForm, samples: [] });
        setFormError(null);
        setSamplePage(1);
        setImportPreview(null);
    };

    const openEdit = (problemId: number) => {
        setFormError(null);
        setSamplePage(1);
        setImportPreview(null);
        fetchProblem(problemId)
            .then(detail => {
                setForm({
                    id: detail.id,
                    hasProjectBundle: detail.hasProjectBundle,
                    title: detail.title,
                    type: detail.type,
                    language: detail.language,
                    difficulty: detail.difficulty,
                    image: detail.image,
                    description: detail.description,
                    starterCode: detail.starterCode,
                    timeLimitMs: detail.timeLimitMs,
                    memoryLimitMb: detail.memoryLimitMb,
                    outputLimitKb: detail.outputLimitKb,
                    practiceEnabled: detail.practiceEnabled !== false,
                    samples: detail.samples.map(sample => ({
                        name: sample.name,
                        input: sample.input,
                        expected: sample.expected,
                        isSample: sample.isSample,
                    })),
                });
            })
            .catch((e: ApiError) => setFormError(e.message));
    };

    const handleSave = async () => {
        if (!form || saving) {
            return;
        }
        if (!form.title.trim()) {
            setFormError("请填写题目标题。");
            return;
        }
        if (form.type === "algorithm") {
            if (!form.description.trim()) {
                setFormError("算法题需要填写题目描述。");
                return;
            }
            if (form.samples.length === 0) {
                setFormError("算法题至少需要一条测试用例。");
                return;
            }
        }
        if (form.type === "algorithm" && form.samples.some(sample => !sample.name.trim())) {
            setFormError("每个测试用例都需要名称。");
            return;
        }
        setSaving(true);
        setFormError(null);
        const payload = {
            title: form.title.trim(),
            description: form.description,
            type: form.type,
            language: form.language,
            difficulty: form.difficulty,
            image: form.image.trim(),
            starterCode: form.starterCode,
            timeLimitMs: Number(form.timeLimitMs),
            memoryLimitMb: Number(form.memoryLimitMb),
            outputLimitKb: Number(form.outputLimitKb),
            practiceEnabled: form.practiceEnabled,
            samples: form.type === "algorithm" ? form.samples : [],
        };
        try {
            if (form.id == null) {
                await createProblem(payload);
                toast("题目已创建", "success");
            } else {
                await updateProblem(form.id, form.hasProjectBundle ? {
                    title: payload.title, description: payload.description, difficulty: payload.difficulty,
                } : payload);
                toast("题目已保存", "success");
            }
            setForm(null);
            loadProblems(keyword);
        } catch (e) {
            setFormError((e as ApiError).message);
        } finally {
            setSaving(false);
        }
    };

    const handleDelete = (problem: ProblemSummary) => {
        const confirmed = window.confirm(`确认删除题目「${problem.title}」？其测试用例将一并删除。`);
        if (!confirmed) {
            return;
        }
        deleteProblem(problem.id)
            .then(() => {
                toast("题目已删除", "success");
                loadProblems(keyword);
            })
            .catch((e: ApiError) => setError(e.message));
    };

    const updateSample = (index: number, patch: Partial<SampleForm>) => {
        if (!form) {
            return;
        }
        setForm({
            ...form,
            samples: form.samples.map((sample, i) => (i === index ? { ...sample, ...patch } : sample)),
        });
    };

    const addSample = (isSample: boolean) => {
        if (!form) {
            return;
        }
        const count = form.samples.filter(sample => sample.isSample === isSample).length + 1;
        const prefix = isSample ? "样例" : "隐藏";
        setForm({
            ...form,
            samples: [
                ...form.samples,
                { name: `${prefix} ${count}`, input: "", expected: "", isSample },
            ],
        });
        setSamplePage(Math.max(1, Math.ceil((form.samples.length + 1) / SAMPLE_PAGE_SIZE)));
    };

    /** 批量导入先解析预览，重复项默认不导入 */
    const handleSampleImport = (file: File) => {
        if (!form || importingSamples) {
            return;
        }
        setImportingSamples(true);
        importProblemSamples(file, form.id)
            .then(result => {
                setImportPreview({
                    samples: result.samples,
                    duplicates: result.duplicates || [],
                    count: result.count,
                    uniqueCount: result.uniqueCount,
                    format: result.format,
                    fileName: file.name,
                });
                setImportPreviewPage(1);
                toast(`已解析 ${result.count} 条用例，请预览后导入`, "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setImportingSamples(false));
    };

    const applySampleImport = (onlyUnique: boolean) => {
        if (!importPreview) {
            return;
        }
        const duplicateIndexes = new Set(importPreview.duplicates.map(item => item.index));
        const samples = onlyUnique
            ? importPreview.samples.filter((_item, index) => !duplicateIndexes.has(index))
            : importPreview.samples;
        setForm(current => current ? {
            ...current,
            samples: [...current.samples, ...samples],
        } : current);
        setSamplePage(Math.max(1, Math.ceil((
            (form?.samples.length || 0) + samples.length
        ) / SAMPLE_PAGE_SIZE)));
        setImportPreview(null);
        toast(`已导入 ${samples.length} 条用例（未标注的条目按隐藏用例处理）`, "success");
    };

    const downloadSampleTemplate = () => {
        const csv = "name,input,expected,isSample\n隐藏 1,1 2,3,false\n";
        const blob = new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" });

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "测试用例模板.csv";
        link.click();
        URL.revokeObjectURL(url);
    };

    const sampleStart = (samplePage - 1) * SAMPLE_PAGE_SIZE;
    const visibleSamples = form
        ? form.samples.slice(sampleStart, sampleStart + SAMPLE_PAGE_SIZE)
        : [];
    const samplePager = form
        ? previewPageInfo(samplePage, form.samples.length)
        : null;

    if (guide) return <TeacherLayout breadcrumb={["工作台", "题库管理", "导入工程题"]}>
        <ProjectImportGuide onClose={() => setGuide(false)} onImport={async file => {
            const result = await importProject(file);
            toast(result.preparationStatus === "ready" ? "已导入固定环境题目，请自行试跑" :
                "已导入，正在准备环境并试跑参考答案", "success");
            setGuide(false);
            setKeyword("");
            loadProblems("");
        }}/>
    </TeacherLayout>;

    return (
        <TeacherLayout breadcrumb={["工作台", "题库管理"]}>
            <div className="page-head">
                <div>
                    <div className="page-title">题库管理</div>
                    <div className="page-sub">
                        共 {problems.length} 道题 · 工程题请通过 ZIP 导入，内含模板和配置引导
                    </div>
                </div>
                <div className="page-actions">
                    <button type="button" className="btn btn-secondary" onClick={() => setGuide(true)}>
                        导入工程题 ZIP
                    </button>
                    <input className="input"
                           style={{ ...SmallInputStyle, width: 176, flex: "0 0 176px" }}
                           placeholder="搜索标题 / 题面"
                           value={keyword}
                           onChange={event => setKeyword(event.target.value)}
                           onKeyDown={event => {
                               if (event.key === "Enter") {
                                   loadProblems(keyword.trim());
                               }
                           }}/>
                    <button type="button" className="btn btn-secondary" style={{ whiteSpace: "nowrap" }} onClick={() => loadProblems(keyword.trim())}>
                        <Icon name="search" size={13}/>搜索
                    </button>
                    <button type="button" className="btn btn-secondary" style={{ whiteSpace: "nowrap" }} onClick={() => setShowHelp(true)}>
                        <Icon name="book-open" size={13}/>使用说明
                    </button>
                    <button type="button" className="btn btn-primary" style={{ whiteSpace: "nowrap" }} onClick={openCreate}>
                        <Icon name="plus" size={13}/>新建算法题
                    </button>
                </div>
            </div>

            {error && (
                <div className="card" style={{ borderColor: "#fecaca", marginBottom: 14 }}>
                    <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
                        <Icon name="alert-triangle" size={13}/> {error}
                        <span className="link" style={{ marginLeft: 10 }} onClick={() => loadProblems(keyword.trim())}>
                            重试
                        </span>
                    </div>
                </div>
            )}

            {/* 新建 / 编辑表单 */}
            {form && (
                <div className="card" style={{ marginBottom: 14 }}>
                    <div className="card-head">
                        <div>
                            <div className="card-title">{form.id == null ? "新建算法题" : `编辑题目 #${form.id}`}</div>
                            <div className="card-sub">题面、初始代码与测试样例；隐藏测试不会下发给考生</div>
                        </div>
                        <div className="table-tools">
                            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setForm(null)}>
                                取消
                            </button>
                            <button type="button" className="btn btn-primary btn-sm" disabled={saving} onClick={handleSave}>
                                <Icon name="check" size={12}/>{saving ? "保存中…" : "保存题目"}
                            </button>
                        </div>
                    </div>
                    <div className="card-body">
                        <div className="form-grid two">
                            <div className="field">
                                <div className="label">题目标题</div>
                                <input className="input"
                                       style={SmallInputStyle}
                                       value={form.title}
                                       placeholder="如：修复订单排序并补充测试"
                                       onChange={event => setForm({ ...form, title: event.target.value })}/>
                            </div>
                            <div className="field">
                                <div className="label">依赖镜像（预留，暂不生效）</div>
                                <input className="input"
                                       style={SmallInputStyle}
                                       value={form.image}
                                       placeholder="如 python:3.11-slim"
                                       onChange={event => setForm({ ...form, image: event.target.value })}/>
                            </div>
                            <div className="field">
                                <div className="label">题型</div>
                                <select className="select"
                                        style={SmallInputStyle}
                                        value={form.type}
                                        disabled
                                        onChange={event => setForm({ ...form, type: event.target.value })}>
                                    {Object.keys(TypeOptionLabels).map(key => (
                                        <option key={key} value={key}>{TypeOptionLabels[key]}</option>
                                    ))}
                                </select>
                            </div>
                            <div className="field">
                                <div className="label">判题语言</div>
                                <select className="select"
                                        style={SmallInputStyle}
                                        value={form.language}
                                        disabled={form.hasProjectBundle}
                                        onChange={event => setForm({ ...form, language: event.target.value })}>
                                    {form.hasProjectBundle && !LanguageLabels[form.language] && (
                                        <option value={form.language}>{form.language}</option>
                                    )}
                                    {Object.keys(LanguageLabels).map(key => (
                                        <option key={key} value={key}>{LanguageLabels[key]}</option>
                                    ))}
                                </select>
                            </div>
                            <div className="field">
                                <div className="label">难度</div>
                                <select className="select"
                                        style={SmallInputStyle}
                                        value={form.difficulty}
                                        onChange={event => setForm({ ...form, difficulty: event.target.value })}>
                                    {Object.keys(DifficultyLabels).map(key => (
                                        <option key={key} value={key}>{DifficultyLabels[key]}</option>
                                    ))}
                                </select>
                            </div>
                            {!form.hasProjectBundle && <>
                            <div className="field">
                                <div className="label">自由练习</div>
                                <label className="muted"
                                       style={{ display: "flex", alignItems: "center", gap: 6, height: 30, fontSize: 11.5 }}>
                                    <input type="checkbox"
                                           checked={form.practiceEnabled}
                                           onChange={event => setForm({ ...form, practiceEnabled: event.target.checked })}/>
                                    开放给学生自主练习
                                </label>
                            </div>
                            <div className="field">
                                <div className="label">单用例时限（毫秒）</div>
                                <input className="input"
                                       type="number"
                                       min={100}
                                       max={10000}
                                       style={SmallInputStyle}
                                       value={form.timeLimitMs}
                                       onChange={event => setForm({ ...form, timeLimitMs: Number(event.target.value) })}/>
                            </div>
                            <div className="field">
                                <div className="label">内存上限（MB）</div>
                                <input className="input"
                                       type="number"
                                       min={16}
                                       max={1024}
                                       style={SmallInputStyle}
                                       value={form.memoryLimitMb}
                                       onChange={event => setForm({ ...form, memoryLimitMb: Number(event.target.value) })}/>
                            </div>
                            <div className="field">
                                <div className="label">输出上限（KB）</div>
                                <input className="input"
                                       type="number"
                                       min={1}
                                       max={10240}
                                       style={SmallInputStyle}
                                       value={form.outputLimitKb}
                                       onChange={event => setForm({ ...form, outputLimitKb: Number(event.target.value) })}/>
                            </div>
                            </>}
                        </div>
                        {form.type === "algorithm" ? (
                            <div className="card-sub" style={{ marginTop: 8 }}>
                                算法题：填写题面并添加测试用例即可创建；语言、时限、内存有默认值。
                                建议至少添加一条隐藏用例用于判分。
                            </div>
                        ) : (
                            <div className="card-sub" style={{ marginTop: 8 }}>
                                此处可修改题面、标题和难度。更换代码或测试请重新导入 ZIP。
                            </div>
                        )}

                        <div className="field" style={{ marginTop: 12 }}>
                            <div className="label">题面（Markdown）</div>
                            <textarea className="input"
                                      style={{ ...SmallAreaStyle, minHeight: 90, fontFamily: "inherit" }}
                                      value={form.description}
                                      placeholder="任务背景、要求与验收标准"
                                      onChange={event => setForm({ ...form, description: event.target.value })}/>
                        </div>
                        {form.type === "algorithm" ? <>
                        <div className="field" style={{ marginTop: 10 }}>
                            <div className="label">初始代码 / 仓库说明</div>
                            <textarea className="input"
                                      style={SmallAreaStyle}
                                      value={form.starterCode}
                                      placeholder="def solution(): pass"
                                      onChange={event => setForm({ ...form, starterCode: event.target.value })}/>
                        </div>

                        <div className="card-head" style={{ marginTop: 16 }}>
                            <div>
                                <div className="card-title">测试样例</div>
                                <div className="card-sub">
                                    样例 {form.samples.filter(sample => sample.isSample).length} 条 ·
                                    隐藏 {form.samples.filter(sample => !sample.isSample).length} 条
                                </div>
                            </div>
                            <div className="table-tools">
                                <input ref={sampleInputRef}
                                       type="file"
                                       accept=".csv,.tsv,.json,text/csv,application/json"
                                       style={{ display: "none" }}
                                       onChange={event => {
                                           const file = event.target.files && event.target.files[0];
                                           event.target.value = "";
                                           if (file) {
                                               handleSampleImport(file);
                                           }
                                       }}/>
                                <button type="button" className="btn btn-secondary btn-sm"
                                        disabled={importingSamples}
                                        title="支持 CSV / TSV / JSON；未标注 isSample 的条目按隐藏用例导入"
                                        onClick={() => sampleInputRef.current?.click()}>
                                    <Icon name="file" size={12}/>{importingSamples ? "导入中…" : "批量导入用例"}
                                </button>
                                <button type="button" className="btn btn-ghost btn-sm"
                                        onClick={downloadSampleTemplate}>
                                    <Icon name="download" size={12}/>下载模板
                                </button>
                                <button type="button" className="btn btn-secondary btn-sm" onClick={() => addSample(true)}>
                                    <Icon name="plus" size={12}/>添加样例
                                </button>
                                <button type="button" className="btn btn-secondary btn-sm" onClick={() => addSample(false)}>
                                    <Icon name="lock" size={12}/>添加隐藏用例
                                </button>
                            </div>
                        </div>

                        {form.samples.length === 0 && (
                            <div className="card-sub" style={{ padding: "8px 0" }}>还没有测试用例</div>
                        )}
                        {visibleSamples.map((sample, offset) => {
                            const index = sampleStart + offset;
                            return (
                                <div key={index}
                                     style={{
                                         display: "grid",
                                         gridTemplateColumns: "140px 1fr 1fr 84px 32px",
                                         gap: 8,
                                         alignItems: "start",
                                         marginBottom: 8,
                                     }}>
                                    <input className="input"
                                           style={SmallInputStyle}
                                           value={sample.name}
                                           placeholder="用例名称"
                                           onChange={event => updateSample(index, { name: event.target.value })}/>
                                    <textarea className="input"
                                              style={SmallAreaStyle}
                                              value={sample.input}
                                              placeholder="输入"
                                              onChange={event => updateSample(index, { input: event.target.value })}/>
                                    <textarea className="input"
                                              style={SmallAreaStyle}
                                              value={sample.expected}
                                              placeholder="期望输出"
                                              onChange={event => updateSample(index, { expected: event.target.value })}/>
                                    <span className={"badge " + (sample.isSample ? "blue" : "gray")}
                                          style={{ cursor: "pointer", textAlign: "center", marginTop: 6 }}
                                          title="点击切换可见性"
                                          onClick={() => updateSample(index, { isSample: !sample.isSample })}>
                                        {sample.isSample ? "样例可见" : "隐藏"}
                                    </span>
                                    <span className="link"
                                          title="删除该用例"
                                          style={{ color: "#dc2626", marginTop: 8, whiteSpace: "nowrap" }}
                                          onClick={() => {
                                              const nextSamples = form.samples.filter((_item, i) => i !== index);
                                              setForm({ ...form, samples: nextSamples });
                                              const nextPageCount = Math.max(1, Math.ceil(
                                                  nextSamples.length / SAMPLE_PAGE_SIZE));
                                              if (samplePage > nextPageCount) {
                                                  setSamplePage(nextPageCount);
                                              }
                                          }}>
                                        删除
                                    </span>
                                </div>
                            );
                        })}
                        <Pagination page={samplePager} compact label="用例"
                                    onChange={next => setSamplePage(next)}/>

                        </> : null}

                        {formError && (
                            <div className="login-error" style={{ marginTop: 8 }}>
                                <Icon name="alert-triangle" size={12}/>{formError}
                            </div>
                        )}
                    </div>
                </div>
            )}

            {/* 题目列表 */}
            <div className="card">
                <div className="card-head">
                    <div>
                        <div className="card-title">全部题目</div>
                        <div className="card-sub">按更新时间倒序</div>
                    </div>
                    <div className="table-tools">
                        <span className="badge blue">{problems.length} 题</span>
                    </div>
                </div>
                <table className="table">
                    <thead>
                    <tr>
                        <th>标题</th>
                        <th>题型</th>
                        <th>语言</th>
                        <th>环境自检</th>
                        <th>难度</th>
                        <th>样例</th>
                        <th>隐藏</th>
                        <th>练习</th>
                        <th>更新时间</th>
                        <th>操作</th>
                    </tr>
                    </thead>
                    <tbody>
                    {loading && (
                        <tr><td colSpan={10} style={{ color: "#94a3b8" }}>加载中…</td></tr>
                    )}
                    {!loading && problems.length === 0 && (
                        <tr>
                            <td colSpan={10} style={{ color: "#94a3b8" }}>
                                题库还是空的，点击右上角「新建算法题」开始命题
                            </td>
                        </tr>
                    )}
                    {problems.map(problem => (
                        <tr key={problem.id}>
                            <td style={{ fontWeight: 600 }}>{problem.title}</td>
                            <td><span className="badge blue">{TypeLabels[problem.type] || problem.type}</span></td>
                            <td>{LanguageLabels[problem.language] || problem.language}</td>
                            <td>
                                {problem.hasProjectBundle ? (
                                    <>
                                        <span className={"badge " + (problem.preparationStatus === "ready" ? "green" :
                                            problem.preparationStatus === "failed" ? "red" : "gray")}>
                                            {problem.preparationStatus === "ready" ? (problem.managedEnvironment ? "自检通过" : "固定环境 · 未自检") :
                                                problem.preparationStatus === "failed" ? "失败" : "准备中"}
                                        </span>
                                        {problem.preparationMessage && (
                                            <div style={{ maxWidth: 240, marginTop: 4, fontSize: 11, lineHeight: 1.4,
                                                color: problem.preparationStatus === "failed" ? "#b91c1c" : "#64748b",
                                                overflowWrap: "anywhere" }}>
                                                {problem.preparationMessage}
                                            </div>
                                        )}
                                        {problem.preparationStatus === "failed" && (
                                            <button type="button" className="link" style={{ marginTop: 4 }}
                                                    onClick={() => retryProjectPreparation(problem.id)
                                                        .then(() => { toast("已重新开始准备", "success"); loadProblems(keyword); })
                                                        .catch((e: ApiError) => setError(e.message))}>
                                                重试自检
                                            </button>
                                        )}
                                    </>
                                ) : "—"}
                            </td>
                            <td>
                                <span className={DifficultyBadge[problem.difficulty] || "badge gray"}>
                                    {DifficultyLabels[problem.difficulty] || problem.difficulty}
                                </span>
                            </td>
                            <td>{problem.hasProjectBundle ? "题包内" : problem.sampleCount}</td>
                            <td>{problem.hasProjectBundle ? "题包内" : problem.hiddenCount}</td>
                            <td>
                                <span className={"badge " + (problem.practiceEnabled ? "green" : "gray")}>
                                    {problem.practiceEnabled ? "开放" : "关闭"}
                                </span>
                            </td>
                            <td>{formatTime(problem.updated)}</td>
                            <td>
                                {problem.locked ? <span className="muted">{problem.hasProjectBundle ? "已锁定" : "历史题"}</span> :
                                    <>
                                        <span className="link" onClick={() => openEdit(problem.id)}>
                                            {problem.hasProjectBundle ? "编辑题面" : "编辑"}
                                        </span>
                                        <span style={{ color: "#e2e8f0", margin: "0 6px" }}>|</span>
                                        <span className="link" style={{ color: "#dc2626" }} onClick={() => handleDelete(problem)}>删除</span>
                                    </>}
                            </td>
                        </tr>
                    ))}
                    </tbody>
                </table>
                <div className="table-footer">
                    <span>共 {problems.length} 道题</span>
                    <span className="muted">隐藏测试不在学生浏览器展示，仅在隔离判题容器中使用</span>
                </div>
            </div>

            {importPreview && (
                <div className="modal-backdrop" onClick={() => setImportPreview(null)}>
                    <div className="modal-card wide" onClick={event => event.stopPropagation()}>
                        <div className="modal-head">
                            <div>
                                <div className="card-title">导入预览</div>
                                <div className="card-sub">
                                    {importPreview.fileName} · {importPreview.format.toUpperCase()}
                                    {" · "}共 {importPreview.count} 条，可导入 {importPreview.uniqueCount} 条
                                    {importPreview.duplicates.length > 0 &&
                                        ` · 检测到 ${importPreview.duplicates.length} 条重复`}
                                </div>
                            </div>
                            <span className="link" onClick={() => setImportPreview(null)}>关闭</span>
                        </div>
                        <div className="modal-body" style={{ maxHeight: "58vh", overflow: "auto" }}>
                            {importPreview.duplicates.length > 0 && (
                                <div className="login-error"
                                     style={{ background: "#fffbeb", borderColor: "#fde68a", color: "#92400e", marginBottom: 10 }}>
                                    <Icon name="alert-triangle" size={12}/>
                                    重复项默认不导入，可确认后选择全部导入。
                                </div>
                            )}
                            <table className="table" style={{ fontSize: 10.5 }}>
                                <thead>
                                <tr>
                                    <th style={{ width: 38 }}>#</th>
                                    <th style={{ width: 120 }}>名称</th>
                                    <th>输入</th>
                                    <th>期望输出</th>
                                    <th style={{ width: 64 }}>可见性</th>
                                    <th style={{ width: 100 }}>检测</th>
                                </tr>
                                </thead>
                                <tbody>
                                {importPreview.samples
                                    .slice((importPreviewPage - 1) * SAMPLE_PAGE_SIZE,
                                        importPreviewPage * SAMPLE_PAGE_SIZE)
                                    .map((sample, offset) => {
                                        const index = (importPreviewPage - 1) * SAMPLE_PAGE_SIZE + offset;
                                        const duplicate = importPreview.duplicates.find(item => item.index === index);
                                        return (
                                            <tr key={index}>
                                                <td className="muted">{index + 1}</td>
                                                <td>{sample.name}</td>
                                                <td><pre className="preview-cell">{sample.input || "—"}</pre></td>
                                                <td><pre className="preview-cell">{sample.expected || "—"}</pre></td>
                                                <td>
                                                    <span className={"badge " + (sample.isSample ? "blue" : "gray")}>
                                                        {sample.isSample ? "样例" : "隐藏"}
                                                    </span>
                                                </td>
                                                <td>
                                                    {duplicate ? (
                                                        <span className="badge amber" title={duplicate.duplicateOf}>
                                                            {duplicate.reason === "existing" ? "题库已有" : "文件内重复"}
                                                        </span>
                                                    ) : (
                                                        <span className="badge green">可导入</span>
                                                    )}
                                                </td>
                                            </tr>
                                        );
                                    })}
                                </tbody>
                            </table>
                            <Pagination page={previewPageInfo(importPreviewPage, importPreview.count)}
                                        compact label="预览"
                                        onChange={next => setImportPreviewPage(next)}/>
                        </div>
                        <div className="modal-foot">
                            <button type="button" className="btn btn-secondary btn-sm"
                                    onClick={() => setImportPreview(null)}>
                                取消
                            </button>
                            <button type="button" className="btn btn-secondary btn-sm"
                                    onClick={() => applySampleImport(false)}>
                                全部导入 {importPreview.count} 条
                            </button>
                            <button type="button" className="btn btn-primary btn-sm"
                                    disabled={importPreview.uniqueCount === 0}
                                    onClick={() => applySampleImport(true)}>
                                仅导入不重复 {importPreview.uniqueCount} 条
                            </button>
                        </div>
                    </div>
                </div>
            )}
            {showHelp && (
                <div
                    style={{
                        position: "fixed", inset: 0, zIndex: 1000,
                        background: "rgba(15, 23, 42, .45)",
                        display: "flex", alignItems: "center", justifyContent: "center",
                        padding: 20,
                    }}
                    onClick={() => setShowHelp(false)}>
                    <div className="card"
                         style={{ width: "min(760px, 94vw)", maxHeight: "86vh", overflow: "auto" }}
                         onClick={event => event.stopPropagation()}>
                        <div className="card-head">
                            <div>
                                <div className="card-title">出题使用说明</div>
                                <div className="card-sub">算法题与工程题的配置方式、用例语义和发布流程</div>
                            </div>
                            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowHelp(false)}>
                                关闭
                            </button>
                        </div>
                        <div className="card-body" style={{ fontSize: 12, lineHeight: 1.9 }}>
                            <div className="card-title" style={{ fontSize: 13 }}>1. 算法题</div>
                            <ol style={{ margin: "4px 0 0 18px", padding: 0 }}>
                                <li>填写标题、题面、判题语言，设置单用例时限、内存上限、输出上限。</li>
                                <li>添加测试用例：
                                    <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                                        <li><strong>样例</strong>：学生作答页可见，用于自测。</li>
                                        <li><strong>隐藏</strong>：学生不可见，仅用于判分；建议至少一条。</li>
                                        <li>点击用例右侧的「样例可见 / 隐藏」徽章可以随时切换类型。</li>
                                    </ul>
                                </li>
                                <li>可点「批量导入用例」导入 CSV / TSV / JSON，先预览并检查重复；也可「下载模板」。</li>
                                <li>保存后到「考试管理」组卷、设置分值并发布。</li>
                            </ol>
                            <pre style={{
                                background: "#f8fafc", border: "1px solid #e2e8f0",
                                borderRadius: 6, padding: 10, fontSize: 11,
                                whiteSpace: "pre-wrap", wordBreak: "break-all",
                            }}>{`[
  {"name": "样例 1", "input": "1 2", "expected": "3", "isSample": true},
  {"name": "隐藏 1", "input": "10 20", "expected": "30", "isSample": false}
]`}</pre>
                            <p className="muted" style={{ fontSize: 11 }}>
                                导入后仍可逐条修改内容和样例/隐藏类型；单次最多 500 条，文件上限 20 MB。
                            </p>

                            <div className="card-title" style={{ fontSize: 13, marginTop: 14 }}>2. 工程题</div>
                            <p>
                                选择「导入工程题 ZIP」下载模板。配置写在 project.json，题面单独写在 statement.md。
                            </p>

                            <div className="card-title" style={{ fontSize: 13, marginTop: 14 }}>3. 发布流程</div>
                            <p>
                                题库保存/导入题目 → 考试管理创建考试（设置时间窗口、提交次数）→
                                组卷并设置每题分值 → 发布考试。学生登录后即可在「我的考试」看到并作答。
                            </p>
                            <p className="muted" style={{ fontSize: 11 }}>
                                安全提示：隐藏用例和隐藏评分脚本只保存在服务端，判题在隔离容器中执行；
                                上传文件会校验路径、数量和大小。
                            </p>
                        </div>
                    </div>
                </div>
            )}
        </TeacherLayout>
    );
}
