import React, { useEffect, useState } from "react";
import { StudentLayout } from "../../layouts/StudentLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { ApiError } from "../../api/client";
import { CourseClass, fetchClasses, joinClass } from "../../api/classes";

const inputStyle: React.CSSProperties = { height: 32, fontSize: 12 };

/**
 * 学生课程：查看已加入的课程，凭邀请码加入新课程。
 */
export function StudentClassesPage() {
    const [classes, setClasses] = useState<CourseClass[]>([]);
    const [code, setCode] = useState("");
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [joining, setJoining] = useState(false);

    const load = () => {
        setLoading(true);
        setError(null);
        fetchClasses()
            .then(result => {
                setClasses(result.classes);
                setLoading(false);
            })
            .catch((e: ApiError) => {
                setError(e.message);
                setLoading(false);
            });
    };

    useEffect(load, []);

    const handleJoin = () => {
        if (!code.trim() || joining) {
            return;
        }
        setJoining(true);
        joinClass(code.trim())
            .then(result => {
                setCode("");
                toast(result.message, "success");
                load();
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
                           placeholder="输入邀请码"
                           value={code}
                           onChange={event => setCode(event.target.value.toUpperCase())}
                           onKeyDown={event => {
                               if (event.key === "Enter") {
                                   handleJoin();
                               }
                           }}/>
                    <button type="button" className="btn btn-primary" disabled={joining} onClick={handleJoin}>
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

            {!loading && classes.length === 0 && (
                <div className="card">
                    <div className="card-body muted">还没有加入课程。请向教师获取邀请码。</div>
                </div>
            )}

            {!loading && classes.length > 0 && (
                <div className="card">
                    <div className="card-head">
                        <div className="card-title">已加入的课程</div>
                        <span className="badge gray">{classes.length}</span>
                    </div>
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
