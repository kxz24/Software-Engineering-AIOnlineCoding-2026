import React, { useEffect, useRef, useState } from "react";
import { useHistory } from "react-router-dom";
import { useSelector } from "react-redux";
import { Store } from "../../store";
import { TeacherLayout } from "../../layouts/TeacherLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { Routes } from "../../api/urls";
import { useClasses } from "../useClasses";
import { ApiError } from "../../api/client";
import {
    CourseClass,
    CourseMaterial,
    StudentSearchResult,
    addClassMembers,
    createClass,
    createCourseMaterial,
    deleteCourseMaterial,
    downloadCourseMaterial,
    fetchCourseMaterials,
    regenerateClassCode,
    removeClassMember,
    reviewClass,
    searchStudents,
} from "../../api/classes";

const inputStyle: React.CSSProperties = { height: 36, fontSize: 14 };

/**
 * 教师课程管理：创建课程、生成邀请码、搜索并加入学生、移除成员。
 */
export function ClassManagePage() {
    const history = useHistory();
    const user = useSelector((s: Store) => s.user);
    const isAdmin = user?.role === "admin";
    const { classes, setClasses, loading, error, load } = useClasses();
    const [selectedId, setSelectedId] = useState<number | null>(null);
    const [newName, setNewName] = useState("");
    const newNameRef = useRef<HTMLInputElement>(null);
    const [keyword, setKeyword] = useState("");
    const [results, setResults] = useState<StudentSearchResult[]>([]);
    const [busy, setBusy] = useState(false);
    const [materials, setMaterials] = useState<CourseMaterial[]>([]);
    const [materialTitle, setMaterialTitle] = useState("");
    const [materialUrl, setMaterialUrl] = useState("");
    const [materialDescription, setMaterialDescription] = useState("");
    const [materialFile, setMaterialFile] = useState<File | null>(null);
    const materialFileRef = useRef<HTMLInputElement>(null);
    const [materialBusy, setMaterialBusy] = useState(false);

    const selected = classes.find(item => item.id === selectedId) || classes[0];

    const courseId = selected?.id;
    useEffect(() => {
        if (courseId == null) {
            setMaterials([]);
            return;
        }
        let cancelled = false;
        setMaterials([]);
        fetchCourseMaterials(courseId)
            .then(result => { if (!cancelled) setMaterials(result.materials); })
            .catch(() => { if (!cancelled) setMaterials([]); });
        return () => { cancelled = true; };
    }, [courseId]);

    const replaceClass = (next: CourseClass) => {
        setClasses(current => current.map(item => item.id === next.id ? next : item));
    };

    const searchId = useRef(0);
    const resetSearch = (value = "") => {
        searchId.current += 1;
        setKeyword(value);
        setResults([]);
    };

    const handleCreate = () => {
        if (busy || loading) return;
        if (error) {
            load();
            return;
        }
        const name = newName.trim();
        if (!name || name.length > 80) {
            toast(name ? "课程名称不能超过 80 个字符" : "请输入课程名称", "warning");
            newNameRef.current?.focus();
            return;
        }
        setBusy(true);
        createClass(name)
            .then(result => {
                setClasses(current => [result, ...current.filter(item => item.id !== result.id)]);
                resetSearch();
                setSelectedId(result.id);
                setNewName("");
                toast(isAdmin ? "课程已创建" : "课程已创建，等待管理员审批", "success");
                load();
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setBusy(false));
    };

    const handleAddMaterial = () => {
        if (!selected || materialBusy) {
            return;
        }
        if (!materialTitle.trim()) {
            toast("请输入资料标题", "warning");
            return;
        }
        setMaterialBusy(true);
        createCourseMaterial(selected.id, {
            title: materialTitle.trim(),
            url: materialUrl.trim(),
            description: materialDescription.trim(),
            file: materialFile,
        })
            .then(result => {
                setMaterials(current => [result, ...current]);
                setMaterialTitle("");
                setMaterialUrl("");
                setMaterialDescription("");
                setMaterialFile(null);
                if (materialFileRef.current) {
                    materialFileRef.current.value = "";
                }
                toast("资料已添加", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setMaterialBusy(false));
    };

    const handleDeleteMaterial = (material: CourseMaterial) => {
        if (!selected || materialBusy || !window.confirm(`删除资料「${material.title}」？`)) {
            return;
        }
        setMaterialBusy(true);
        deleteCourseMaterial(selected.id, material.id)
            .then(() => {
                setMaterials(current => current.filter(item => item.id !== material.id));
                toast("资料已删除", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setMaterialBusy(false));
    };

    const handleReview = (action: "approve" | "reject") => {
        if (!selected || busy) {
            return;
        }
        setBusy(true);
        reviewClass(selected.id, action)
            .then(result => {
                replaceClass(result);
                toast(action === "approve" ? "已通过审批" : "已驳回", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setBusy(false));
    };

    const handleSearch = () => {
        if (!keyword.trim()) {
            setResults([]);
            return;
        }
        const id = ++searchId.current;
        searchStudents(keyword.trim())
            .then(result => {
                if (id === searchId.current) {
                    setResults(result.students);
                }
            })
            .catch((e: ApiError) => {
                if (id === searchId.current) {
                    toast(e.message, "warning");
                }
            });
    };

    const handleAdd = (student: StudentSearchResult) => {
        if (!selected || busy || selected.status !== "approved") {
            return;
        }
        setBusy(true);
        addClassMembers(selected.id, [student.username])
            .then(result => {
                replaceClass(result.class);
                setResults(current => current.filter(item => item.id !== student.id));
                toast(result.added ? "已加入课程" : "学生已在课程中", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setBusy(false));
    };

    const handleRemove = (studentId: number) => {
        if (!selected || busy || !window.confirm("从课程中移除该学生？")) {
            return;
        }
        setBusy(true);
        removeClassMember(selected.id, studentId)
            .then(result => {
                replaceClass(result.class);
                toast("已移除", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setBusy(false));
    };

    const handleCode = () => {
        if (!selected || busy) {
            return;
        }
        setBusy(true);
        regenerateClassCode(selected.id)
            .then(result => {
                replaceClass(result);
                toast("邀请码已更新", "success");
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setBusy(false));
    };

    const copyCode = () => {
        if (!selected) {
            return;
        }
        const code = selected.inviteCode || "";
        if (navigator.clipboard) {
            navigator.clipboard.writeText(code)
                .then(() => toast("邀请码已复制", "success"))
                .catch(() => toast(`邀请码：${code}`, "warning"));
        } else {
            toast(`邀请码：${code}`, "warning");
        }
    };

    return (
        <TeacherLayout breadcrumb={["工作台", "课程管理"]}>
            <div className="page-head">
                <div>
                    <div className="page-title">课程管理</div>
                </div>
                <div className="page-actions">
                    <input ref={newNameRef} aria-label="课程名称" className="input" style={{ width: 210 }}
                           placeholder="课程名称" disabled={busy}
                           value={newName}
                           onChange={event => setNewName(event.target.value)}
                           onKeyDown={event => {
                               if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                                   handleCreate();
                               }
                           }}/>
                    <button type="button" className="btn btn-primary" disabled={busy || loading} onClick={handleCreate}>
                        {loading ? "加载中…" : error ? "重新加载课程" : busy ? "创建中…" :
                            <><Icon name="plus" size={15}/>新建课程</>}
                    </button>
                </div>
            </div>

            {error && (
                <div className="card" style={{ borderColor: "#fecaca", marginBottom: 14 }}>
                    <div className="card-body" style={{ color: "var(--danger)", fontSize: 14 }}>
                        <Icon name="alert-triangle" size={13}/> {error}
                        <span className="link" style={{ marginLeft: 10 }} onClick={load}>重试</span>
                    </div>
                </div>
            )}

            {loading && (
                <div className="card"><div className="card-body muted">加载中…</div></div>
            )}

            {!loading && !error && classes.length === 0 && (
                <div className="card">
                    <div className="card-body muted">暂无课程</div>
                </div>
            )}

            {!loading && !error && classes.length > 0 && (
                <div className="form-grid course-management">
                    <div className="card">
                        <div className="card-head">
                            <div className="card-title">课程列表</div>
                            <span className="badge gray">{classes.length}</span>
                        </div>
                        <div className="card-body" style={{ paddingTop: 8 }}>
                            {classes.map(item => (
                                <div key={item.id}
                                     className={"submission-history-item" + (selected?.id === item.id ? " active" : "")}
                                     onClick={() => {
                                         if (item.id !== selected?.id) {
                                             resetSearch();
                                             setSelectedId(item.id);
                                         }
                                     }}>
                                    <span className="strong">{item.name}</span>
                                    {item.status !== "approved" && (
                                        <span className={"badge " + (item.status === "pending" ? "amber" : "red")}>
                                            {item.statusLabel}
                                        </span>
                                    )}
                                    <span className="muted" style={{ marginLeft: "auto", fontSize: 13 }}>
                                        {item.memberCount} 人
                                    </span>
                                </div>
                            ))}
                        </div>
                    </div>

                    {selected && (
                        <div className="card">
                            <div className="card-head">
                                <div>
                                    <div className="card-title">{selected.name}</div>
                                    <div className="card-sub">教师：{selected.owner}</div>
                                </div>
                                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                                    <span className={"badge " + (selected.status === "approved" ? "green" : selected.status === "pending" ? "amber" : "red")}>
                                        {selected.statusLabel}
                                    </span>
                                    <span className="badge blue">{selected.memberCount} 人</span>
                                </div>
                            </div>
                            <div className="card-body">
                                {selected.status !== "approved" && (
                                    <div className="card" style={{ marginBottom: 12, borderColor: "#fde68a", background: "#fffbeb" }}>
                                        <div className="card-body" style={{ fontSize: 14, color: "#92400e", display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                                            <span>
                                                {selected.status === "pending"
                                                    ? "等待管理员审批，通过后才能添加学生和发布考试。"
                                                    : "管理员已驳回该课程。"}
                                            </span>
                                            {isAdmin && (
                                                <span style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
                                                    <button type="button" className="btn btn-primary btn-sm"
                                                            disabled={busy} onClick={() => handleReview("approve")}>
                                                        通过
                                                    </button>
                                                    {selected.status === "pending" && (
                                                        <button type="button" className="btn btn-secondary btn-sm"
                                                                disabled={busy} onClick={() => handleReview("reject")}>
                                                            驳回
                                                        </button>
                                                    )}
                                                </span>
                                            )}
                                        </div>
                                    </div>
                                )}
                                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                                    <span className="muted" style={{ fontSize: 14 }}>邀请码</span>
                                    <span className="strong" style={{ fontFamily: "Consolas, monospace", letterSpacing: 1 }}>
                                        {selected.inviteCode}
                                    </span>
                                    <span className="link" onClick={copyCode}>复制</span>
                                    <span className="link" onClick={handleCode}>重新生成</span>
                                </div>

                                {selected.status === "approved" && (
                                <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
                                    <input className="input" style={{ ...inputStyle, flex: 1 }}
                                           placeholder="按学号或姓名搜索学生"
                                           value={keyword}
                                           onChange={event => resetSearch(event.target.value)}
                                           onKeyDown={event => {
                                               if (event.key === "Enter") {
                                                   handleSearch();
                                               }
                                           }}/>
                                    <button type="button" className="btn btn-secondary" disabled={!keyword.trim()} onClick={handleSearch}>
                                        <Icon name="search" size={13}/>搜索
                                    </button>
                                </div>
                                )}
                                {selected.status === "approved" && results.length > 0 && (
                                    <div style={{ marginTop: 8 }}>
                                        {results.map(student => (
                                            <div key={student.id} style={{
                                                display: "flex", alignItems: "center", gap: 8,
                                                padding: "6px 0", borderBottom: "1px solid var(--shade)",
                                            }}>
                                                <span className="strong">{student.nickname}</span>
                                                <span className="muted" style={{ fontSize: 13 }}>{student.username}</span>
                                                <span className="link" style={{ marginLeft: "auto" }}
                                                      onClick={() => handleAdd(student)}>
                                                    加入课程
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                )}

                                <div className="card-head" style={{ padding: "16px 0 8px" }}>
                                    <div className="card-title">课程资料</div>
                                    <span className="badge gray">{materials.length}</span>
                                </div>
                                {materials.length > 0 && (
                                    <div style={{ marginBottom: 10 }}>
                                        {materials.map(item => (
                                            <div key={item.id} style={{
                                                display: "flex", alignItems: "center", gap: 8,
                                                padding: "6px 0", borderBottom: "1px solid var(--shade)",
                                            }}>
                                                <span className="strong">{item.title}</span>
                                                {item.url && (
                                                    <a className="link" href={item.url} target="_blank" rel="noreferrer">
                                                        链接
                                                    </a>
                                                )}
                                                {item.hasFile && (
                                                    <span className="link"
                                                          onClick={() => selected && downloadCourseMaterial(
                                                              selected.id, item.id, item.fileName || item.title
                                                          ).catch((e: ApiError) => toast(e.message, "warning"))}>
                                                        {item.fileName}
                                                    </span>
                                                )}
                                                <span className="link" style={{ marginLeft: "auto", color: "var(--danger)" }}
                                                      onClick={() => handleDeleteMaterial(item)}>
                                                    删除
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                )}
                                <div style={{ display: "grid", gap: 8, marginBottom: 10 }}>
                                    <input className="input" style={inputStyle}
                                           placeholder="资料标题"
                                           value={materialTitle}
                                           onChange={event => setMaterialTitle(event.target.value)}/>
                                    <input className="input" style={inputStyle}
                                           placeholder="资料链接（可选，http:// 或 https://）"
                                           value={materialUrl}
                                           onChange={event => setMaterialUrl(event.target.value)}/>
                                    <textarea className="input" style={{ minHeight: 54, fontSize: 14, padding: "6px 8px" }}
                                              placeholder="资料说明（可选）"
                                              value={materialDescription}
                                              onChange={event => setMaterialDescription(event.target.value)}/>
                                    <input ref={materialFileRef} type="file"
                                           accept=".pdf,.ppt,.pptx,.doc,.docx,.xls,.xlsx,.txt,.md,.zip,.rar,.7z,.png,.jpg,.jpeg,.gif"
                                           onChange={event => setMaterialFile(event.target.files ? event.target.files[0] : null)}/>
                                    {materialFile && (
                                        <div className="muted" style={{ fontSize: 13 }}>
                                            {materialFile.name}
                                        </div>
                                    )}
                                    <div>
                                        <button type="button" className="btn btn-secondary btn-sm"
                                                disabled={materialBusy}
                                                onClick={handleAddMaterial}>
                                            <Icon name="plus" size={12}/>添加资料
                                        </button>
                                    </div>
                                </div>

                                <div className="card-head" style={{ padding: "16px 0 8px" }}>
                                    <div className="card-title">学生名单</div>
                                </div>
                                {selected.members && selected.members.length > 0 ? (
                                    <table className="table">
                                        <thead>
                                        <tr>
                                            <th>学号</th>
                                            <th>姓名</th>
                                            <th style={{ width: 70 }}>操作</th>
                                        </tr>
                                        </thead>
                                        <tbody>
                                        {selected.members.map(member => (
                                            <tr key={member.id}>
                                                <td>{member.username}</td>
                                                <td>{member.nickname}</td>
                                                <td>
                                                    <span className="link" style={{ color: "var(--danger)" }}
                                                          onClick={() => handleRemove(member.id)}>
                                                        移除
                                                    </span>
                                                </td>
                                            </tr>
                                        ))}
                                        </tbody>
                                    </table>
                                ) : (
                                    <div className="muted" style={{ fontSize: 14 }}>暂无学生</div>
                                )}
                            </div>
                        </div>
                    )}
                </div>
            )}

            <div style={{ marginTop: 14 }}>
                <span className="link" onClick={() => history.push(Routes.examManage)}>返回考试管理</span>
            </div>
        </TeacherLayout>
    );
}
