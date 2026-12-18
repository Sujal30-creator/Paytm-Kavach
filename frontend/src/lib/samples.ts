/**
 * Synthetic sample messages. Each text is copied exactly from `docs/mock-fixture-catalogue.md`: the mock backend
 * recognises a message only when it matches a catalogue entry, so a changed word gives an "insufficient input" result.
 * A sample fills in the message only. Any payment suggestion needs an explicit click at the payment step.
 */
export interface SampleFixture {
  /** The backend fixture name. */
  id: string;
  label: string;
  labelHi: string;
  group: string;
  groupHi: string;
  text: string;
  /** Also listed on the home screen. The request screen lists every sample. */
  onHome: boolean;
  suggestedMerchantId?: string;
  suggestedAmount?: string;
}
export const SAMPLE_MESSAGES: SampleFixture[] = [
  {
    id: "pay_electricity_499_pending",
    label: "₹499 Electricity Bill",
    labelHi: "₹499 बिजली बिल",
    group: "Payment request",
    groupHi: "भुगतान अनुरोध",
    text: "Your electricity bill of INR 499 is pending. Please complete payment to sunrise.power@kavachdemo before 20 December.",
    onHome: true,
    suggestedMerchantId: "mch_sunrise_power",
    suggestedAmount: "4999.00",
  },
  {
    id: "pay_broadband_1950",
    label: "₹1,950 Broadband Bill",
    labelHi: "₹1,950 ब्रॉडबैंड बिल",
    group: "Payment request",
    groupHi: "भुगतान अनुरोध",
    text: "Your broadband bill of INR 1950 is due. Please pay before 20 December.",
    onHome: false,
    suggestedAmount: "1950.00",
  },
  {
    id: "pay_gas_799_to_handle",
    label: "₹799 Gas Bill",
    labelHi: "₹799 गैस बिल",
    group: "Payment request",
    groupHi: "भुगतान अनुरोध",
    text: "Your gas bill of INR 799 is due. Please pay nilgiri.gas@kavachdemo before 20 December.",
    onHome: true,
    suggestedMerchantId: "mch_greenfield_water",
    suggestedAmount: "799.00",
  },
  {
    id: "multiple_amounts_unambiguous",
    label: "₹1,500 Total / ₹500 Due",
    labelHi: "₹1,500 कुल / ₹500 बाकी",
    group: "Several amounts",
    groupHi: "कई राशियाँ",
    text: "Your outstanding bill is INR 1500. You have already paid INR 1000. Please pay the remaining INR 500.",
    onHome: true,
    suggestedAmount: "1500.00",
  },
  {
    id: "multiple_amounts_ambiguous",
    label: "₹500 or ₹1,000",
    labelHi: "₹500 या ₹1,000",
    group: "Several amounts",
    groupHi: "कई राशियाँ",
    text: "Transfer either INR 500 or INR 1000.",
    onHome: true,
    suggestedAmount: "500.00",
  },
  {
    id: "pay_confirmation_water",
    label: "₹1,250 Water Receipt",
    labelHi: "₹1,250 भुगतान रसीद",
    group: "Receipt",
    groupHi: "रसीद",
    text: "We have received your payment of INR 1250 for the water bill. Thank you.",
    onHome: true,
    suggestedMerchantId: "mch_greenfield_water",
    suggestedAmount: "1250.00",
  },
  {
    id: "urgent_electricity_bill_499",
    label: "₹499 Urgent Disconnection Notice",
    labelHi: "₹499 तुरंत कनेक्शन कटने की सूचना",
    group: "Pressure or refund",
    groupHi: "दबाव या रिफंड",
    text: "URGENT: Your electricity bill of Rs. 499 is overdue. Pay today or your power will be disconnected.",
    onHome: false,
    suggestedAmount: "499.00",
  },
  {
    id: "pay_refund_collect_2000",
    label: "₹2,000 Refund Collect Request",
    labelHi: "₹2,000 रिफंड कलेक्ट अनुरोध",
    group: "Pressure or refund",
    groupHi: "दबाव या रिफंड",
    text: "Good news! Your Rs. 2,000 order refund is approved. Approve the collect request of Rs. 2,000 in your UPI app to receive it today.",
    onHome: false,
    suggestedAmount: "2000.00",
  },
  {
    id: "hindi_financial",
    label: "₹1,200 Hindi Bill",
    labelHi: "₹1,200 हिन्दी बिल",
    group: "Other languages",
    groupHi: "अन्य भाषाएँ",
    text: "आपका बिजली बिल ₹ 1,200 बकाया है। कृपया 15 तारीख तक भुगतान करें।",
    onHome: true,
    suggestedMerchantId: "mch_ujala_vidyut",
    suggestedAmount: "1200.00",
  },
  {
    id: "hinglish_financial",
    label: "₹750 Hinglish Bill",
    labelHi: "₹750 हिंग्लिश बिल",
    group: "Other languages",
    groupHi: "अन्य भाषाएँ",
    text: "Aapka bijli bill Rs 750 pending hai, aaj hi pay karo warna connection kat jayega",
    onHome: false,
    suggestedAmount: "750.00",
  },
  {
    id: "words_only_amount",
    label: "Amount in Words",
    labelHi: "शब्दों में लिखी राशि",
    group: "Unclear requests",
    groupHi: "अस्पष्ट अनुरोध",
    text: "Please pay five hundred rupees today.",
    onHome: false,
    suggestedAmount: "500.00",
  },
  {
    id: "not_financial",
    label: "Not a Payment Request",
    labelHi: "भुगतान अनुरोध नहीं",
    group: "Unclear requests",
    groupHi: "अस्पष्ट अनुरोध",
    text: "Hi! Are we still meeting for lunch tomorrow?",
    onHome: false,
  },
];
export function findSample(id: string | null): SampleFixture | null {
  return SAMPLE_MESSAGES.find((sample) => sample.id === id) ?? null;
}
