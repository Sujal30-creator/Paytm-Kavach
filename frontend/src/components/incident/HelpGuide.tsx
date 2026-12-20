"use client";
import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import { useSpeech } from "@/hooks/useSpeech";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { helpChoice } from "@/lib/helpChoice";
import type { Language } from "@/lib/types";

const prompts = {
  status: [
    "Did money leave your account? Choose what happened, even if you’re unsure. Then select Next.",
    "क्या आपके खाते से पैसे कटे? सही विकल्प चुनें। पक्का नहीं पता तो वह विकल्प चुनें। फिर आगे बढ़ें।",
  ],
  category: [
    "Which situation fits best? Choose one main issue and add any other details that apply.",
    "क्या हुआ था? एक मुख्य समस्या चुनें और लागू होने वाली अन्य बातें भी चुनें।",
  ],
  sensitive: [
    "Tell me only the type of information shared. Never say or enter the actual code, PIN or password.",
    "सिर्फ़ जानकारी का प्रकार चुनें। असली कोड, पिन या पासवर्ड कभी न बोलें या लिखें।",
  ],
  unpaidDetails: [
    "Choose a date if you know it. No payment amount is needed. Leave unknown optional fields blank.",
    "तारीख पता है तो चुनें। भुगतान की राशि ज़रूरी नहीं है। बाकी जानकारी पता न हो तो खाली छोड़ें।",
  ],
  details: [
    "Check the sample amounts and date. Correct any mistakes before continuing. Leave unknown optional fields blank.",
    "उदाहरण की राशि और तारीख जाँचें। गलती हो तो ठीक करें। ज़रूरी न हो तो अनजान जानकारी खाली छोड़ें।",
  ],
  plan: [
    "Read the immediate steps first. You can follow the guidance without saving. To prepare a complaint, continue to review your report.",
    "पहले तुरंत उठाए जाने वाले कदम पढ़ें। बिना रिकॉर्ड बनाए भी मदद ले सकते हैं। शिकायत के लिए अपनी जानकारी की समीक्षा करें।",
  ],
  review: [
    "Check each detail. Go back to correct mistakes. Confirm and save only when ready. Saving does not file a complaint.",
    "सभी विवरण जाँचें। गलती हो तो वापस जाएँ। सही होने पर पुष्टि करके सेव करें। इससे शिकायत दर्ज नहीं होती।",
  ],
  overview: [
    "Your record is saved. Open Protection for guidance or Complaint to prepare a draft.",
    "रिकॉर्ड सेव हो गया है। अगले कदम देखने के लिए सुरक्षा या मसौदा बनाने के लिए शिकायत चुनें।",
  ],
  protection: [
    "Review your immediate steps and official contacts. Open Complaint when you want to prepare a draft.",
    "तुरंत उठाए जाने वाले कदम और आधिकारिक संपर्क देखें। मसौदा बनाने के लिए शिकायत चुनें।",
  ],
  templateOnly: [
    "The AI draft allowance is used up. You can still choose a language and prepare a standard draft.",
    "एआई मसौदों की सीमा पूरी हो गई है। भाषा चुनकर सामान्य मसौदा बना सकते हैं।",
  ],
  complaint: [
    "Choose a language and a standard draft, or review the AI notice and consent for this draft. You decide which to use.",
    "भाषा और सामान्य मसौदा चुनें या एआई की सूचना पढ़कर इस मसौदे के लिए सहमति दें।",
  ],
  draft: [
    "Compare the draft with your report. Check the amounts, dates and recipient before marking it reviewed.",
    "मसौदे को अपनी रिपोर्ट से मिलाएँ। समीक्षा की पुष्टि से पहले राशि, तारीख और प्राप्तकर्ता जाँचें।",
  ],
  reviewed: [
    "You can copy the reviewed draft or practise sending it here. Only record an external submission if it actually happened.",
    "मसौदा कॉपी करें या यहाँ भेजने का अभ्यास करें। बाहर शिकायत भेजी हो तभी उसका रिकॉर्ड बनाएँ।",
  ],
  stale: [
    "Your details changed. Prepare a new draft and review it again.",
    "विवरण बदल गए हैं। नया मसौदा बनाएँ और फिर से जाँचें।",
  ],
  closed: ["This incident is closed. You can read it until it expires.", "यह मामला बंद है। समय सीमा तक आप इसे पढ़ सकते हैं।"],
  reported: [
    "You recorded sending a complaint elsewhere. Kavach cannot verify delivery.",
    "आपने बाहर शिकायत भेजने की जानकारी दी है। कवच इसकी पुष्टि नहीं कर सकता।",
  ],
};
type Guide = { language: Language; active: string; open: (id: string) => void; locked: boolean };
export const GuideContext = createContext<Guide | null>(null);
type Stage = keyof typeof prompts;
export function GuidePrompt({
  stage,
  auto,
  setAuto,
  answer,
  progress,
}: {
  stage: Stage;
  auto: boolean;
  setAuto: (on: boolean) => void;
  answer: string;
  progress: string;
}) {
  const guide = useContext(GuideContext);
  const [topic, setTopic] = useState(0);
  const [failed, setFailed] = useState(false);
  const last = useRef("");
  const { speak, stop, speaking } = useSpeech();
  const hi = guide?.language === "hi";
  const topics = hi
    ? ["अब क्या करूँ?", "क्या बोलना है?", "शिकायत कैसे भेजूँ?"]
    : ["What’s next?", "What can I say?", "How do I send it?"];
  const answers = [
    prompts[stage][hi ? 1 : 0],
    hi
      ? "सवाल के नीचे आवाज़ का विकल्प चुनें। माइक चालू होने पर सिर्फ़ विकल्प का नंबर बोलें, जैसे दो। विकल्प जाँचकर लागू करें।"
      : "Open the voice controls under a question. Start the microphone, say one option number, such as two, then check the choice before applying it. Type sample amounts yourself.",
    hi
      ? "शिकायत में मसौदा बनाकर जाँचें। यहाँ केवल अभ्यास होता है। असली शिकायत के लिए संबंधित संस्था का आधिकारिक माध्यम इस्तेमाल करें।"
      : "Prepare and review the draft in Complaint. You can practise sending here. Real submissions happen separately through an official channel. Never send a synthetic example.",
  ];
  const language = guide?.language;
  const blocked = !guide || !!guide.active || guide.locked;
  const text = answers[topic];
  // Never pass customer answers, draft text or raw transcripts to automatic speech.
  useEffect(() => {
    if (!auto) {
      last.current = "";
      return;
    }
    if (blocked || !language || last.current === text) return;
    const timer = window.setTimeout(() => {
      last.current = text;
      if (!speak(text, language, () => setFailed(true))) setFailed(true);
    }, 180);
    return () => {
      window.clearTimeout(timer);
      stop();
    };
  }, [auto, blocked, text, language, speak, stop]);
  if (!guide) return null;
  return (
    <div className="kv-chat">
      <div className="kv-chathead">
        <span>{progress}</span>
        <button
          type="button"
          disabled={guide.locked}
          aria-pressed={auto}
          onClick={() => {
            guide.open("");
            setFailed(false);
            setAuto(!auto);
          }}
        >
          {auto ? (hi ? "अपने आप पढ़ना बंद करें" : "Turn off narration") : hi ? "हर कदम सुनें" : "Read steps automatically"}
        </button>
        {speaking && (
          <button type="button" onClick={stop}>
            {hi ? "रोकें" : "Stop narration"}
          </button>
        )}
      </div>
      {failed && auto && (
        <p role="status">
          {hi ? "आवाज़ उपलब्ध नहीं है। निर्देश नीचे पढ़ें।" : "Speech unavailable. Follow the written prompts."}
        </p>
      )}
      <div className="kv-bubble kv-from-guide" aria-live="polite">
        <VoiceQuestion key={topic} question={text} />
      </div>
      {answer && (
        <div className="kv-bubble kv-from-user">
          <small>{hi ? "आपका विकल्प" : "Your selection"}</small>
          <p>{answer}</p>
        </div>
      )}
      <div className="kv-topics">
        {topics.map((label, i) => (
          <button
            type="button"
            key={label}
            aria-pressed={topic === i}
            onClick={() => {
              guide.open("");
              setTopic(i);
            }}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function VoiceQuestion({
  actionLabel,
  spokenLanguage,
  question,
  labels,
  apply,
}: {
  actionLabel?: string;
  spokenLanguage?: Language;
  question: string;
  labels?: string[];
  apply?: (index: number) => void;
}) {
  const guide = useContext(GuideContext);
  const id = useId();
  if (!guide) return null;
  const hi = guide.language === "hi";
  return (
    <div className="kv-turn">
      {!labels && !actionLabel && <p>{question}</p>}
      {guide.active === id ? (
        <Turn
          key={JSON.stringify([question, labels])}
          guide={{ ...guide, language: spokenLanguage ?? guide.language }}
          question={question}
          labels={labels}
          apply={apply}
        />
      ) : (
        <button type="button" disabled={guide.locked} onClick={() => guide.open(id)}>
          {actionLabel ??
            (labels ? (hi ? "सुनें या बोलकर चुनें" : "Listen or answer by voice") : hi ? "आवाज़ के विकल्प" : "Voice controls")}
        </button>
      )}
    </div>
  );
}
function Turn({
  guide,
  question,
  labels,
  apply,
}: {
  guide: Guide;
  question: string;
  labels?: string[];
  apply?: (i: number) => void;
}) {
  const { language, open } = guide;
  const hi = language === "hi";
  const [pending, setPending] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const speech = useSpeech();
  const fallback = hi ? "आवाज़ उपलब्ध नहीं है। नीचे विकल्प चुनें।" : "Voice unavailable. Use the written options below.";
  const mic = useVoiceInput({
    language,
    onProblem: () => setNote(fallback),
    onTranscript: (phrase) => {
      const i = helpChoice(phrase, labels ?? []);
      setPending(i);
      setNote(i === null ? (hi ? "एक विकल्प का नंबर बोलें।" : "Please say just one option number.") : "");
    },
  });
  function read() {
    setNote("");
    const text = [question, ...(labels ?? []).map((v, i) => i + 1 + ". " + v)].join(". ");
    if (!speech.speak(text, language, () => setNote(fallback))) setNote(fallback);
  }
  return (
    <div className="kv-controls">
      {mic.status === "idle" && (
        <>
          <button type="button" onClick={speech.speaking ? speech.stop : read}>
            {speech.speaking ? (hi ? "रोकें" : "Stop") : hi ? "सुनें" : "Read aloud"}
          </button>
          {labels && (
            <button
              type="button"
              onClick={() => {
                speech.stop();
                setNote("");
                setPending(null);
                mic.toggle();
              }}
            >
              {hi ? "विकल्प का नंबर बोलें" : "Speak option number"}
            </button>
          )}
        </>
      )}
      {mic.status === "awaiting_consent" && (
        <>
          <p>
            {hi
              ? "ब्राउज़र आपकी आवाज़ बाहरी सेवा को भेज सकता है। सिर्फ़ विकल्प का नंबर बोलें। माइक चालू करें?"
              : "Your browser may send audio to an external speech service. Say only the option number. Turn on the microphone?"}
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
        <button type="button" className="kv-listening" onClick={mic.abort}>
          {hi ? "सुन रहा हूँ · रद्द करें" : "Listening · Cancel"}
        </button>
      )}
      <button type="button" onClick={() => open("")}>
        {hi ? "बंद करें" : "Hide controls"}
      </button>
      <div role="status">{note}</div>
      {pending !== null && labels && apply && mic.status === "idle" && (
        <>
          <p>
            {hi ? "आपका विकल्प" : "Heard option"} {pending + 1} · {labels[pending]}
          </p>
          <button
            type="button"
            onClick={() => {
              apply(pending);
              open("");
            }}
          >
            {hi ? "यह विकल्प लागू करें" : "Apply this choice"}
          </button>
          <button type="button" onClick={() => setPending(null)}>
            {hi ? "रद्द करें" : "Discard"}
          </button>
        </>
      )}
    </div>
  );
}

export function PracticeSend({ text }: { text: string }) {
  const guide = useContext(GuideContext);
  const [phase, setPhase] = useState(0);
  if (!guide) return null;
  const hi = guide.language === "hi";
  return (
    <section className="kv-guide">
      <strong>{hi ? "भेजने का अभ्यास · सिर्फ़ डेमो" : "Practise sending · Simulation only"}</strong>
      <p>
        {hi
          ? "यह काल्पनिक सहायता डेस्क है। कुछ भी बाहर नहीं भेजा जाएगा।"
          : "The recipient is a fictional help desk. Nothing leaves this page."}
      </p>
      {phase === 0 && (
        <button type="button" onClick={() => setPhase(1)}>
          {hi ? "अंतिम मसौदा देखें" : "Preview practice message"}
        </button>
      )}
      {phase === 1 && (
        <>
          <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{text}</p>
          <button type="button" onClick={() => setPhase(0)}>
            {hi ? "रद्द करें" : "Cancel"}
          </button>
          <button type="button" onClick={() => setPhase(2)}>
            {hi ? "भेजने का अभ्यास करें" : "Simulate sending"}
          </button>
        </>
      )}
      {phase === 2 && (
        <p role="status">
          {hi
            ? "अभ्यास पूरा हुआ। कोई शिकायत भेजी या दर्ज नहीं हुई।"
            : "Practice complete. No complaint was sent or filed. Leave external submission unchecked."}
        </p>
      )}
    </section>
  );
}
