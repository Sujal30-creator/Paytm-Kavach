import { VoiceQuestion } from "./HelpGuide";
import { AlertTriangleIcon, CheckIcon } from "@/components/Icons";
import { Amount } from "@/components/ui/Amount";
import type { IncidentCopy } from "@/lib/incidentCopy";
import { hostOf, safePhoneHref, safeResourceUrl } from "@/lib/incidentFacts";
import type { ActionView, ProtectionPlan, ResourceView } from "@/lib/incidentTypes";
import type { Language } from "@/lib/types";
import { Expandable } from "./Expandable";

interface ProtectionPlanViewProps {
  t: IncidentCopy;
  plan: ProtectionPlan;
  /** The interface language, for dates. Guidance text stays in the plan's own language. */
  language: Language;
  /** Heading level of the plan's own sections: 2 on the plan screen, 3 inside the incident overview. */
  level?: 2 | 3;
  /** Prefix for element ids, so two plans on one page never share ids. */
  idPrefix: string;
  /** The incident page shows the reported difference itself, higher up. */
  hideDiscrepancy?: boolean;
  /**
   * Incident page: the situation and every "Do this now" step stay visible. Follow-up steps, official contacts and
   * limits are one press away. Nothing is removed or reordered.
   */
  compact?: boolean;
  /** Plan screen: "On this page" links. `onCreate` jumps to the create-record action. */
  jump?: { onCreate?: () => void };
}

/** Move to a section heading: scroll it into view and focus it, without changing the URL. */
function jumpTo(id: string) {
  const target = document.getElementById(id);
  if (!target) return;
  target.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  target.focus({ preventScroll: true });
}

const DEVANAGARI = /[\u0900-\u097F]/;

/**
 * The server's protection plan, in the server's order. Kavach does not rank, filter or reword the guidance: it only
 * groups it by the priority the server gave ("immediate" first) and labels where each step comes from.
 */
export function ProtectionPlanView({ t, plan, language, level = 2, idPrefix, hideDiscrepancy = false, compact = false, jump }: ProtectionPlanViewProps) {
  const H = level === 2 ? "h2" : "h3";
  const immediate = plan.actions.filter((action) => action.priority === "immediate");
  const followUp = plan.actions.filter((action) => action.priority === "follow_up");
  const lang = plan.language;
  const resourcesById = new Map(plan.resources.map((resource) => [resource.id, resource]));
  const secondary = (
    <>
      {followUp.length > 0 ? (
        <ActionList t={t} title={t.plan.followUp} actions={followUp} tone="follow_up" H={H} id={`${idPrefix}-then`} resourcesById={resourcesById} language={language} />
      ) : null}
      <section className="k-resources" aria-labelledby={`${idPrefix}-resources`}>
        <H id={`${idPrefix}-resources`} tabIndex={-1} className="k-h3" lang={language}>
          {t.plan.resourcesTitle}
        </H>
        <p className="k-hint" lang={language}>
          {plan.resources.length > 0 ? t.plan.resourcesNote : t.plan.noResources}
        </p>
        {plan.resources.length > 0 ? (
          <ul className="k-resources__list">
            {plan.resources.map((resource) => (
              <li key={resource.id}>
                <OfficialResourceCard t={t} resource={resource} language={language} idPrefix={idPrefix} />
              </li>
            ))}
          </ul>
        ) : null}
      </section>
      {plan.needs_more_information.length > 0 ? (
        <section className="k-card k-needs" aria-labelledby={`${idPrefix}-needs`} lang={language}>
          <H id={`${idPrefix}-needs`} className="k-h3">
            {t.plan.needsTitle}
          </H>
          <ul className="k-list">
            {plan.needs_more_information.map((need) => (
              <li key={need}>{t.plan.needs[need]}</li>
            ))}
          </ul>
        </section>
      ) : null}
      <section className="k-plan__limits" aria-labelledby={`${idPrefix}-limits`}>
        <H id={`${idPrefix}-limits`} className="k-h4" lang={language}>
          {t.plan.limitsTitle}
        </H>
        <ul className="k-list">
          {plan.limitations.map((limitation) => (
            <li key={limitation.code}>{limitation.text}</li>
          ))}
        </ul>
        {/* meta.translation_note is the backend's internal review note (English, for developers). Its presence only
            says the Hindi guidance is unreviewed, which is told to the customer in their own words. */}
        {plan.meta.translation_note ? (
          <p className="k-hint" lang={language}>
            {t.plan.translationNote}
          </p>
        ) : null}
      </section>
    </>
  );
  return (
    <div className="k-plan" lang={lang}>
      <section className="k-card k-situation" aria-labelledby={`${idPrefix}-situation`}>
        <H id={`${idPrefix}-situation`} className="k-h2">
          {plan.situation.headline}
        </H>
        <p>{plan.situation.summary}</p>
        {plan.situation.note ? <p className="k-notice">{plan.situation.note}</p> : null}
      </section>
      {jump ? (
        <nav className="k-jumpnav" aria-label={t.plan.jumpTitle} lang={language}>
          <p className="k-jumpnav__title">{t.plan.jumpTitle}</p>
          <ul>
            {immediate.length > 0 ? (
              <li>
                <button type="button" className="k-jumpnav__link" onClick={() => jumpTo(`${idPrefix}-now`)}>
                  {t.plan.immediate}
                </button>
              </li>
            ) : null}
            {followUp.length > 0 ? (
              <li>
                <button type="button" className="k-jumpnav__link" onClick={() => jumpTo(`${idPrefix}-then`)}>
                  {t.plan.followUp}
                </button>
              </li>
            ) : null}
            <li>
              <button type="button" className="k-jumpnav__link" onClick={() => jumpTo(`${idPrefix}-resources`)}>
                {t.plan.jumpResources}
              </button>
            </li>
            {jump.onCreate ? (
              <li>
                <button type="button" className="k-jumpnav__link" onClick={jump.onCreate}>
                  {t.plan.jumpCreate}
                </button>
              </li>
            ) : null}
          </ul>
        </nav>
      ) : null}
      {plan.discrepancy && !hideDiscrepancy ? (
        <section className="k-card k-reported-diff" aria-labelledby={`${idPrefix}-diff`} lang={language}>
          <H id={`${idPrefix}-diff`} className="k-h3">
            {t.plan.discrepancyTitle}
          </H>
          <p className="k-reported-diff__row">
            <span>
              {plan.discrepancy.direction === "over"
                ? t.plan.discrepancyOver
                : plan.discrepancy.direction === "under"
                  ? t.plan.discrepancyUnder
                  : t.plan.discrepancyEqual}
            </span>
            <Amount amount={plan.discrepancy.difference} currency={plan.discrepancy.currency} size="xl" />
          </p>
          <p className="k-hint">{t.plan.discrepancyBasis}</p>
        </section>
      ) : null}
      {immediate.length > 0 && (
        <VoiceQuestion spokenLanguage={lang} actionLabel={language === "hi" ? "तुरंत उठाए जाने वाले कदम सुनें" : "Listen to immediate steps"}
          question={immediate.map(a=>a.text).join(" ")} />
      )}
      {immediate.length > 0 ? (
        <ActionList t={t} title={t.plan.immediate} actions={immediate} tone="immediate" H={H} id={`${idPrefix}-now`} resourcesById={resourcesById} language={language} />
      ) : null}
      {compact ? (
        <div lang={language}>
          <Expandable id={`${idPrefix}-more`} showLabel={t.overview.guidanceToggle.show} hideLabel={t.overview.guidanceToggle.hide}>
            <div className="k-plan__more" lang={lang}>
              {secondary}
            </div>
          </Expandable>
        </div>
      ) : (
        secondary
      )}
    </div>
  );
}

interface ActionListProps {
  t: IncidentCopy;
  title: string;
  actions: ActionView[];
  tone: "immediate" | "follow_up";
  H: "h2" | "h3";
  id: string;
  resourcesById: Map<string, ResourceView>;
  language: Language;
}

function ActionList({ t, title, actions, tone, H, id, resourcesById, language }: ActionListProps) {
  return (
    <section className={`k-actionsgroup k-actionsgroup--${tone}`} aria-labelledby={id}>
      <H id={id} tabIndex={-1} className="k-h3 k-actionsgroup__title" lang={language}>
        {tone === "immediate" ? <AlertTriangleIcon aria-hidden="true" /> : <CheckIcon aria-hidden="true" />}
        {title}
      </H>
      <ol className="k-actionlist">
        {actions.map((action) => (
          <li key={action.code} className="k-actioncard">
            <p className="k-actioncard__text">{action.text}</p>
            <p className="k-actioncard__meta" lang={language}>
              <span className={`k-chip ${action.basis === "official_guidance" ? "k-chip--info" : "k-chip--neutral"}`}>
                {t.plan.basis[action.basis]}
              </span>
              {action.resource_ids.some((rid) => resourcesById.has(rid)) ? <span className="k-hint">{t.plan.seeResource}</span> : null}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}

function formatDate(value: string, language: Language): string {
  const parsed = Date.parse(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed)) return value;
  return new Intl.DateTimeFormat(language === "hi" ? "hi-IN" : "en-IN", { dateStyle: "medium", timeZone: "UTC" }).format(parsed);
}

/**
 * One verified official resource, exactly as the server returned it. Links open only when the customer presses
 * them, only over https to an official host, and in a new tab with no opener. A phone number is a tel: link the
 * customer can choose to use. Nothing is opened, called or sent automatically.
 */
export function OfficialResourceCard({ t, resource, language, idPrefix }: { t: IncidentCopy; resource: ResourceView; language: Language; idPrefix: string }) {
  const url = safeResourceUrl(resource.url);
  const phone = safePhoneHref(resource.phone);
  const titleId = `${idPrefix}-res-${resource.id}`;
  const textLang = DEVANAGARI.test(resource.title) ? "hi" : undefined;
  return (
    <article className="k-resource" aria-labelledby={titleId}>
      <p className="k-resource__org">{resource.organisation}</p>
      <h4 id={titleId} className="k-h4 k-resource__title" lang={textLang}>
        {resource.title}
      </h4>
      <span className="k-chip k-chip--neutral" lang={language}>
        {t.resource.kind[resource.kind] ?? resource.kind}
      </span>
      <dl className="k-resource__facts">
        <div>
          <dt lang={language}>{t.resource.scope}</dt>
          <dd>{resource.scope}</dd>
        </div>
        <div>
          <dt lang={language}>{t.resource.limits}</dt>
          <dd>{resource.limitations}</dd>
        </div>
      </dl>
      <div className="k-resource__actions" lang={language}>
        {url ? (
          <a className="k-btn k-btn--secondary" href={url} target="_blank" rel="noopener noreferrer">
            <span>
              {t.resource.open(hostOf(url))} <span className="k-sr-only">{t.resource.opensNew}</span>
            </span>
          </a>
        ) : null}
        {phone && resource.phone ? (
          <a className="k-btn k-btn--secondary" href={phone}>
            <span>{t.resource.call(resource.phone)}</span>
          </a>
        ) : null}
        {resource.url && !url ? <p className="k-hint">{t.resource.unsafe}</p> : null}
      </div>
      <p className="k-hint" lang={language}>
        {t.resource.checked(formatDate(resource.last_checked, language))}
      </p>
    </article>
  );
}
