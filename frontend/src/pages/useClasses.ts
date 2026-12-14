import { useEffect, useState } from "react";
import { CourseClass, fetchClasses } from "../api/classes";

export function useClasses() {
    const [classes, setClasses] = useState<CourseClass[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        const controller = new AbortController();
        const { signal } = controller;
        setLoading(true);
        setError(null);
        fetchClasses(false, signal)
            .then(result => {
                if (!signal.aborted) setClasses(result.classes);
            })
            .catch(e => {
                if (!signal.aborted) setError(e.message);
            })
            .finally(() => {
                if (!signal.aborted) setLoading(false);
            });
        return () => controller.abort();
    }, [attempt]);

    return { classes, setClasses, loading, error, load: () => setAttempt(n => n + 1) };
}
