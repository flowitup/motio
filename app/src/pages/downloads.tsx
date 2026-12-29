import { CircleNotchIcon, DownloadSimpleIcon, GoogleDriveLogoIcon, WarningIcon } from "@phosphor-icons/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { Field } from "@/components/form";
import { HeadRow, HeadTitle, Notice, PageHead } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { JobList } from "@/pages/jobs";
import { useApi } from "@/lib/api";
import { t } from "@/i18n";

const LINK = /https?:\/\/[^\s<>"']+/g;

/**
 * Downloads: many links at once under a batch name (owner, 2026-12-29, from Poiiky). Each video is downloaded and,
 * when Google Drive is signed in, copied to Drive in Motio/<batch>/. The batch's progress shows below and in Jobs.
 */
export default function DownloadsPage() {
  const api = useApi()!;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [links, setLinks] = useState("");
  const [name, setName] = useState("");
  const drive = useQuery({ queryKey: ["drive"], queryFn: () => api.drive() });
  const count = useMemo(() => new Set(links.match(LINK) ?? []).size, [links]);
  const start = useMutation({
    mutationFn: () => api.startBatch({ links, name }),
    onSuccess: (r) => {
      if (r.count) setLinks("");
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
  const r = start.data;
  return (
    <>
      <PageHead>
        <HeadRow>
          <HeadTitle>{t.batch.title}</HeadTitle>
        </HeadRow>
      </PageHead>
      <section className="grid max-w-[860px] gap-4 px-4 pb-8 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <Field label={t.batch.links}>
          <Textarea value={links} onChange={(e) => setLinks(e.target.value)} placeholder={t.batch.linksPlaceholder} rows={8} className="font-mono text-[13px]" />
        </Field>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[240px] flex-1">
            <Field label={t.batch.name} hint={drive.data?.signed_in ? t.batch.drive(name.trim()) : undefined}>
              <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="2026-12-29" />
            </Field>
          </div>
          <Button onClick={() => start.mutate()} disabled={!count || start.isPending}>
            {start.isPending ? <CircleNotchIcon className="animate-spin" /> : <DownloadSimpleIcon weight="bold" />}
            {t.batch.start(count)}
          </Button>
        </div>
        {drive.isSuccess && !drive.data.signed_in && <Notice icon={<GoogleDriveLogoIcon className="size-[18px]" />}>{t.batch.noDrive}</Notice>}
        {start.error && (
          <Notice tone="danger" icon={<WarningIcon weight="bold" className="size-[18px]" />}>
            {start.error.message}
          </Notice>
        )}
        {r && (
          <Notice
            action={
              <Button size="sm" variant="secondary" onClick={() => navigate("/jobs")}>
                {t.scan.openJobs}
              </Button>
            }
          >
            {t.batch.started(r.count, r.batch)}
            {r.bad.length > 0 && <span className="mt-1 block text-ink-3">{t.batch.bad(r.bad.join(", "))}</span>}
          </Notice>
        )}
      </section>
      <section aria-label={t.jobs.title} className="px-4 pb-24 min-[1140px]:pr-6 min-[1140px]:pl-5">
        <JobList kind="download" limit={100} />
      </section>
    </>
  );
}
