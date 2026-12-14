import React, { useRef, useState } from "react";
import { useHistory } from "react-router-dom";
import { TeacherLayout } from "../../layouts/TeacherLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { Routes } from "../../api/urls";
import { useClasses } from "../useClasses";
import { ApiError } from "../../api/client";
import {
    CourseClass,
    StudentSearchResult,
    addClassMembers,
    createClass,
    regenerateClassCode,
    removeClassMember,
    searchStudents,
} from "../../api/classes";

const inputStyle: React.CSSProperties = { height: 32, fontSize: 12 };

/**
 * 教师课程管理：创建课程、生成邀请码、搜索并加入学生、移除成员。
 */
export function ClassManagePage() {
    const history = useHistory();
    const { classes, setClasses, loading, error, load } = useClasses();
    const [selectedId, setSelectedId] = useState<number | null>(null);
    const [newName, setNewName] = useState("");
    const [keyword, setKeyword] = useState("");
    const [results, setResults] = useState<StudentSearchResult[]>([]);
    const [busy, setBusy] = useState(false);

    const selected = classes.find(item => item.id === selectedId) || classes[0];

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
        if (!newName.trim() || busy || loading || error) {
            return;
        }
        setBusy(true);
        createClass(newName.trim())
            .then(result => {
                setClasses(current => [result, ...current]);
                resetSearch();
                setSelectedId(result.id);
                setNewName("");
                toast("课程已创建", "success");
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
        if (!selected || busy) {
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
                    <input className="input" style={{ ...inputStyle, width: 190 }}
                           placeholder="课程名称" disabled={busy}
                           value={newName}
                           onChange={event => setNewName(event.target.value)}
                           onKeyDown={event => {
                               if (event.key === "Enter") {
                                   handleCreate();
                               }
                           }}/>
                    <button type="button" className="btn btn-primary" disabled={busy || loading || !!error || !newName.trim()} onClick={handleCreate}>
                        <Icon name="plus" size={13}/>新建课程
                    </button>
                </div>
            </div>

            {error && (
                <div className="card" style={{ borderColor: "#fecaca", marginBottom: 14 }}>
                    <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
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
                <div className="form-grid two">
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
                                    <span className="muted" style={{ marginLeft: "auto", fontSize: 11 }}>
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
                                <span className="badge blue">{selected.memberCount} 人</span>
                            </div>
                            <div className="card-body">
                                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                                    <span className="muted" style={{ fontSize: 12 }}>邀请码</span>
                                    <span className="strong" style={{ fontFamily: "Consolas, monospace", letterSpacing: 1 }}>
                                        {selected.inviteCode}
                                    </span>
                                    <span className="link" onClick={copyCode}>复制</span>
                                    <span className="link" onClick={handleCode}>重新生成</span>
                                </div>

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
                                {results.length > 0 && (
                                    <div style={{ marginTop: 8 }}>
                                        {results.map(student => (
                                            <div key={student.id} style={{
                                                display: "flex", alignItems: "center", gap: 8,
                                                padding: "6px 0", borderBottom: "1px solid #f1f5f9",
                                            }}>
                                                <span className="strong">{student.nickname}</span>
                                                <span className="muted" style={{ fontSize: 11 }}>{student.username}</span>
                                                <span className="link" style={{ marginLeft: "auto" }}
                                                      onClick={() => handleAdd(student)}>
                                                    加入课程
                                                </span>
                                            </div>
                                        ))}
                                    </div>
                                )}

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
                                                    <span className="link" style={{ color: "#dc2626" }}
                                                          onClick={() => handleRemove(member.id)}>
                                                        移除
                                                    </span>
                                                </td>
                                            </tr>
                                        ))}
                                        </tbody>
                                    </table>
                                ) : (
                                    <div className="muted" style={{ fontSize: 12 }}>暂无学生</div>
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
