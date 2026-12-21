import { StudioWorkspace } from '@/components/studio/StudioWorkspace';
export default function StudioPage({ params }: { params: { projectId: string } }) { return <StudioWorkspace projectId={params.projectId} />; }
