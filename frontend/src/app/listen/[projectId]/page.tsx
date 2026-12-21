"use client";

import { useEffect, useState } from "react";
import { InlineAudition } from "@/components/studio/InlineAudition";
import styles from "@/components/studio/InlineAudition.module.css";
import { api } from "@/lib/api-client";
import type { ProjectDetail } from "@/types/studio";

export default function ListenPage({ params: { projectId } }: { params: { projectId: string } }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!/^proj_[a-f0-9]{32}$/.test(projectId)) { setFailed(true); return; }
    const request = new AbortController();
    setFailed(false);
    api.project(projectId, request.signal).then(data => {
      if (request.signal.aborted) return;
      if (data.project_id === projectId && data.hook_versions.some(t => t.instrumental)) setProject(data);
      else setFailed(true);
    }).catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [projectId, attempt]);
  return <main className={styles.page} id="main-content">
    {failed ? <button type="button" className="secondary-button" onClick={() => setAttempt(a => a + 1)}>
      试听暂不可用，点此重试</button> :
      <InlineAudition key={projectId} project={project?.project_id === projectId ? project : null}/>}
  </main>;
}
