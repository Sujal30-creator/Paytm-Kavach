import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  hasTranslatedExplanation,
  translateAnalysisLine,
  translateDeadline,
  translateSemanticCue,
} from "./analysisTextHi.ts";
import { labelPurpose } from "./labels.ts";

describe("Hindi localisation for analysis insights and semantic cues", () => {
  it("translates urgent electricity bill explanation, facts, concerns, next steps, deadlines, and cues into Hindi", () => {
    const exp =
      "The message asks you to pay Rs. 499 for an electricity bill today and warns that your power will be disconnected. It does not name the sender or the payee. This analysis cannot confirm that the message is genuine.";
    assert.equal(hasTranslatedExplanation(exp, "hi"), true);
    assert.ok(/[\u0900-\u097F]/.test(translateAnalysisLine(exp, "hi")));
    assert.equal(translateAnalysisLine(exp, "en"), exp);

    assert.ok(
      /[\u0900-\u097F]/.test(
        translateAnalysisLine(
          "Check the amount and due date in your provider's official app or on your paper bill.",
          "hi",
        ),
      ),
    );
    assert.equal(translateDeadline("Pay today", "hi"), "आज भुगतान करें");
    assert.equal(translateSemanticCue("immediate urgency", "hi"), "तुरंत जल्दबाज़ी");
    assert.equal(translateSemanticCue("electricity utility", "hi"), "बिजली सेवा");
    assert.equal(translateSemanticCue("disconnection threat", "hi"), "कनेक्शन काटने की धमकी");
    assert.equal(labelPurpose("Broadband bill", "hi"), "ब्रॉडबैंड बिल");
  });
});
