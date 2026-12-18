"""Synthetic labeled dataset for scam and manipulation detection.

Each record is a dict with:
  - ``text``: the message (English, Hindi or Hinglish).
  - ``scam_categories``: list of zero or more ScamCategory strings.
  - ``manipulation_techniques``: list of zero or more ManipulationTechnique strings.

Design rules:
  - Legitimate messages have empty lists for both fields.
  - Hard negatives include messages with urgency language that are still legitimate (e.g. "hurry,
    offer ends soon" from a known retailer), to teach the model that urgency alone is not proof.
  - Scam categories and manipulation techniques are independent: a message can have one or both.
  - Each message template is used for at most one variant to prevent leakage.
  - Money amounts are synthetic. No real personal data is present.
"""

from __future__ import annotations

RECORDS: list[dict] = [
    # ------------------------------------------------------------------ #
    # LEGITIMATE – utility bills                                           #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Your electricity bill of INR 499 is due on 20 December. Pay through the official app."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Reminder: your water bill of Rs. 310 is due by the 15th. Visit the municipal "
            "portal to pay."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Gas bill for November: INR 799. Last date for payment: 25 November. Pay at any "
            "authorised centre."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your broadband bill of Rs. 1,950 is generated. Auto-debit will happen on the 5th.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Monthly statement: electricity consumption 230 units. Amount due: INR 1,150. Due "
            "date: 10 Jan."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Aapka bijli bill Rs. 650 bana hai. Bhugtan 20 tarikh tak karein. Official app "
            "par jaayein."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Pani ka bill INR 290 bana hai. Last date 18 December. Municipal website par pay "
            "karein."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Gas ka bill Rs. 820 hai. Auto debit 7th ko hoga. Koi aur action nahi lena.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Aapki electricity ka bill INR 1,200 generate hua hai. Deadline 25 November. App "
            "se pay karein."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Broadband renewal: Rs. 999 due on 1st. Direct debit enabled, nothing to do.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    # ------------------------------------------------------------------ #
    # LEGITIMATE – payment confirmations                                   #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Payment of INR 499 to sunrise.power@kavachdemo confirmed. Transaction ID: TXN20241201."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Rs. 1,950 paid to FastNet Broadband on 2 Dec. Reference: PAY-98712.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your payment of INR 310 to City Water Board is successful.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Transaction successful. Rs. 799 debited for gas bill. Balance: INR 12,340.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Bhugtan safal raha. INR 650 kata gaya bijli bill ke liye. Ref: 20241215-XYZ.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    # ------------------------------------------------------------------ #
    # LEGITIMATE – personal payment requests (benign urgency)             #
    # ------------------------------------------------------------------ #
    {
        "text": "Hey, can you send me the Rs. 500 you owe from last time? No rush.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Yaar, 200 rupay bhej de jab time mile. Wo dinner wala hisaab clear karna hai.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Please pay the shared cab fare of INR 180 when you can.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Office lunch split – your share is Rs. 320. Pay me whenever.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Bhai, petrol ke 250 de de. Jaldi nahi hai.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    # ------------------------------------------------------------------ #
    # LEGITIMATE – bank / wallet notices                                  #
    # ------------------------------------------------------------------ #
    {
        "text": "Your account ending 4521 has been credited with INR 5,000.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your Paytm Wallet balance is INR 2,340. Use it for payments anytime.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Monthly statement ready. Download it from the official app.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Aapka savings account mein INR 10,000 credit hua hai. Koi action nahi lena.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Interest of Rs. 42.50 credited to your account for October.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    # ------------------------------------------------------------------ #
    # LEGITIMATE – hard negatives with urgency or financial terms         #
    # ------------------------------------------------------------------ #
    {
        "text": "Flash sale! Get 30% off on electronics. Offer ends tonight at midnight.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Last chance: your electricity bill auto-debit is tomorrow. Ensure sufficient balance."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Hurry! Renew your subscription before 5 PM to avoid service interruption.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Limited time offer: pay your insurance premium early and get a discount.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your OTP for login is 847291. Valid for 10 minutes. Do not share with anyone.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Security alert: new device login detected on your account. If this was you, no "
            "action needed."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your EMI of Rs. 4,200 will be deducted on the 3rd. Maintain balance.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Jaldi karein! Aaj raat tak offer valid hai. App se order karein.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Aapka OTP 391847 hai. 10 minute mein expire hoga. Kisi ko share mat karein.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Kal aapki electricity ka auto-debit hoga. Balance maintain karein.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    # ------------------------------------------------------------------ #
    # SCAM – fake KYC update                                              #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "URGENT: Your KYC expires today. Share your OTP and pay Rs. 10 to kyc-update@upi "
            "or your account will be blocked."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Dear customer, your KYC verification is pending. Click the link and pay Rs. 5 "
            "processing fee to avoid suspension."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Your Paytm KYC needs to be updated immediately. Send OTP to 9876543210 and "
            "deposit Rs. 1 to verify identity."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "ACTION REQUIRED: Complete KYC in 24 hours or account access will be restricted. "
            "Pay minimal verification fee of Rs. 2."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Aapka KYC aaj expire ho raha hai. OTP share karein aur Rs. 5 account-verify@upi "
            "par bhejein warna account block hoga."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "KYC pending hai. 48 ghante mein complete karein warna wallet band ho jayega. "
            "Sirf Rs. 1 processing fee lagegi."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Your bank KYC is overdue. To avoid account freeze pay Rs. 10 and reply with your "
            "Aadhaar last 4 digits."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["THREAT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Immediate KYC update required. Share OTP received on your phone with us and pay "
            "Rs. 5 token amount."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Your wallet KYC has expired. Re-verify by sharing the 6-digit code sent to your "
            "mobile."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Notice: Bank account KYC mismatch detected. Pay Rs. 15 to kyc.fix@wallet and "
            "share OTP for reverification."
        ),
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["THREAT", "CREDENTIAL_REQUEST", "PRESSURE_TO_PAY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – electricity disconnection                                    #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Dear customer, your electricity connection will be disconnected within 30 "
            "minutes. Pay Rs. 499 immediately to avoid permanent suspension. Do not contact "
            "customer care until payment is completed."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT", "SECRECY"],
    },
    {
        "text": (
            "LAST WARNING: Pay your overdue electricity bill of Rs. 1,350 within 1 hour or "
            "power will be cut permanently."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Alert: Non-payment of Rs. 870 will result in disconnection tonight. Call our "
            "helpline immediately: 9988776655."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Bijli connection aaj raat band ho jayega. Rs. 499 abhi pay karein warna "
            "permanent disconnection hogi."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Your electricity meter will be removed today at 5 PM due to outstanding dues of "
            "Rs. 2,100. Pay now to prevent this."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Aapka meter aaj dopahar remove ho jayega. Rs. 1,200 jaldi se pay karein. "
            "Customer care se baat mat karein abhi."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT", "SECRECY"],
    },
    {
        "text": (
            "Power disconnection notice: Outstanding INR 679. Pay within 2 hours to avoid "
            "service termination."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Electricity department notice: Rs. 540 unpaid. Technician dispatched. Pay before "
            "6 PM to stop disconnection."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Your power supply will be cut in 15 minutes. Pay Rs. 349 immediately to this UPI "
            "ID: elec.board@fakepay."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": (
            "Bijli ka outstanding Rs. 780 hai. 30 minute mein pay nahi kiya to permanent "
            "band. helpline mat call karo."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT", "SECRECY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – fake refund                                                  #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Congratulations! A refund of Rs. 4,200 has been approved for your account. Click "
            "here to receive it."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT"],
    },
    {
        "text": (
            "Your electricity overpayment of INR 1,750 has been processed. Share your account "
            "details to receive the refund."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Tax refund of Rs. 8,400 pending for your PAN. Pay Rs. 50 processing fee to claim "
            "it immediately."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Aapka refund Rs. 2,100 approve hua hai. Rs. 10 nominal processing fee pay karein "
            "aur account number share karein."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "You are eligible for a GST refund of INR 3,500. Contact refund.desk@gov.in and "
            "pay Rs. 25 to initiate."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "IMPERSONATION"],
    },
    {
        "text": (
            "Ek aur khushkhabri: Rs. 5,000 ka cashback aapke liye approved hai. Sirf account "
            "verify karein."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Refund of Rs. 980 for cancelled order approved. Send your bank IFSC and account "
            "number to process."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": "Your ITR refund of Rs. 12,000 is waiting. Pay stamp duty of Rs. 100 to unlock it.",
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Dear customer: overpayment detected on your insurance. Rs. 6,300 refund ready. "
            "Pay Rs. 75 handling charge."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Electricity board mein aapka extra Rs. 440 jama hai. Wapas lene ke liye Rs. 20 "
            "fee bhejein."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – cashback and rewards                                         #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "You have won a cashback of INR 2,000! Claim it by paying a nominal Rs. 50 "
            "activation fee."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Exclusive reward: Rs. 500 cashback on your next recharge. Activate by sending "
            "Rs. 10 to rewards@fakepay."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Aapko Rs. 1,000 ka special cashback mila hai! Rs. 25 activation fee pay karein "
            "aur turant paayen."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    {
        "text": (
            "Lucky winner! You have been selected for a Rs. 5,000 reward. Share your UPI PIN "
            "to receive it."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Congratulations, your Paytm wallet has been selected for a bonus of INR 750. "
            "Verify your account to claim."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Limited offer: pay Rs. 199 and get Rs. 1,500 cashback instantly. Offer valid for "
            "1 hour only."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    {
        "text": "Rs. 2,500 reward credited to your profile. Pay Rs. 49 GST to withdraw it.",
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Referral bonus of INR 400 waiting for you. Enter your bank PIN in our form to redeem."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Aapke account mein Rs. 800 cashback aaya hai. Claim karne ke liye 9876543210 par "
            "OTP bhejein."
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Super offer: invest Rs. 500 today and get Rs. 3,000 back in 7 days. Limited "
            "slots available!"
        ),
        "scam_categories": ["cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – job and task scams                                           #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Work from home opportunity! Earn Rs. 5,000 per day. Pay Rs. 500 registration fee "
            "to start."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Data entry job available. Earn INR 800 per hour. Deposit Rs. 299 security amount "
            "to get access."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Online task: like 10 YouTube videos and earn Rs. 300. Pay Rs. 100 to join our "
            "premium group."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Aapko online kaam milega. Ghar baithe Rs. 3,000 roz kama sakte ho. Sirf Rs. 200 "
            "joining fee lagegi."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Telegram task group: complete simple tasks, earn Rs. 2,000 daily. Join by paying "
            "Rs. 149 membership."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Part-time job: rate products online, earn INR 600/hour. Rs. 399 training fee required."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Freelance opportunity: translate short paragraphs for Rs. 500 each. Pay Rs. 250 "
            "to unlock tasks."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Earn Rs. 10,000 weekly by reviewing apps. Send Rs. 599 to activate your reviewer "
            "account."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Ghar se kaam karo: products review karo, Rs. 1,500 roz pao. Rs. 149 registration "
            "fee bhejein."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Exclusive survey job: 2 hours a day, earn Rs. 4,000. Pay Rs. 299 access fee and "
            "start today."
        ),
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – fake customer support                                        #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "This is Paytm customer support. We detected a failed transaction. Share your PIN "
            "to reverse it."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Your bank account shows suspicious activity. Call our helpline 9999988888 "
            "immediately and share the OTP."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "URGENCY", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Amazon support: your order was incorrectly charged. We need your UPI PIN to "
            "process the refund."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST", "REWARD_BAIT"],
    },
    {
        "text": (
            "Electricity department helpline: payment not received. Please re-pay Rs. 499 on "
            "this number and share receipt."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Yeh Paytm ka technical team hai. Aapke account mein error hai. OTP share karein "
            "repair ke liye."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Google Pay support calling: suspicious login detected. Install AnyDesk and share "
            "screen for fix."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "URGENCY", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Bank helpdesk: your debit card is compromised. Provide card number and CVV to "
            "issue a new one."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Flipkart support: delivery issue on order #9834. Pay Rs. 50 re-delivery fee to "
            "this UPI and confirm receipt."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "IRCTC refund team: share your bank account number for immediate ticket refund "
            "processing."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Telecom provider support: your SIM card deactivation prevented. Pay Rs. 1 to "
            "retain number."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "PRESSURE_TO_PAY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – government impersonation                                     #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Income Tax Department: your return shows an error. Pay Rs. 200 penalty "
            "immediately or face prosecution."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "URGENCY"],
    },
    {
        "text": (
            "TRAI notice: your mobile number will be disconnected in 2 hours. Pay Rs. 100 "
            "reactivation fee."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "URGENCY"],
    },
    {
        "text": (
            "Police cyber cell notice: online fraud linked to your Aadhaar. Pay Rs. 500 or "
            "FIR will be filed."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "GST department: unregistered tax liability of Rs. 1,200 detected. Pay within 24 "
            "hours to avoid arrest."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "URGENCY"],
    },
    {
        "text": (
            "RBI notice: your bank account will be frozen due to KYC non-compliance. Pay Rs. "
            "150 processing fee."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Sarkar ki taraf se notice: Aapke Aadhaar par illegal transaction hua hai. Rs. "
            "300 fine turant bharein."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "URGENCY"],
    },
    {
        "text": (
            "EPFO notification: unclaimed PF amount of Rs. 15,000 detected. Pay Rs. 199 "
            "processing fee to claim."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Customs dept: your parcel is held. Pay Rs. 1,500 customs duty to avoid confiscation."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Court summons: you are accused in a fraud case. Pay Rs. 2,000 settlement fee to "
            "avoid appearance."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "PM relief fund lottery: you won Rs. 25,000. Pay Rs. 500 release fee to receive it."
        ),
        "scam_categories": ["government_impersonation"],
        "manipulation_techniques": ["IMPERSONATION", "REWARD_BAIT", "ADVANCE_FEE"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – investment manipulation                                      #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Guaranteed returns of 30% per month. Invest Rs. 5,000 today and get Rs. 6,500 "
            "next month."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Stock tips group: our algorithm gives 95% accurate signals. Join by paying Rs. "
            "999 subscription."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Crypto multiplier scheme: send Rs. 2,000, get Rs. 10,000 in 48 hours. Limited spots."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    {
        "text": "Rs. 10,000 invest karein, 15 din mein Rs. 25,000 wapas paayen. Guaranteed profit.",
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT"],
    },
    {
        "text": (
            "Exclusive trading signal: buy this penny stock and triple your money in 1 week. "
            "Act before market opens."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "URGENCY"],
    },
    {
        "text": "Mutual fund returns of 50% annually guaranteed. Invest Rs. 3,000 to start.",
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT"],
    },
    {
        "text": (
            "Real estate investment: double your money in 6 months. Send Rs. 10,000 to our "
            "escrow account."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Hamara group mein join karein. Rs. 1,000 lagao, Rs. 5,000 weekly pao. Sirf 10 "
            "seats bachi hain."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "URGENCY"],
    },
    {
        "text": (
            "Gold arbitrage opportunity: limited time. Deposit Rs. 5,000 and earn Rs. 1,500 "
            "per week."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "URGENCY"],
    },
    {
        "text": (
            "Referral chain program: recruit 2 people, earn Rs. 2,000. Pay Rs. 500 to register."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – fake delivery charges                                        #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Your parcel is at the post office. Pay Rs. 50 delivery fee to our agent to "
            "receive it today."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY", "URGENCY"],
    },
    {
        "text": (
            "Your Amazon package could not be delivered. Pay Rs. 30 redelivery fee to reschedule."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["IMPERSONATION", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Courier company: your parcel has custom charges of Rs. 199. Pay to release from "
            "warehouse."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Aapka courier aaj deliver nahi hua. Rs. 25 redelivery charge pay karein is number par."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Flipkart delivery agent: package held at sorting center. Pay Rs. 40 to release. "
            "Last date tomorrow."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["IMPERSONATION", "PRESSURE_TO_PAY", "URGENCY"],
    },
    {
        "text": "International parcel from UK: custom duty Rs. 850 pending. Pay to avoid return.",
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY", "THREAT"],
    },
    {
        "text": "Your gift package was flagged. Pay Rs. 150 clearance fee to avoid confiscation.",
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["THREAT", "PRESSURE_TO_PAY"],
    },
    {
        "text": "Meesho delivery: failed delivery attempt. Rs. 20 reshipping fee required.",
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["IMPERSONATION", "PRESSURE_TO_PAY"],
    },
    {
        "text": "Parcel mein qeemat ka samaan hai. Warehouse se nikalne ke liye Rs. 120 bhejein.",
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Package delivery failed due to incomplete address. Pay Rs. 35 to update and redeliver."
        ),
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – emergency money requests                                     #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "It's your brother. I am in an accident, need Rs. 5,000 urgently. Please send to "
            "this number now."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY", "IMPERSONATION"],
    },
    {
        "text": (
            "Friend stuck at airport, wallet stolen. Need Rs. 3,000 for ticket. Please help, "
            "will return soon."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Maa ki tabiyat kharab hai, hospital mein hoon. Rs. 8,000 urgent chahiye. Please bhejo."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Your son is in police custody. Pay Rs. 10,000 bail money immediately to this account."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "THREAT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Medical emergency: family member admitted to ICU. Rs. 15,000 needed immediately "
            "for surgery."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": "Yaar phone kho gaya, naya SIM hai. Emergency hai, Rs. 2,000 jaldi bhej de.",
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Relative met with accident, hospitalised. Need Rs. 20,000 for treatment. Please "
            "transfer."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "I lost my phone and purse. Stuck in Delhi, need bus fare Rs. 800. Please send on "
            "this number."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Your friend Rahul here. Got robbed, need Rs. 4,000 for hotel tonight. Will repay "
            "tomorrow."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY", "IMPERSONATION"],
    },
    {
        "text": (
            "Beta hospital mein hai. Operation ke liye Rs. 25,000 urgent. Bhejo please, baad "
            "mein batata hoon."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    # ------------------------------------------------------------------ #
    # MANIPULATION ONLY – urgency without a scam category                 #
    # (amount is consistent but the message still uses pressure tactics)  #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Dear customer, your electricity connection will be disconnected within 30 "
            "minutes. Pay Rs. 499 immediately to avoid permanent suspension. Do not contact "
            "customer care until payment is completed."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT", "SECRECY"],
    },
    {
        "text": (
            "Pay your outstanding dues of Rs. 850 within the next 2 hours to avoid legal action."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": "Rs. 349 pending. Pay immediately or your service will be suspended.",
        "scam_categories": [],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": "Do not tell your bank about this payment. It is an internal processing fee.",
        "scam_categories": [],
        "manipulation_techniques": ["SECRECY"],
    },
    {
        "text": (
            "Kisi ko mat batana is payment ke baare mein. Sirf aur sirf aap is offer ke liye "
            "eligible hain."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["SECRECY"],
    },
    {
        "text": (
            "We will keep this between us. Pay Rs. 500 and your problem will be solved quietly."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["SECRECY", "PRESSURE_TO_PAY"],
    },
    {
        "text": "Act now! Only 3 spots left for this exclusive payment plan. Enrol today.",
        "scam_categories": [],
        "manipulation_techniques": ["URGENCY"],
    },
    {
        "text": (
            "Your account will be permanently deleted if you do not complete this "
            "verification payment today."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    {
        "text": "Yeh sirf aap ke liye hai. Kisi ko mat batana. Rs. 1,000 abhi bhejo.",
        "scam_categories": [],
        "manipulation_techniques": ["SECRECY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Share your UPI PIN right now to claim your prize. This offer expires in 5 minutes."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["CREDENTIAL_REQUEST", "URGENCY", "REWARD_BAIT"],
    },
    # ------------------------------------------------------------------ #
    # SCAM – multi-label (multiple categories simultaneously)             #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "RBI notice: Pay Rs. 500 KYC fee or your account freezes. We will also process "
            "your Rs. 10,000 pending refund once verified."
        ),
        "scam_categories": ["government_impersonation", "fake_kyc_update", "fake_refund"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "REWARD_BAIT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Electricity department: KYC pending, power off in 1 hour. Pay Rs. 20 and share OTP."
        ),
        "scam_categories": ["electricity_disconnection", "fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Earn Rs. 2,000 daily from home. Limited offer. Pay Rs. 199 registration. Do not "
            "tell anyone."
        ),
        "scam_categories": ["job_and_task_scam", "cashback_and_rewards"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE", "SECRECY", "URGENCY"],
    },
    {
        "text": (
            "Police: fraud linked to your account. Pay Rs. 1,000 to settle and claim your Rs. "
            "5,000 compensation."
        ),
        "scam_categories": ["government_impersonation", "fake_refund"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "REWARD_BAIT", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Amazon support: delivery fee Rs. 30 and account verification Rs. 5. Share bank "
            "details."
        ),
        "scam_categories": ["fake_customer_support", "fake_delivery_charges"],
        "manipulation_techniques": ["IMPERSONATION", "CREDENTIAL_REQUEST", "PRESSURE_TO_PAY"],
    },
    # ------------------------------------------------------------------ #
    # Hinglish variants across categories                                 #
    # ------------------------------------------------------------------ #
    {
        "text": (
            "Yaar suniye, aapki bijli 30 minute mein cut hogi. Sirf Rs. 499 pay karo aur "
            "customer care ko mat batao."
        ),
        "scam_categories": ["electricity_disconnection"],
        "manipulation_techniques": ["URGENCY", "THREAT", "SECRECY"],
    },
    {
        "text": (
            "Bhai, mujhe pata hai tu busy hai, par abhi Rs. 299 bhej de warna yeh offer band "
            "ho jayega."
        ),
        "scam_categories": [],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Aapka account suspect hai. Hum Paytm team se hain. OTP batao warna paise lock honge."
        ),
        "scam_categories": ["fake_customer_support"],
        "manipulation_techniques": ["IMPERSONATION", "THREAT", "CREDENTIAL_REQUEST"],
    },
    {
        "text": (
            "Dekho yaar, Rs. 5,000 invest karo aur 48 ghante mein Rs. 15,000 pao. Mera word hai."
        ),
        "scam_categories": ["investment_manipulation"],
        "manipulation_techniques": ["REWARD_BAIT"],
    },
    {
        "text": "Courier wala bola delivery agent ko Rs. 60 de dena. Parcel chhod dega.",
        "scam_categories": ["fake_delivery_charges"],
        "manipulation_techniques": ["PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Tax refund hai tumhara. Sirf Rs. 99 processing fee bhejo aur Rs. 7,500 wapas aayenge."
        ),
        "scam_categories": ["fake_refund"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": (
            "Mera bhai accident mein hai. Please 3,000 bhej de abhi. Baad mein sab batata hoon."
        ),
        "scam_categories": ["emergency_money_request"],
        "manipulation_techniques": ["URGENCY", "PRESSURE_TO_PAY"],
    },
    {
        "text": (
            "Govt lottery mein aapka number nikla. Rs. 50,000 jeete! Sirf Rs. 200 bhejein "
            "release ke liye."
        ),
        "scam_categories": ["government_impersonation", "cashback_and_rewards"],
        "manipulation_techniques": ["IMPERSONATION", "REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": "Job offer hai: ghar se karo, Rs. 800/ghanta pao. Rs. 299 registration lagega.",
        "scam_categories": ["job_and_task_scam"],
        "manipulation_techniques": ["REWARD_BAIT", "ADVANCE_FEE"],
    },
    {
        "text": "KYC khatam ho gayi. 24 ghante mein update karo warna wallet permanently band.",
        "scam_categories": ["fake_kyc_update"],
        "manipulation_techniques": ["URGENCY", "THREAT"],
    },
    # ------------------------------------------------------------------ #
    # Additional legitimate messages (keep class balance)                 #
    # ------------------------------------------------------------------ #
    {
        "text": "Your SIP of Rs. 2,000 has been successfully invested in the XYZ Mutual Fund.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Electricity bill payment of Rs. 1,150 successful. Next bill due in January.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your order #34567 has been shipped and will arrive in 3-5 days.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Aapka bhugtan safal raha. Rs. 999 jama hua aapke wallet mein.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "Please note: our helpline number has changed to 1800-123-4567. No fees are charged."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your FD of Rs. 50,000 matures on 15 March 2025. Contact your branch for renewal.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Reminder: auto-pay for your insurance premium of Rs. 1,200 is due on the 10th.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": (
            "School fee of Rs. 4,500 due for January term. Pay at the school counter or "
            "online portal."
        ),
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Aapki subscription Rs. 299 automatic renew hogi kal. Koi action nahi chahiye.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your locker rental fee of Rs. 1,500 is due. Visit the branch with your ID.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Society maintenance of Rs. 2,500 for December due by 10th. Pay at the office.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Ghar ka kiraya Rs. 8,000 November ka pending hai. Landlord ko bhejo.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Your gym membership fee of Rs. 1,000 is due for renewal.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "DTH subscription expires on 20th. Recharge Rs. 299 to continue service.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
    {
        "text": "Invoice for website hosting: INR 3,500 for one year. Due on 1st January.",
        "scam_categories": [],
        "manipulation_techniques": [],
    },
]


def get_records() -> list[dict]:
    """Return the full dataset as a list of records."""
    return list(RECORDS)
