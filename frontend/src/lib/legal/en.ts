import type { LegalSet } from "./types";

/* Placeholders filled from Dashboard → Settings: {company} {nipt} {address} {email} {support} {version} */
export const en: LegalSet = {
  terms: {
    title: "Terms of Use",
    intro:
      "VENDII is an online marketplace for homes and vehicles, built and run with artificial intelligence by {company} ({address}{nipt}). These terms are the agreement between you and {company} when you use the VENDII website, apps and services. By creating an account, signing in, or posting a listing, you accept them.",
    sections: [
      {
        id: "who",
        h: "Who we are and what VENDII does",
        p: [
          "VENDII is developed and operated by {company}. We provide a place where private sellers, agencies, dealers and other businesses publish listings and where buyers and renters find them, talk to sellers and agree deals.",
          "VENDII is an intermediary. We are not the seller, buyer, landlord, tenant, real-estate agent or car dealer in any transaction, we do not own or inspect the properties or vehicles listed, and we are not a party to the agreements users make with each other, unless we clearly say otherwise for a specific paid service.",
        ],
      },
      {
        id: "ai",
        h: "Artificial intelligence on VENDII",
        p: [
          "VENDII uses artificial intelligence throughout the service, including: understanding searches typed or spoken in several languages, suggesting and translating listing text, estimating price ranges, spotting duplicate or reused photos and suspicious listings, ranking results, and negotiation agents that make offers for you inside limits you set.",
          "AI output can be incomplete or wrong. Price estimates, translations, summaries and suggestions are information, not professional valuation, legal, tax or financial advice. Check important facts yourself, and with a qualified professional when the decision matters.",
          "When content or an offer was produced by an AI agent, VENDII labels it. You remain responsible for content you publish, even if an assistant helped you write it.",
        ],
      },
      {
        id: "agents",
        h: "Negotiation agents",
        p: [
          "You can let a VENDII agent negotiate for you: as a seller, on a listing, never below the lowest price you set; as a buyer, on one negotiation or on new matches for a saved search, never above the budget you set and never above the asking price.",
          "Your limits are encrypted and are never shown to the other side or to VENDII staff. The agent makes and answers offers on your behalf within those limits and the strategy you choose. You can stop it at any time.",
          "An agent never closes a deal alone. When agents reach a price, each person must confirm it. Only after both confirm is the agreement recorded and the deal room opened. If you confirm, you are agreeing to that price with the other user, under the conditions of the listing and anything else you both agree.",
          "Agents follow rules, not guarantees: they may not reach an agreement, and the agreed price may be anywhere inside the limits both sides set.",
        ],
      },
      {
        id: "accounts",
        h: "Your account",
        p: [
          "You must be at least 18 and able to enter into contracts to use VENDII. Businesses must be lawfully registered and the person who acts for them must be authorised to do so.",
          "You can sign up with a phone number (verified by WhatsApp), an email address, or Google, Apple or Microsoft. Keep your sign-in details private; you are responsible for what happens under your account. Tell us at once at {support} if you think someone else is using it.",
          "Information you give us must be true and kept up to date. Verification badges (phone, identity, business, licence) show that a check was done at a point in time; they are not a guarantee of a user's honesty or of any listing.",
        ],
      },
      {
        id: "listings",
        h: "Listings and your content",
        p: [
          "You may only list a property or vehicle you are allowed to sell or rent, with an accurate description, real photos of the item, a real price and correct location details. One item, one listing.",
          "Not allowed: false or misleading listings, prices or photos; listings for items you do not have; stolen goods or vehicles; content that is illegal, discriminatory, hateful, sexual or violent; other people's personal data or photos without permission; spam; attempts to move users off VENDII to defraud them; and anything that breaks Albanian law or the law of the country where the listing is published.",
          "You keep the rights to what you publish. You give {company} a non-exclusive, worldwide, royalty-free licence to host, copy, adapt (for example resize, translate, or blur number plates), display and promote your content on VENDII and in VENDII advertising for as long as it is on the service and for a reasonable time after, to operate and improve the service.",
          "We may review, edit for format, refuse, hide or remove listings and content, limit their reach, or ask for proof, when we believe they break these terms or the law, or to protect users.",
        ],
      },
      {
        id: "contact",
        h: "Contact details and phone numbers",
        p: [
          "Phone and WhatsApp numbers are partly hidden on VENDII. A signed-in user can reveal a full number; each reveal is logged and rate-limited to prevent scraping. Use revealed numbers only to talk about the listing. Collecting numbers to build lists, send marketing or harass anyone is forbidden.",
        ],
      },
      {
        id: "deals",
        h: "Dealing with other users",
        p: [
          "Agreements between users are made directly between them. You are responsible for checking the item, the documents (ownership, cadastre, registration, liens, roadworthiness), the identity of the other side and the terms, and for paying any taxes and fees.",
          "Do not send deposits or payments before you have seen the item and the documents, and never through links or methods you do not trust. VENDII will never ask for your password, one-time codes or card details in a chat.",
          "Report suspicious users or listings using Report on the listing or profile. We act on reports but cannot promise to prevent every fraud.",
        ],
      },
      {
        id: "paid",
        h: "Paid promotions and fees",
        p: [
          "Posting a standard listing is free unless a price is shown before you post. Paid options (for example Featured, Premium, Top, VENDII Halo, ribbons and flash deals) are described, with their price and duration, before you pay. Prices include VAT where it applies.",
          "A promotion starts as soon as the payment is confirmed. By paying, you ask us to start it immediately and you acknowledge that, where the law allows, you lose the right of withdrawal once the promotion has been fully provided. If a promotion cannot be delivered because of our fault, we will extend it or refund the unused part.",
          "Removing a listing early, or a listing being removed because it broke these terms, does not entitle you to a refund. Promotions change position and visibility; they do not guarantee views, messages or a sale.",
        ],
      },
      {
        id: "ads",
        h: "Advertising",
        p: [
          "VENDII shows advertising, including our own banners and ads served by partners such as Google. Paid placements and ads are labelled as sponsored. Ads from partners may use cookies as described in the Privacy Policy, subject to your choices.",
        ],
      },
      {
        id: "notice",
        h: "Reporting illegal content",
        p: [
          "Anyone can tell us about content they believe is illegal using Report or by writing to {support}, explaining where it is and why. We will review it, act without undue delay, and tell the person who posted it what we decided and why, unless the law or safety requires otherwise. You can ask us to review a decision about your content.",
        ],
      },
      {
        id: "suspension",
        h: "Suspension and closing an account",
        p: [
          "We may warn you, limit features, hide listings, or suspend or close an account if you break these terms or the law, if we have reasonable grounds to suspect fraud, or to protect other users. Where possible we tell you why and how to object.",
          "You can close your account at any time in Security & privacy. Some information is kept afterwards when the law requires it or to handle disputes and fraud, as explained in the Privacy Policy.",
        ],
      },
      {
        id: "liability",
        h: "Responsibility and liability",
        p: [
          "We work to keep VENDII available, accurate and safe, but we provide it as it is and as available. We do not guarantee that listings are accurate, that users are who they say they are, or that a deal will happen.",
          "To the extent the law allows, {company} is not liable for: what users list, say or do; the condition, legality or ownership of any item; agreements between users and their consequences; losses caused by relying on AI estimates or suggestions; or indirect losses such as lost profit or lost opportunity. Where we are liable, our total liability for a claim is limited to the amount you paid us in the 12 months before it arose, or 100 EUR if you paid nothing.",
          "Nothing in these terms limits liability that cannot be limited by law, including for death or personal injury caused by negligence, for fraud, for intent or gross negligence, or your mandatory rights as a consumer under Albanian law.",
          "You agree to compensate {company} for claims and costs that result from content you publish or from your breach of these terms or the law.",
        ],
      },
      {
        id: "ip",
        h: "Our rights",
        p: [
          "The VENDII name, logo, design, software, AI models and data compilations belong to {company} or its licensors. You may not copy, scrape, crawl, resell or build a competing database from VENDII content or use automated means to access the service except through tools we provide.",
        ],
      },
      {
        id: "changes",
        h: "Changes",
        p: [
          "We may update these terms to reflect changes in the service or the law. We will show the date of the latest version and, for important changes, tell you in advance by email or in the app. If you keep using VENDII after the change takes effect, the new terms apply; if you do not agree, you can close your account.",
        ],
      },
      {
        id: "law",
        h: "Law and disputes",
        p: [
          "These terms are governed by the law of the Republic of Albania. Please contact us first at {support}; most issues are solved quickly. If not, the competent courts of Tirana have jurisdiction, without affecting your right as a consumer to go to the courts of your residence or to a consumer protection authority.",
          "These terms are available in several languages. If versions differ, the Albanian version applies.",
        ],
      },
    ],
  },
  privacy: {
    title: "Privacy Policy",
    intro:
      "This policy explains what personal data VENDII collects, why, how AI is used with it, who receives it and the rights you have. {company} ({address}{nipt}) is the controller of your personal data and processes it under Albanian Law No. 124/2024 on Personal Data Protection, which is aligned with the EU GDPR. Contact: {email}.",
    sections: [
      {
        id: "collect",
        h: "What we collect",
        p: [
          "Account data: name, email, phone number, password (stored only as a secure hash), language, country, and the sign-in provider you use (Google, Apple or Microsoft give us your name, email and an account identifier).",
          "Profile and verification data: photo or logo, business details (name, NIPT, licence), and documents you send for verification.",
          "Listings and messages: what you publish, photos (we remove hidden location data from them), messages, offers, negotiation history and deal records.",
          "Usage and device data: pages viewed, searches (including voice searches, converted to text), saved searches, favourites, approximate location from your IP address, device and browser type, and security logs.",
          "Payment data: what you bought and when. Card details are handled by the payment provider; we do not see or store full card numbers.",
        ],
      },
      {
        id: "why",
        h: "Why we use it, and the legal basis",
        p: [
          "To provide VENDII and the services you ask for (contract): your account, listings, search, messages, offers, agents, deal rooms and paid promotions.",
          "To keep VENDII safe (legitimate interest and legal obligation): verifying users, detecting fraud, spam, duplicate or stolen photos and fake listings, limiting phone-number reveals, and keeping security logs.",
          "To improve and personalise VENDII (legitimate interest): measuring how features are used, improving search and recommendations, and training our own models on de-identified or aggregated data.",
          "To send you messages (contract, legitimate interest or consent): codes, alerts for saved searches, offers and deal updates; and marketing only if you agreed, which you can stop at any time.",
          "To meet legal duties (legal obligation): accounting and tax records, answering lawful requests from authorities.",
        ],
      },
      {
        id: "ai",
        h: "Artificial intelligence and automated decisions",
        p: [
          "VENDII uses AI to understand searches and voice, suggest and translate text, estimate prices, rank results, flag possible fraud or duplicates, and run negotiation agents you switch on. We choose AI providers that process data only on our instructions and under data-protection terms.",
          "Some decisions are automated, for example holding a listing for review when it looks like a duplicate, or limiting a feature after unusual activity. These are reviewed by a person when they affect you significantly. You can ask for human review, give your point of view and contest the decision by writing to {email}.",
          "Negotiation limits you give an agent are encrypted and used only inside the negotiation engine. They are not shown to the other side or to staff.",
        ],
      },
      {
        id: "share",
        h: "Who receives your data",
        p: [
          "Other users see what you publish and your public profile. A seller's full phone number is shown only to signed-in users who ask for it.",
          "Service providers who work for us under contract: hosting and storage, email delivery, WhatsApp messages (Meta), maps, payment processing, AI processing, analytics and security. Sign-in providers (Google, Apple, Microsoft) when you choose them. Advertising partners such as Google, when you allow advertising cookies.",
          "Authorities, when the law requires it or to protect users from fraud or harm. A buyer of our business, under the same protections, if VENDII is ever sold or merged.",
          "We do not sell your personal data.",
        ],
      },
      {
        id: "transfer",
        h: "Transfers outside Albania",
        p: [
          "Some providers process data outside Albania, for example in the EU or the US. We use them only where the law allows, with safeguards such as adequacy decisions or standard contractual clauses.",
        ],
      },
      {
        id: "keep",
        h: "How long we keep it",
        p: [
          "Account data: while your account is open. When you close it, we delete or anonymise your data within 30 days, except what we must keep.",
          "Listings and messages: while live and for up to 12 months after, to handle disputes and fraud. Deal and payment records: as long as accounting and tax law require. Security logs: up to 12 months.",
        ],
      },
      {
        id: "rights",
        h: "Your rights",
        p: [
          "You can ask to access, correct, delete or receive a copy of your data, to restrict or object to processing (including profiling and direct marketing), and not to be subject to a decision based only on automated processing that significantly affects you. Where we rely on consent, you can withdraw it at any time.",
          "You can download your data and close your account yourself in Security & privacy, or write to {email}. We answer within 30 days, which can be extended when the law allows.",
          "You can complain to the Commissioner for the Right to Information and Protection of Personal Data (idp.al) in Tirana.",
        ],
      },
      {
        id: "cookies",
        h: "Cookies and local storage",
        p: [
          "Essential: to keep you signed in, remember your language, country and theme, and protect against abuse. These are always on.",
          "Advertising and measurement: used by us and partners such as Google to show and measure ads, only with your consent where required. You can change your choice at any time.",
        ],
      },
      {
        id: "security",
        h: "Security",
        p: [
          "We use encryption in transit, hashed passwords, optional two-step sign-in, encrypted negotiation limits, access controls and audit logs. No system is perfectly secure; if a breach puts your rights at risk, we will tell you and the Commissioner as the law requires.",
        ],
      },
      {
        id: "children",
        h: "Children",
        p: ["VENDII is for adults. We do not knowingly collect data from anyone under 18; if we learn we have, we delete it."],
      },
      {
        id: "changes",
        h: "Changes to this policy",
        p: ["We will publish any update here with its date and tell you in advance about important changes."],
      },
    ],
  },
};
