-- An "Agent" plan for individuals: a small monthly pass for people who mainly want the negotiation agent.
--
-- Free has 3 agent negotiations a month; Agent has 20 for €3.90; Pro keeps 30 plus more AI replies and photos.
-- Companies already step up Business Free (5) → Business (100) → Business Max (no limit). Prices, limits and
-- descriptions stay editable in the owner dashboard (Finance → Subscription plans); when an allowance is used up,
-- the account is told once that month and the plan page offers the next plan.

INSERT INTO payment.plans (key, name_i18n, description_i18n, audience, price_amount, currency, interval, entitlements,
                           sort, is_default, is_active) VALUES
  ('agent', '{"en":"Agent","sq":"Agjent","it":"Agente","ar":"وكيل"}',
   '{"en":"Your AI agent negotiates for you on 20 offers a month. You confirm every final price.",
     "sq":"Agjenti juaj AI negocion për ju në 20 oferta në muaj. Ju konfirmoni çdo çmim final.",
     "it":"Il tuo agente AI tratta per te su 20 offerte al mese. Confermi tu ogni prezzo finale.",
     "ar":"وكيلك بالذكاء الاصطناعي بيتفاوض بالنيابة عنك على 20 عرض في الشهر، وإنت اللي بتأكد كل سعر نهائي."}',
   'individual', 390, 'EUR', 'month',
   '{"agent_negotiations":20,"ai_credits":300,"workspace":false,"qpip_plan":null,"photos_per_listing":4}', 2, false, true)
ON CONFLICT (key) DO NOTHING;
