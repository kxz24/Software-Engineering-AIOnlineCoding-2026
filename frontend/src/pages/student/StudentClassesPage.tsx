import React, { useState } from "react";
import { StudentLayout } from "../../layouts/StudentLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { useClasses } from "../useClasses";
import { ApiError } from "../../api/client";
import { joinClass } from "../../api/classes";

const inputStyle: React.CSSProperties = { height: 32, fontSize: 12 };

/**
 * 学生课程：查看已加入的课程，凭邀请码加入新课程。
 */
export function StudentClassesPage() {
    const { classes, setClasses, loading, error, load } = useClasses();
    const [code, setCode] = useState("");
    const [joining, setJoining] = useState(false);

    const handleJoin = () => {
        if (!code.trim() || joining || loading || error) {
            return;
        }
        setJoining(true);
        joinClass(code.trim())
            .then(result => {
                setCode("");
                toast(result.message, "success");
                const joined = result.class;
                setClasses(current => [joined, ...current.filter(item => item.id !== joined.id)]
                    .sort((a, b) => (b.updated || "").localeCompare(a.updated || "") || b.id - a.id));
            })
            .catch((e: ApiError) => toast(e.message, "warning"))
            .finally(() => setJoining(false));
    };

    return (
        <StudentLayout active="classes">
            <div className="page-head">
                <div>
                    <div className="page-title">我的课程</div>
                </div>
                <div className="page-actions">
                    <input className="input" style={{ ...inputStyle, width: 190 }}
                           placeholder="邀请码" disabled={joining}
                           value={code}
                           onChange={event => setCode(event.target.value.toUpperCase())}
                           onKeyDown={event => {
                               if (event.key === "Enter") {
                                   handleJoin();
                               }
                           }}/>
                    <button type="button" className="btn btn-primary" disabled={joining || loading || !!error || !code.trim()} onClick={handleJoin}>
                        <Icon name="plus" size={13}/>加入课程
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
                <div className="card">
                    <table className="table">
                        <thead>
                        <tr>
                            <th>课程</th>
                            <th>教师</th>
                            <th>人数</th>
                        </tr>
                        </thead>
                        <tbody>
                        {classes.map(item => (
                            <tr key={item.id}>
                                <td className="strong">{item.name}</td>
                                <td>{item.owner}</td>
                                <td>{item.memberCount}</td>
                            </tr>
                        ))}
                        </tbody>
                    </table>
                </div>
            )}
        </StudentLayout>
    );
}
