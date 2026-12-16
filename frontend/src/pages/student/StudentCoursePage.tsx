import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { StudentLayout } from "../../layouts/StudentLayout";
import { Icon } from "../../components/Icon";
import { toast } from "../../components/Toast";
import { Routes } from "../../api/urls";
import { ApiError } from "../../api/client";
import {
    CourseClass,
    CourseMaterial,
    downloadCourseMaterial,
    fetchCourseMaterials,
} from "../../api/classes";

/**
 * 学生课程资料页：查看课程基本信息和教师发布的资料。
 */
export function StudentCoursePage() {
    const { courseId } = useParams<{ courseId: string }>();
    const numericId = Number(courseId);
    const [course, setCourse] = useState<CourseClass | null>(null);
    const [materials, setMaterials] = useState<CourseMaterial[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const load = () => {
        setLoading(true);
        setError(null);
        fetchCourseMaterials(numericId)
            .then(result => {
                setCourse(result.course);
                setMaterials(result.materials);
                setLoading(false);
            })
            .catch((e: ApiError) => {
                setError(e.message);
                setLoading(false);
            });
    };

    useEffect(load, [numericId]);

    return (
        <StudentLayout active="classes">
            {loading && (
                <div className="card"><div className="card-body muted">加载中…</div></div>
            )}
            {!loading && error && (
                <div className="card" style={{ borderColor: "#fecaca" }}>
                    <div className="card-body" style={{ color: "#b91c1c", fontSize: 12 }}>
                        <Icon name="alert-triangle" size={13}/> {error}
                        <span className="link" style={{ marginLeft: 10 }} onClick={load}>重试</span>
                    </div>
                </div>
            )}
            {!loading && !error && course && (
                <>
                    <div className="page-head">
                        <div>
                            <div className="page-title">{course.name}</div>
                            <div className="page-sub">{course.owner} · {course.memberCount} 名学生</div>
                        </div>
                        <div className="page-actions">
                            <Link className="btn btn-secondary" to={Routes.classes}>
                                <Icon name="arrow-left" size={14}/>返回我的课程
                            </Link>
                        </div>
                    </div>

                    <div className="card">
                        <div className="card-head">
                            <div className="card-title">课程资料</div>
                            <span className="badge gray">{materials.length}</span>
                        </div>
                        <div className="card-body">
                            {materials.length === 0 && (
                                <div className="muted" style={{ fontSize: 12 }}>暂无资料</div>
                            )}
                            {materials.map(item => (
                                <div key={item.id} style={{
                                    padding: "10px 0",
                                    borderBottom: "1px solid #f1f5f9",
                                }}>
                                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                                        <span className="strong">{item.title}</span>
                                        {item.url && (
                                            <a className="link" href={item.url} target="_blank" rel="noreferrer">
                                                链接
                                            </a>
                                        )}
                                        {item.hasFile && (
                                            <span className="link"
                                                  onClick={() => downloadCourseMaterial(
                                                      numericId, item.id, item.fileName || item.title
                                                  ).catch((e: ApiError) => toast(e.message, "warning"))}>
                                                {item.fileName || "下载附件"}
                                            </span>
                                        )}
                                    </div>
                                    {item.description && (
                                        <div className="muted" style={{ fontSize: 12, marginTop: 4, whiteSpace: "pre-wrap" }}>
                                            {item.description}
                                        </div>
                                    )}
                                </div>
                            ))}
                        </div>
                    </div>
                </>
            )}
        </StudentLayout>
    );
}
