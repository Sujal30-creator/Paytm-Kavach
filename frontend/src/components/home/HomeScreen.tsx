"use client";

import {
  AlertCircleIcon,
  ChartBarsIcon,
  CheckIcon,
  DirectionIcon,
  ChevronDownIcon,
  DocumentIcon,
  LifebuoyIcon,
  LockIcon,
  MessageIcon,
  RupeeIcon,
  ShieldIcon,
  UploadImageIcon,
} from "@/components/Icons";
import { useState } from "react";
import { Button } from "@/components/ui/Button";
import type { Copy } from "@/lib/copy";
import { GUIDED_SCENARIOS, SCENARIO_COPY, type GuidedScenario, type ScenarioIcon } from "@/lib/guidedScenarios";
import { SAMPLE_MESSAGES } from "@/lib/samples";
import type { Language } from "@/lib/types";

export type InputMode = "text" | "image";

interface HomeScreenProps {
  copy: Copy;
  language: Language;
  onStartCheck: (mode: InputMode, sampleId?: string) => void;
  /** Opens the guided help journey (standalone: no analysis needed). */
  onStartHelp: () => void;
  /** Opens the interactive personalised anomaly simulator. */
  onStartAnomalyDemo?: () => void;
  /** Starts a guided scenario: it prepares synthetic input only; the customer runs every check. */
  onStartScenario?: (scenario: GuidedScenario) => void;
  /** Present only while an incident from this session is held in memory. */
  resume?: { demoReference: string; onResume: () => void } | null;
}

export function HomeScreen({ copy, language, onStartCheck, onStartHelp, onStartAnomalyDemo, onStartScenario, resume }: HomeScreenProps) {
  const home = copy.home;
  const sc = SCENARIO_COPY[language];
  const [showAll, setShowAll] = useState(false);
  const start = (scenario: GuidedScenario) => {
    if (scenario.start.kind === "help") onStartHelp();
    else if (scenario.start.kind === "simulator") onStartAnomalyDemo?.();
    else onStartScenario?.(scenario);
  };
  const card = (scenario: GuidedScenario) => {
    const c = scenario.copy[language];
    return (
      <li key={scenario.id}>
        <button
          type="button"
          className="k-scenario"
          data-scenario={scenario.id}
          aria-label={`${c.title}. ${c.body} ${c.action}`}
          onClick={() => start(scenario)}
        >
          <span className={`k-scenario__icon k-scenario__icon--${scenario.icon}`} aria-hidden="true">
            <ScenarioGlyph icon={scenario.icon} />
          </span>
          <span className="k-scenario__text">
            <span className="k-scenario__tag">{c.tag}</span>
            <strong className="k-scenario__title">{c.title}</strong>
            <span className="k-scenario__body">{c.body}</span>
            <span className="k-scenario__action">{c.action} →</span>
          </span>
        </button>
      </li>
    );
  };
  const featured = GUIDED_SCENARIOS.filter((s) => s.featured);
  const more = GUIDED_SCENARIOS.filter((s) => !s.featured);

  return (
    <div className="k-home">
      <div className="k-home__primary">
        <section className="k-intro" aria-labelledby="home-heading">
          <h1 id="home-heading" tabIndex={-1} data-screen-heading className="k-h1">
            {home.headline}
          </h1>
          <p className="k-lead">{home.lead}</p>
        </section>

        <section className="k-card k-check" aria-labelledby="check-heading">
          <h2 id="check-heading" className="k-h2">
            {home.checkTitle}
          </h2>
          <p className="k-muted">{home.checkLead}</p>
          <div className="k-choices">
            <button type="button" className="k-choice" onClick={() => onStartCheck("text")}>
              <span className="k-choice__icon">
                <MessageIcon aria-hidden="true" />
              </span>
              <span className="k-choice__text">
                <strong>{home.pasteTitle}</strong>
                <small>{home.pasteHint}</small>
              </span>
            </button>
            <button type="button" className="k-choice" onClick={() => onStartCheck("image")}>
              <span className="k-choice__icon">
                <UploadImageIcon aria-hidden="true" />
              </span>
              <span className="k-choice__text">
                <strong>{home.uploadTitle}</strong>
                <small>{home.uploadHint}</small>
              </span>
            </button>
          </div>

          <details className="k-samples">
            <summary className="k-samples__summary">
              <span>{home.samplesTitle}</span>
              <ChevronDownIcon className="k-samples__chevron" />
            </summary>
            <p className="k-hint">{home.samplesHint}</p>
            <ul className="k-samples__list">
              {SAMPLE_MESSAGES.filter((sample) => sample.onHome).map((sample) => (
                <li key={sample.id}>
                  <button
                    type="button"
                    className="k-sample"
                    lang={sample.id === "hindi_financial" ? "hi" : undefined}
                    onClick={() => onStartCheck("text", sample.id)}
                  >
                    {language === "hi" ? sample.labelHi : sample.label}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        </section>

        {onStartScenario ? (
          <section className="k-card k-scenarios" aria-labelledby="scenarios-heading">
            <h2 id="scenarios-heading" className="k-h2">
              {sc.heading}
            </h2>
            <p className="k-muted">{sc.lead}</p>
            <ul className="k-scenarios__list">{featured.map(card)}</ul>
            <ul id="scenarios-more" className="k-scenarios__list k-scenarios__list--more" hidden={!showAll}>
              {more.map(card)}
            </ul>
            <button
              type="button"
              className="k-scenarios__toggle"
              aria-expanded={showAll}
              aria-controls="scenarios-more"
              onClick={() => setShowAll((open) => !open)}
            >
              <span>{showAll ? sc.showFewer : sc.viewAll(GUIDED_SCENARIOS.length)}</span>
              <ChevronDownIcon className="k-samples__chevron" aria-hidden="true" />
            </button>
            <p className="k-hint">{sc.note}</p>
          </section>
        ) : null}

        <section className="k-privacy" aria-labelledby="privacy-heading">
          <h2 id="privacy-heading" className="k-h3">
            <LockIcon aria-hidden="true" /> {home.privacyTitle}
          </h2>
          <ul className="k-privacy__list">
            <li>
              <CheckIcon aria-hidden="true" />
              {home.privacyDemo}
            </li>
            <li>
              <CheckIcon aria-hidden="true" />
              {home.privacySynthetic}
            </li>
            <li>
              <CheckIcon aria-hidden="true" />
              {home.privacySecrets}
            </li>
          </ul>
        </section>
      </div>

      <div className="k-home__secondary">
        <section className="k-card k-help" aria-labelledby="help-heading">
          <div className="k-help__head">
            <span className="k-help__icon">
              <LifebuoyIcon aria-hidden="true" />
            </span>
            <h2 id="help-heading" className="k-h3">
              {home.helpTitle}
            </h2>
          </div>
          <p className="k-muted">{home.helpBody}</p>
          <Button variant="secondary" block onClick={onStartHelp} aria-describedby="help-note">
            {home.helpAction}
          </Button>
          <p id="help-note" className="k-hint">
            {home.helpNote}
          </p>
          {resume ? (
            <div className="k-resume" role="group" aria-labelledby="resume-heading">
              <h3 id="resume-heading" className="k-h4">
                {home.resumeTitle}
              </h3>
              <p className="k-hint">{home.resumeBody(resume.demoReference)}</p>
              <Button variant="primary" block onClick={resume.onResume}>
                {home.resumeAction}
              </Button>
            </div>
          ) : null}
        </section>

        <section className="k-coverage" aria-labelledby="coverage-heading">
          <h2 id="coverage-heading" className="k-h3">
            {home.coverageTitle}
          </h2>
          <ul className="k-coverage__list">
            <CoverageItem icon={<ShieldIcon />} title={home.prevent.title} body={home.prevent.body} status={home.availableNow} available />
            <CoverageItem icon={<LifebuoyIcon />} title={home.protect.title} body={home.protect.body} status={home.availableNow} available />
            <CoverageItem icon={<DocumentIcon />} title={home.resolve.title} body={home.resolve.body} status={home.availableNow} available />
          </ul>
        </section>


      </div>
    </div>
  );
}

function ScenarioGlyph({ icon }: { icon: ScenarioIcon }) {
  switch (icon) {
    case "amount":
      return <RupeeIcon />;
    case "pressure":
      return <AlertCircleIcon />;
    case "refund":
      return <DirectionIcon />;
    case "recipient":
      return <ShieldIcon />;
    case "chart":
      return <ChartBarsIcon />;
    case "screenshot":
      return <UploadImageIcon />;
    case "help":
      return <LifebuoyIcon />;
  }
}

function CoverageItem({
  icon,
  title,
  body,
  status,
  available,
}: {
  icon: React.ReactNode;
  title: string;
  body: string;
  status: string;
  available: boolean;
}) {
  return (
    <li className="k-coverage__item">
      <span className="k-coverage__icon" aria-hidden="true">
        {icon}
      </span>
      <span className="k-coverage__text">
        <span className="k-coverage__title">
          <strong>{title}</strong>
          <span className={`k-chip k-chip--wrap ${available ? "k-chip--positive" : "k-chip--neutral"}`}>{status}</span>
        </span>
        <span className="k-muted">{body}</span>
      </span>
    </li>
  );
}
