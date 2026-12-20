"use client";
import { useContext, useState } from "react";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { useSpeech } from "@/hooks/useSpeech";
import { suggestFacts, conflicts, type Suggestion } from "@/lib/saathi";
import { PAYMENT_STATUSES } from "@/lib/incidentTypes";
import { INCIDENT_COPY } from "@/lib/incidentCopy";
import type { IntakeState } from "@/lib/incidentFacts";
import type { Language } from "@/lib/types";
import { GuideContext } from "./HelpGuide";

type Props = { state: IntakeState; apply: (suggestion: Suggestion) => void };
export function Saathi(props: Props) {
  const guide = useContext(GuideContext);
  if (!guide) return null;
  const hi = guide.language === "hi";
  return (
    <div className="kv-turn kv-saathi">
      {guide.active === "conversation" ? (
        <Conversation {...props} language={guide.language} close={() => guide.open("")} />
      ) : (
        <button type="button" disabled={guide.locked} onClick={() => guide.open("conversation")}>
          {hi ? "अपने शब्दों में बताएँ" : "Describe what happened"}
        </button>
      )}
    </div>
  );
}

function Conversation({ language, close, state, apply }: Props & { language: Language; close: () => void }) {
  const hi = language === "hi";
  const t = INCIDENT_COPY[language];
  const [input, setInput] = useState("");
  const [note, setNote] = useState("");
  const [clarify, setClarify] = useState(false);
  const [proposal, setProposal] = useState<Suggestion | null>(null);
  const speech = useSpeech();
  const question = hi ? "क्या हुआ था? एक छोटा वाक्य बोलें या लिखें।" : "What happened? Say or type one short sentence.";
  const hint = hi
    ? "सिर्फ़ काल्पनिक उदाहरण लें। कोई असली नाम, खाता नंबर, ओटीपी या पिन न दें।"
    : "Use synthetic examples only. Leave out names, account numbers, OTPs and PINs.";
  const fallback = hi
    ? "आवाज़ उपलब्ध नहीं है। लिखकर या नीचे विकल्प चुनकर आगे बढ़ें।"
    : "Voice unavailable. Type or use the form below.";
  const examples = hi
    ? ["मैंने 499 की जगह 4999 भेज दिए", "मैंने दो बार भुगतान किया", "मैंने भुगतान नहीं किया"]
    : ["I paid 4999 instead of 499", "I paid twice", "Maine galti se zyada paise bhej diye"];
  function interpret(text: string) {
    setInput("");
    setProposal(null);
    setNote("");
    const result = suggestFacts(text);
    setClarify(result === "unclear");
    if (typeof result === "string") {
      setNote(
        result === "private"
          ? hi
            ? "निजी जानकारी न दें। सिर्फ़ उदाहरण का उपयोग करें।"
            : "Leave out private information. Use only sample data."
          : result === "amounts"
            ? hi
              ? "दोनों राशियाँ जाँचें और अंक लिखें।"
              : "Check both amounts and enter them in digits."
            : hi
              ? "मैं समझ नहीं पाया। एक उदाहरण आज़माएँ या नीचे विकल्प चुनें।"
              : "I couldn’t match that. Try a sample phrase or choose an option below.",
      );
    } else if (conflicts(state, result)) {
      setNote(
        hi
          ? "पहले दिए उत्तर अलग हैं। नीचे खुद बदलें।"
          : "This differs from an earlier answer. Edit it in the form below to change it.",
      );
    } else setProposal(result);
  }
  const mic = useVoiceInput({ language, onProblem: () => setNote(fallback), onTranscript: interpret });
  const summary = proposal
    ? [
        proposal.paymentStatus && t.status.options[proposal.paymentStatus].label,
        proposal.category && t.category.options[proposal.category].label,
        proposal.intendedAmount && (hi ? "देने थे ₹" : "Intended ₹") + proposal.intendedAmount,
        proposal.reportedAmount && (hi ? "दिए ₹" : "Paid ₹") + proposal.reportedAmount,
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  const needsStatus = !proposal?.paymentStatus && !state.paymentStatus;
  const needsCategory = proposal?.paymentStatus === "made_by_customer" && !proposal.category && !state.category;
  const follow = needsStatus
    ? t.status.legend
    : needsCategory
      ? t.category.legend
      : hi
        ? "पुष्टि करके आगे बढ़ें। रिकॉर्ड अभी सेव नहीं होगा।"
        : "Confirm to fill the form, then choose Next. No record is saved yet.";
  return (
    <>
      <p>
        <strong>{hi ? "कवच साथी" : "Kavach Saathi"}</strong>
      </p>
      <p className="kv-bubble kv-from-guide">{question}</p>
      <p className="k-hint">{hint}</p>
      {mic.status === "idle" && !proposal && (
        <>
          {clarify && (
            <div className="kv-bubble kv-from-guide">
              <p>{hi ? "किस तरह की मदद चाहिए?" : "Which issue comes closest?"}</p>
              {(
                ["incorrect_amount", "incorrect_recipient", "duplicate_payment", "suspicious_payment_request"] as const
              ).map((category) => (
                <button
                  key={category}
                  type="button"
                  onClick={() => {
                    speech.stop();
                    setInput("");
                    setClarify(false);
                    if (conflicts(state, { category })) {
                      setNote(hi ? "पहले का जवाब नीचे बदलें।" : "Edit your earlier choice below.");
                      return;
                    }
                    setNote("");
                    setProposal({ category });
                  }}
                >
                  {t.category.options[category].label}
                </button>
              ))}
              <button type="button" onClick={close}>
                {hi ? "अन्य विकल्प" : "Use the full form"}
              </button>
            </div>
          )}
          <textarea
            rows={2}
            maxLength={250}
            autoComplete="off"
            spellCheck={false}
            value={input}
            aria-label={question}
            placeholder={examples[0]}
            onChange={(e) => {
              setInput(e.target.value);
              setClarify(false);
              setNote("");
            }}
          />
          <button
            type="button"
            disabled={!input.trim()}
            onClick={() => {
              speech.stop();
              interpret(input);
            }}
          >
            {hi ? "समझने में मदद करें" : "Suggest answers"}
          </button>
          <button
            type="button"
            disabled={!!input.trim()}
            onClick={() => {
              speech.stop();
              setNote("");
              mic.toggle();
            }}
          >
            {hi ? "बोलकर बताएँ" : "Tell me by voice"}
          </button>
          <details>
            <summary>{hi ? "उदाहरण आज़माएँ" : "Try a sample phrase"}</summary>
            {examples.map((x) => (
              <button
                type="button"
                key={x}
                onClick={() => {
                  speech.stop();
                  setNote("");
                  setInput(x);
                  setClarify(false);
                }}
              >
                {x}
              </button>
            ))}
          </details>
        </>
      )}
      {mic.status === "awaiting_consent" && (
        <>
          <p>
            {hi
              ? "ब्राउज़र आपकी आवाज़ बाहरी सेवा को भेज सकता है। सिर्फ़ काल्पनिक वाक्य बोलें।"
              : "Your browser may send audio to an external speech service. Speak only a fictional example."}
          </p>
          <button type="button" onClick={mic.declineNotice}>
            {hi ? "अभी नहीं" : "Not now"}
          </button>
          <button type="button" onClick={mic.acceptNotice}>
            {hi ? "माइक चालू करें" : "Start microphone"}
          </button>
        </>
      )}
      {mic.status === "listening" && (
        <button
          type="button"
          className="kv-listening"
          onClick={() => {
            mic.abort();
            setProposal(null);
          }}
        >
          {hi ? "सुन रहा हूँ · रद्द करें" : "Listening · Cancel"}
        </button>
      )}
      {proposal && mic.status === "idle" && (
        <>
          <div className="kv-proposal" role="status">
            <strong>{hi ? "क्या मैंने सही समझा?" : "Did I understand correctly?"}</strong>
            <p className="kv-bubble kv-from-user">{summary}</p>
            <p>{follow}</p>
            {needsStatus &&
              PAYMENT_STATUSES.map((paymentStatus) => (
                <button
                  type="button"
                  key={paymentStatus}
                  onClick={() => {
                    speech.stop();
                    setProposal({ ...proposal, paymentStatus });
                  }}
                >
                  {t.status.options[paymentStatus].label}
                </button>
              ))}
            {needsCategory &&
              (["incorrect_amount", "incorrect_recipient", "duplicate_payment"] as const).map((category) => (
                <button
                  type="button"
                  key={category}
                  onClick={() => {
                    speech.stop();
                    setProposal({ ...proposal, category });
                  }}
                >
                  {t.category.options[category].label}
                </button>
              ))}
            {needsCategory && (
              <p>{hi ? "अन्य समस्या अगले चरण में चुन सकते हैं।" : "You can choose another issue on the next step."}</p>
            )}
          </div>
          <button
            type="button"
            disabled={needsStatus}
            onClick={() => {
              speech.stop();
              apply(proposal);
              close();
            }}
          >
            {hi ? "पुष्टि करें और भरें" : "Confirm and fill form"}
          </button>
          <button
            type="button"
            onClick={() => {
              speech.stop();
              setProposal(null);
              setNote("");
            }}
          >
            {hi ? "फिर से बताएँ" : "Try again"}
          </button>
        </>
      )}
      {mic.status === "idle" && (
        <button
          type="button"
          onClick={() => {
            if (speech.speaking) speech.stop();
            else if (!speech.speak(summary ? summary + ". " + follow : question, language, () => setNote(fallback)))
              setNote(fallback);
          }}
        >
          {speech.speaking ? (hi ? "रोकें" : "Stop") : hi ? "सुनें" : "Read aloud"}
        </button>
      )}
      <button type="button" onClick={close}>
        {hi ? "फ़ॉर्म पर लौटें" : "Back to form"}
      </button>
      <p role="status">{note}</p>
    </>
  );
}
