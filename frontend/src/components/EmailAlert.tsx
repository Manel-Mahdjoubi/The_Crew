// "Send email alert" for one incident. The backend holds the provider key and the administrator
// recipient(s); this component never sends an address and never sees a secret.
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ExternalLink, Mail } from "lucide-react";
import { useEffect } from "react";
import { api, emailPreviewUrl } from "../api/client";
import type { IncidentDetail } from "../api/types";
import { INFORMATIONAL_TYPES } from "../lib/notifications";
import { Note, Panel } from "./ui";

const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

export function EmailAlertPanel({ inc }: { inc: IncidentDetail }) {
  const status = useQuery({ queryKey: ["email-status"], queryFn: api.emailStatus, staleTime: 30_000 });
  const send = useMutation({ mutationFn: () => api.sendIncidentEmail(inc.incident_id) });
  const { reset } = send;
  useEffect(() => reset(), [inc.incident_id, reset]);

  const informational = INFORMATIONAL_TYPES.includes(inc.incident_type);
  const configured = status.data?.configured === true;
  const blocked = informational || !configured || send.isPending;
  const recipients = status.data?.recipients.join(", ");

  return (
    <Panel id="email-alert" title="Email alert" aside="To the configured administrator">
      <p className="text-[0.8125rem] leading-relaxed text-ink-soft">
        Sends this incident to the administrator address configured on the server
        {configured && recipients ? <> (<span className="num font-medium text-ink">{recipients}</span>)</> : null}.
        The email states that it is a historical evaluation alert, not a real-time alert.
      </p>

      {informational ? (
        <div className="mt-3"><Note>Atypical-pattern incidents are informational (lower confidence) and are not emailed.</Note></div>
      ) : status.isLoading ? (
        <p className="mt-3 text-[0.8125rem] text-muted" role="status">Checking the email configuration…</p>
      ) : status.error ? (
        <div className="mt-3"><Note tone="caution">The email configuration could not be checked: {(status.error as Error).message}</Note></div>
      ) : !configured ? (
        <div className="mt-3" data-testid="email-not-configured"><Note tone="caution">{status.data?.message}</Note></div>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={blocked} aria-busy={send.isPending} onClick={() => send.mutate()}
          className="inline-flex h-9 items-center gap-2 rounded-sm bg-brand px-3.5 text-[0.8125rem] font-medium text-white hover:bg-brand-ink disabled:cursor-not-allowed disabled:bg-rule disabled:text-muted">
          <Mail aria-hidden className="size-4" />
          {send.isPending ? "Sending…" : send.isSuccess ? "Send again" : "Send email alert"}
        </button>
        <a href={emailPreviewUrl(inc.incident_id)} target="_blank" rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-[0.8125rem] font-medium text-brand-ink hover:underline">
          Preview email <ExternalLink aria-hidden className="size-3.5" />
        </a>
      </div>

      <div aria-live="polite">
        {send.isSuccess && (
          <p data-testid="email-sent" className="mt-3 flex items-start gap-2 rounded-md border border-resolved/30 bg-resolved-soft px-3 py-2 text-[0.8125rem] text-resolved">
            <CheckCircle2 aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>Email alert sent to {send.data.recipients.join(", ")} at {time(send.data.sent_at)}.
              <span className="block text-xs opacity-80">Provider message id {send.data.provider_id}</span></span>
          </p>
        )}
        {send.isError && (
          <p role="alert" data-testid="email-error" className="mt-3 flex items-start gap-2 rounded-md border border-active/30 bg-active-soft px-3 py-2 text-[0.8125rem] text-active">
            <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>The email alert was not sent. {(send.error as Error).message}</span>
          </p>
        )}
      </div>
    </Panel>
  );
}
