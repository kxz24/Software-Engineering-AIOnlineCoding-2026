import React, { useState } from "react";
import { Link } from "react-router-dom";
import { StudentLayout } from "../../layouts/StudentLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { useClasses } from "../useClasses";
import { Routes } from "../../api/urls";
import { ApiError } from "../../api/client";
import { joinClass } from "../../api/classes";

const inputStyle: React.CSSProperties = { height: 32, fontSize: 12 };

function courseUrl(base: string, courseId: number) {
    return `${base}?course=${courseId}`;
}

/**
 * 学生课程首页：按课程展示考试、练习、讨论、资料和成绩入口。
 */
export function StudentClassesPage() {
    const { classes, loading, error, load } = useClasses();
    const [code, setCode] = useState("");
    const [joining, setJoining] = useState(false);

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
                           placeholder="输入课程邀请码"
                           value={code}
                           onChange={event => setCode(event.target.value.toUpperCase())}
                           onKeyDown={event => {
                               if (event.key === "Enter") {
                                   handleJoin();
                               }
                           }}/>
                    <button type="button" className="btn btn-primary"
                            disabled={joining || !code.trim()} onClick={handleJoin}>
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
                    <div className="card-body muted">还没有加入课程，请输入教师提供的邀请码。</div>
                </div>
            )}

            {!loading && !error && classes.length > 0 && (
                <div className="course-list">
                    {classes.map(item => {
                        const stats = item.stats;
                        return (
                            <div className="course-card" key={item.id}>
                                <div className="course-card-head">
                                    <div className="course-card-title">
                                        <Link className="course-name" to={Routes.courseDetail(item.id)}>
                                            {item.name}
                                        </Link>
                                        <span className="course-teacher">{item.owner}</span>
                                    </div>
                                    <span className="course-count">{item.memberCount} 名学生</span>
                                </div>
                                <div className="course-shortcuts">
                                    <Link className="course-shortcut" to={courseUrl(Routes.examList, item.id)}>
                                        <span className="label">考试</span>
                                        <span className="count">{stats?.examCount ?? 0}</span>
                                    </Link>
                                    <Link className="course-shortcut" to={courseUrl(Routes.practice, item.id)}>
                                        <span className="label">练习</span>
                                        <span className="count">{stats?.practiceCount ?? 0}</span>
                                        {(stats?.practicePending ?? 0) > 0 && (
                                            <span className="extra">待完成 {stats?.practicePending}</span>
                                        )}
                                    </Link>
                                    <Link className="course-shortcut" to={courseUrl(Routes.practice, item.id)}>
                                        <span className="label">讨论</span>
                                        <span className="count">{stats?.discussionCount ?? 0}</span>
                                        {(stats?.myDiscussionCount ?? 0) > 0 && (
                                            <span className="extra">我参与 {stats?.myDiscussionCount}</span>
                                        )}
                                    </Link>
                                    <Link className="course-shortcut" to={Routes.courseDetail(item.id)}>
                                        <span className="label">资料</span>
                                        <span className="count">{stats?.materialCount ?? 0}</span>
                                    </Link>
                                    <Link className="course-shortcut" to={courseUrl(Routes.reports, item.id)}>
                                        <span className="label">成绩</span>
                                    </Link>
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </StudentLayout>
    );
}
