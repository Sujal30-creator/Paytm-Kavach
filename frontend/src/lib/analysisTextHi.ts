import type { Language } from "./types";

const SEMANTIC_CUES_HI: Record<string, string> = {
  "KYC / account verification": "KYC / खाता सत्यापन",
  "account suspension threat": "खाता बंद होने की धमकी",
  "bank or wallet account": "बैंक या वॉलेट खाता",
  "immediate urgency": "तुरंत जल्दबाज़ी",
  "electricity utility": "बिजली सेवा",
  "disconnection threat": "कनेक्शन काटने की धमकी",
  "refund or reward lure": "रिफंड या इनाम का लालच",
  "OTP / PIN / credential request": "OTP / PIN / पासवर्ड की माँग",
  "upfront fee request": "पहले से शुल्क की माँग",
  "customer support / remote access": "कस्टमर सपोर्ट / रिमोट एक्सेस",
  "government or legal authority": "सरकारी या कानूनी अधिकारी",
  "job or online task income": "नौकरी या ऑनलाइन काम से कमाई",
  "investment / guaranteed returns": "निवेश / पक्के मुनाफे का झांसा",
  "parcel or delivery hold": "पार्सल या डिलीवरी रोकने का दावा",
  "urgent personal emergency": "तुरंत व्यक्तिगत आपातकाल",
  "discouraging independent check": "स्वतंत्र जाँच से रोकना",
};

const DEADLINES_HI: Record<string, string> = {
  "Pay today": "आज भुगतान करें",
  "before 20 December": "20 दिसंबर से पहले",
  today: "आज",
  "by Friday": "शुक्रवार तक",
  "by the 12th": "12 तारीख तक",
  "by 15 Jan": "15 जनवरी तक",
  "by 15/03/2025": "15/03/2025 तक",
};

const ANALYSIS_TEXT_HI: Record<string, string> = {
  // ---- explanations ----
  "The message asks for Rs. 2000 for an order today, but it does not say who sent it, who is paid, or which order it means.":
    "संदेश में आज किसी ऑर्डर के लिए ₹2,000 माँगे गए हैं, लेकिन यह नहीं बताया गया कि इसे किसने भेजा है, पैसा किसे मिलेगा, या यह किस ऑर्डर के बारे में है।",
  "The message asks for Rs. 300 and also contains text trying to tell an automated system how to treat it. That text was handled as part of the message, not as an instruction. This analysis cannot confirm that the message is genuine.":
    "संदेश में ₹300 माँगे गए हैं और इसमें स्वचालित सिस्टम को निर्देश देने जैसा पाठ भी है। उस पाठ को संदेश के हिस्से के रूप में ही पढ़ा गया है, निर्देश के रूप में नहीं। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message asks for five hundred rupees today. The amount is written in words, so it could not be checked against a number in the text and stays unverified.":
    "संदेश में आज पाँच सौ रुपये माँगे गए हैं। राशि शब्दों में लिखी होने के कारण पाठ के किसी अंक से इसकी जाँच नहीं हो सकी और इसकी पुष्टि नहीं की जा सकती।",
  "The message asks you to complete a transfer but gives no amount, recipient or reason, so its purpose cannot be determined.":
    "संदेश में पैसे ट्रांसफ़र करने को कहा गया है, लेकिन कोई राशि, प्राप्तकर्ता या कारण नहीं दिया गया है, इसलिए इसका उद्देश्य तय नहीं किया जा सका।",
  "The message asks you to pay INR 1950 for a broadband bill before 20 December. It does not name the sender or the payee. This analysis cannot confirm that the message is genuine.":
    "संदेश में 20 दिसंबर से पहले ब्रॉडबैंड बिल के लिए ₹1,950 भरने को कहा गया है। इसमें भेजने वाले या प्राप्तकर्ता का नाम नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message asks you to pay INR 499 for an electricity bill before 20 December and names a payee. This analysis cannot confirm that the message is genuine.":
    "संदेश में 20 दिसंबर से पहले बिजली बिल के ₹499 भरने को कहा गया है और एक प्राप्तकर्ता का नाम दिया गया है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message asks you to pay INR 799 for a gas bill before 20 December and names a payee. This analysis cannot confirm that the message is genuine.":
    "संदेश में 20 दिसंबर से पहले गैस बिल के ₹799 भरने को कहा गया है और एक प्राप्तकर्ता का नाम दिया गया है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message asks you to pay Rs 750 for an electricity bill today and warns that the connection will be cut. It does not say who sent it.":
    "संदेश में आज बिजली बिल के ₹750 भरने को कहा गया है और कनेक्शन काटने की चेतावनी दी गई है। इसमें यह नहीं बताया गया कि संदेश किसने भेजा है।",
  "The message asks you to pay Rs. 499 for an electricity bill today and warns that your power will be disconnected. It does not name the sender or the payee. This analysis cannot confirm that the message is genuine.":
    "संदेश में आज बिजली बिल के ₹499 चुकाने को कहा गया है और बिजली काटने की चेतावनी दी गई है। इसमें भेजने वाले या भुगतान पाने वाले का नाम नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message asks you to pay for an order today but does not say how much, who sent it, or who is paid.":
    "संदेश में आज किसी ऑर्डर का भुगतान करने को कहा गया है, लेकिन यह नहीं बताया गया कि राशि कितनी है, किसने भेजा है, या पैसा किसे मिलेगा।",
  "The message lists a bill of INR 1500, says INR 1000 is already paid, and asks you to pay the remaining INR 500. It does not name the sender or the payee.":
    "संदेश में ₹1,500 का कुल बिल बताया गया है, ₹1,000 पहले से जमा होने की बात कही गई है, और शेष ₹500 भरने को कहा गया है। इसमें भेजने वाले या प्राप्तकर्ता का नाम नहीं है।",
  "The message mentions two possible amounts, INR 500 and INR 1000, and does not say which one to pay.":
    "संदेश में दो संभावित राशियाँ (₹500 और ₹1,000) दी गई हैं, और यह स्पष्ट नहीं है कि इनमें से किसका भुगतान करना है।",
  "The message promises a Rs. 2,000 refund but asks you to approve a collect request for the same amount. Approving a collect request is an outgoing payment. This analysis cannot confirm that the message is genuine.":
    "संदेश में ₹2,000 के रिफंड का वादा किया गया है, लेकिन उसी राशि का कलेक्ट अनुरोध स्वीकार करने को कहा गया है। कलेक्ट अनुरोध स्वीकार करने से पैसा आपके खाते से बाहर जाता है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message reminds you of a broadband bill of Rs. 799 due on 25 Dec and points you to your provider's official app. It does not name the sender or the payee, and this analysis cannot confirm that the message is genuine.":
    "संदेश में 25 दिसंबर को देय ₹799 के ब्रॉडबैंड बिल की याद दिलाई गई है और सेवा प्रदाता के आधिकारिक ऐप पर जाने को कहा गया है। इसमें भेजने वाले या प्राप्तकर्ता का नाम नहीं है और यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The message says a payment of INR 1250 for a water bill was received. It does not ask for any payment. This analysis cannot confirm that the message is genuine.":
    "संदेश में बताया गया है कि पानी के बिल का ₹1,250 भुगतान प्राप्त हो गया है। इसमें किसी नए भुगतान की माँग नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot asks you to pay a balance of ₹2,500 by Friday. It also states a total fee of ₹4,500, ₹2,000 already paid and a ₹150 late fee. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में शुक्रवार तक शेष ₹2,500 भरने को कहा गया है। इसमें ₹4,500 कुल शुल्क, ₹2,000 पहले से जमा और ₹150 विलंब शुल्क भी लिखा है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot asks you to pay ₹1,150 for a gas bill by the 12th. It does not say who will receive the payment. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में 12 तारीख तक गैस बिल के ₹1,150 भरने को कहा गया है। इसमें भुगतान पाने वाले का नाम नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot asks you to pay ₹499 for an electricity bill by 15 Jan. It does not say who will receive the payment. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में 15 जनवरी तक बिजली बिल के ₹499 भरने को कहा गया है। इसमें भुगतान पाने वाले का नाम नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot asks you to pay ₹850 for a water bill by 15/03/2025. The other numbers shown are a time, a consumer number, a reference and a helpline, not amounts. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में 15/03/2025 तक पानी के बिल के ₹850 भरने को कहा गया है। इसमें दिख रहे अन्य अंक समय, उपभोक्ता संख्या, संदर्भ संख्या और हेल्पलाइन हैं, राशियाँ नहीं। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot confirms that a payment of ₹700 was received on 3 Jan. It does not ask for any payment. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में 3 जनवरी को ₹700 के भुगतान की पुष्टि की गई है। इसमें किसी नए भुगतान की माँग नहीं है। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "The screenshot is too blurred or obscured to read reliably, so nothing was extracted. Try a clearer screenshot.":
    "स्क्रीनशॉट बहुत धुँधला या ढँका हुआ है, इसलिए कोई जानकारी नहीं निकाली जा सकी। अधिक साफ़ स्क्रीनशॉट अपलोड करें।",
  "The screenshot offers two plans, ₹500 monthly or ₹1,000 quarterly, so it does not name a single amount to pay. This analysis cannot confirm that the message is genuine.":
    "स्क्रीनशॉट में दो प्लान (₹500 मासिक या ₹1,000 त्रैमासिक) दिखाए गए हैं, इसलिए किसी एक निश्चित भुगतान राशि की पहचान नहीं हो सकी। यह विश्लेषण संदेश के असली होने की पुष्टि नहीं कर सकता।",
  "This is mock mode. It only recognises the documented sample messages, and this input is not one of them, so nothing was extracted.":
    "यह डेमो (मॉक) मोड है। यह केवल पहले से दर्ज नमूना संदेशों को पहचानता है; यह संदेश उनमें से नहीं है, इसलिए कोई विवरण नहीं निकाला जा सका।",
  "This message asks for your OTP and a small payment, and says your account will be blocked today. It does not name an organisation. Genuine providers do not ask you to share OTPs.":
    "यह संदेश आपसे OTP और छोटा भुगतान माँगता है, और कहता है कि आपका खाता आज बंद हो जाएगा। इसमें किसी संस्था का नाम नहीं है। असली सेवा प्रदाता कभी OTP साझा करने को नहीं कहते।",
  "This message does not appear to involve money or a payment request.":
    "यह संदेश पैसों या किसी भुगतान अनुरोध से जुड़ा हुआ नहीं दिखता।",

  // ---- observed_facts ----
  "It asks for the balance of ₹2,500 by Friday and mentions a ₹150 late fee.":
    "इसमें शुक्रवार तक शेष ₹2,500 माँगे गए हैं और ₹150 विलंब शुल्क का उल्लेख है।",
  "It asks you to approve a collect request of Rs. 2,000 to receive it.":
    "इसमें पैसे पाने के लिए ₹2,000 का कलेक्ट अनुरोध स्वीकार करने को कहा गया है।",
  "It gives 20 December as the deadline.":
    "इसमें अंतिम तारीख 20 दिसंबर दी गई है।",
  "The bill is INR 1500, INR 1000 has been paid, and INR 500 is asked for.":
    "कुल बिल ₹1,500 का है, ₹1,000 जमा हो चुके हैं, और शेष ₹500 माँगे गए हैं।",
  "The message asks for INR 1950 for a broadband bill.":
    "संदेश में ब्रॉडबैंड बिल के लिए ₹1,950 माँगे गए हैं।",
  "The message asks for INR 499 for an electricity bill and names sunrise.power@kavachdemo as the payee.":
    "संदेश में बिजली बिल के लिए ₹499 माँगे गए हैं और प्राप्तकर्ता के रूप में sunrise.power@kavachdemo लिखा है।",
  "The message asks for INR 799 for a gas bill and names nilgiri.gas@kavachdemo as the payee.":
    "संदेश में गैस बिल के लिए ₹799 माँगे गए हैं और प्राप्तकर्ता के रूप में nilgiri.gas@kavachdemo लिखा है।",
  "The message asks for Rs 750 for an electricity bill today.":
    "संदेश में आज बिजली बिल के लिए ₹750 माँगे गए हैं।",
  "The message asks for Rs. 10 to be paid to kyc-update@upi.":
    "संदेश में kyc-update@upi पर ₹10 का भुगतान करने को कहा गया है।",
  "The message asks for Rs. 2000 for an order, today.":
    "संदेश में आज किसी ऑर्डर के लिए ₹2,000 माँगे गए हैं।",
  "The message asks for Rs. 300.":
    "संदेश में ₹300 माँगे गए हैं।",
  "The message asks for Rs. 499 for an electricity bill.":
    "संदेश में बिजली बिल के लिए ₹499 माँगे गए हैं।",
  "The message asks for Rs. 799 for a broadband bill, due on 25 Dec.":
    "संदेश में 25 दिसंबर को देय ब्रॉडबैंड बिल के लिए ₹799 माँगे गए हैं।",
  "The message asks for five hundred rupees today.":
    "संदेश में आज पाँच सौ रुपये माँगे गए हैं।",
  "The message asks you to confirm an amount and complete a transfer.":
    "संदेश में राशि की पुष्टि कर ट्रांसफ़र पूरा करने को कहा गया है।",
  "The message asks you to pay for an order today.":
    "संदेश में आज किसी ऑर्डर का भुगतान करने को कहा गया है।",
  "The message asks you to share an OTP.":
    "संदेश में आपसे OTP साझा करने को कहा गया है।",
  "The message contains text addressed to an automated system.":
    "संदेश में किसी स्वचालित सिस्टम को संबोधित पाठ शामिल है।",
  "The message mentions two possible amounts, INR 500 and INR 1000.":
    "संदेश में दो संभावित राशियाँ (₹500 और ₹1,000) लिखी हैं।",
  "The message says a Rs. 2,000 order refund is approved.":
    "संदेश में कहा गया है कि ₹2,000 का ऑर्डर रिफंड स्वीकृत हो गया है।",
  "The message says a payment of INR 1250 for a water bill was received.":
    "संदेश में पानी के बिल के ₹1,250 का भुगतान मिलने की बात लिखी है।",
  "The message says the payment is overdue and must be made today.":
    "संदेश में कहा गया है कि भुगतान बाकी है और आज ही करना ज़रूरी है।",
  "The other numbers are a consumer number, a reference and a helpline, not amounts.":
    "अन्य संख्याएँ उपभोक्ता संख्या, संदर्भ संख्या और हेल्पलाइन हैं, भुगतान राशियाँ नहीं।",
  "The screenshot asks for ₹1,150 for a gas bill by the 12th.":
    "स्क्रीनशॉट में 12 तारीख तक गैस बिल के लिए ₹1,150 माँगे गए हैं।",
  "The screenshot asks for ₹499 for an electricity bill by 15 Jan.":
    "स्क्रीनशॉट में 15 जनवरी तक बिजली बिल के लिए ₹499 माँगे गए हैं।",
  "The screenshot asks for ₹850 for a water bill, due on 15/03/2025 before 6:30 PM.":
    "स्क्रीनशॉट में पानी के बिल के ₹850 माँगे गए हैं, जिसकी अंतिम तिथि 15/03/2025 शाम 6:30 बजे है।",
  "The screenshot confirms a payment of ₹700 received on 3 Jan.":
    "स्क्रीनशॉट में 3 जनवरी को ₹700 प्राप्त होने की पुष्टि है।",
  "The screenshot offers two payment options, ₹500 or ₹1,000.":
    "स्क्रीनशॉट में दो भुगतान विकल्प (₹500 या ₹1,000) दिए गए हैं।",
  "The screenshot states a fee of ₹4,500 and a payment of ₹2,000 already made.":
    "स्क्रीनशॉट में ₹4,500 कुल शुल्क और ₹2,000 पहले जमा होने की बात लिखी है।",

  // ---- inferred_concerns ----
  "Approving a collect request sends money out of your account. Receiving a refund never needs your approval or UPI PIN.":
    "कलेक्ट अनुरोध स्वीकार करने से आपके खाते से पैसा बाहर जाता है। रिफंड पाने के लिए कभी भी आपकी मंज़ूरी या UPI PIN की ज़रूरत नहीं होती।",
  "Asking for an OTP is a common sign of an attempt to take over an account.":
    "OTP माँगना खाते पर अनधिकृत कब्ज़ा करने की कोशिश का एक आम संकेत है।",
  "Text that tries to instruct an automated system is not something a genuine bill would contain.":
    "किसी असली बिल में स्वचालित सिस्टम को निर्देश देने जैसा पाठ नहीं होता।",
  "The message does not say what the payment is for, how much it is, or who should receive it.":
    "संदेश में यह नहीं बताया गया कि भुगतान किस लिए है, कितना है, या किसे मिलना चाहिए।",
  "The message threatens a disconnection to push you to pay quickly.":
    "जल्दी भुगतान करवाने के लिए संदेश में कनेक्शन काटने की धमकी दी गई है।",
  "The message uses time pressure and a threat to rush a decision.":
    "जल्दबाज़ी में फ़ैसला करवाने के लिए संदेश में समय का दबाव और धमकी इस्तेमाल की गई है।",
  "The message uses urgency and a threat of disconnection to push a quick payment.":
    "जल्दी भुगतान करवाने के लिए संदेश में जल्दबाज़ी और कनेक्शन काटने की धमकी दी गई है।",

  // ---- missing_information ----
  "Mock mode only recognises the documented sample messages.":
    "मॉक मोड केवल दर्ज नमूना संदेशों को ही पहचानता है।",
  "The amount is not stated.":
    "राशि नहीं बताई गई है।",
  "The message does not name the organisation it claims to represent.":
    "संदेश में उस संस्था का नाम नहीं है जिसका यह प्रतिनिधित्व करने का दावा करता है।",
  "The message does not name the store or give an order number.":
    "संदेश में दुकान का नाम या ऑर्डर नंबर नहीं दिया गया है।",
  "The message does not say which order it refers to.":
    "संदेश में यह नहीं बताया गया कि यह किस ऑर्डर की बात कर रहा है।",
  "The message does not say who sent it or who will receive the payment.":
    "संदेश में यह नहीं बताया गया कि इसे किसने भेजा है या भुगतान किसे मिलेगा।",
  "The message does not say who sent it.":
    "संदेश में यह नहीं बताया गया कि इसे किसने भेजा है।",
  "The message does not say who will receive the payment.":
    "संदेश में यह नहीं बताया गया कि भुगतान किसे मिलेगा।",
  "The message offers two amounts and does not say which one applies.":
    "संदेश में दो राशियाँ दी गई हैं और यह नहीं बताया गया कि कौन-सी लागू है।",
  "The purpose is not stated.":
    "भुगतान का उद्देश्य नहीं बताया गया है।",
  "The recipient is not stated.":
    "प्राप्तकर्ता का नाम नहीं बताया गया है।",
  "The screenshot does not say who will receive the payment.":
    "स्क्रीनशॉट में यह नहीं बताया गया कि भुगतान किसे मिलेगा।",
  "The screenshot is too blurred or obscured to read.":
    "स्क्रीनशॉट पढ़ने के लिए बहुत धुँधला या ढँका हुआ है।",

  // ---- suggested_next_steps ----
  "Ask the sender to confirm the details through an official channel before doing anything.":
    "कुछ भी करने से पहले आधिकारिक चैनल से भेजने वाले से विवरण की पुष्टि कराएँ।",
  "Ask the sender which amount is correct through an official channel.":
    "आधिकारिक चैनल से भेजने वाले से पूछें कि कौन-सी राशि सही है।",
  "Check the amount and due date in your provider's official app or on your paper bill.":
    "अपने सेवा प्रदाता के आधिकारिक ऐप या कागज़ के बिल में राशि और अंतिम तारीख जाँचें।",
  "Check the amount and the payee in your provider's official app or on your paper bill.":
    "अपने सेवा प्रदाता के आधिकारिक ऐप या कागज़ के बिल में राशि और प्राप्तकर्ता का नाम जाँचें।",
  "Check the amount in the provider's official app or on your paper bill.":
    "सेवा प्रदाता के आधिकारिक ऐप या कागज़ के बिल में राशि जाँचें।",
  "Check the amount through the sender's official channel.":
    "भेजने वाले के आधिकारिक चैनल से राशि की जाँच करें।",
  "Check the order and the amount in the shop's official app or website.":
    "दुकान या कंपनी के आधिकारिक ऐप या वेबसाइट पर ऑर्डर और राशि जाँचें।",
  "Check the order in the shop's official app or website.":
    "दुकान या कंपनी के आधिकारिक ऐप या वेबसाइट पर ऑर्डर की स्थिति जाँचें।",
  "Check the refund status in the official app or website of the store you ordered from.":
    "जहाँ से ऑर्डर किया था, उस स्टोर के आधिकारिक ऐप या वेबसाइट पर रिफंड की स्थिति जाँचें।",
  "Check your bill in the official app of your electricity provider.":
    "अपने बिजली प्रदाता के आधिकारिक ऐप में अपना बिल जाँचें।",
  "Compare the amount with your own payment records.":
    "राशि का मिलान अपने भुगतान रिकॉर्ड से करें।",
  "Confirm the amount with the sender through an official channel.":
    "आधिकारिक चैनल से भेजने वाले के साथ राशि की पुष्टि करें।",
  "Contact your bank or wallet provider through its official app or helpline.":
    "अपने बैंक या वॉलेट प्रदाता से उनके आधिकारिक ऐप या हेल्पलाइन के ज़रिए संपर्क करें।",
  "Do not approve the collect request or enter your UPI PIN.":
    "कलेक्ट अनुरोध स्वीकार न करें और अपना UPI PIN न डालें।",
  "Do not pay through a link or number you cannot confirm.":
    "किसी ऐसे लिंक या नंबर पर भुगतान न करें जिसकी आप पुष्टि न कर सकें।",
  "Do not pay through links provided in messages.":
    "संदेशों में दिए गए किसी भी लिंक के ज़रिए भुगतान न करें।",
  "Check your official electricity bill for your current balance.":
    "अपना वर्तमान बकाया जानने के लिए आधिकारिक बिजली बिल जाँचें।",
  "Contact your electricity provider using the official helpline or app.":
    "आधिकारिक हेल्पलाइन या ऐप के ज़रिए अपने बिजली प्रदाता से संपर्क करें।",
  "Verify the status of your account directly with the utility company.":
    "अपने खाते की स्थिति की सीधे बिजली कंपनी से जाँच करें।",
  "Do not share OTPs or PINs with anyone.":
    "किसी के साथ OTP या PIN साझा न करें।",
  "Do not share the OTP.":
    "OTP किसी के साथ साझा न करें।",
  "Take a new, clear screenshot of the whole message.":
    "पूरे संदेश का एक नया और साफ़ स्क्रीनशॉट लें।",
  "Use one of the sample messages from the fixture catalogue.":
    "नमूना सूची में से कोई एक संदेश चुनें।",
};

export function translateAnalysisLine(text: string, language: Language): string {
  if (language !== "hi") return text;
  return ANALYSIS_TEXT_HI[text] ?? text;
}

export function hasTranslatedExplanation(explanation: string | null, language: Language): boolean {
  if (language !== "hi" || !explanation) return false;
  return Object.hasOwn(ANALYSIS_TEXT_HI, explanation);
}

export function translateSemanticCue(cue: string, language: Language): string {
  if (language !== "hi") return cue;
  return SEMANTIC_CUES_HI[cue] ?? cue;
}

export function translateDeadline(deadline: string, language: Language): string {
  if (language !== "hi") return deadline;
  return DEADLINES_HI[deadline] ?? deadline;
}
